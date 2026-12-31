"""每日盘后复盘（一条推送）：读数 + 昨日观察兑现 + 今日观察名单。

用法：
  python daily.py                        # 用最新快照日期，生成并推微信
  python daily.py --date 2026-11-13 --no-push
输出：out/daily_<date>.txt
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import subprocess
import time
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import engine_run  # noqa: E402
import exact  # noqa: E402
import judge_log  # noqa: E402
sys.path.insert(0, os.path.join(HERE, "tools"))
try:
    import ths as ths_mod
except Exception:
    ths_mod = None
import paper as paper_mod  # noqa: E402
from metrics import load_pool, load_history, load_snapshots, merge_all, compute, OUT, SNAPDIR  # noqa: E402

sys.path.insert(0, os.path.join(HERE, "tools"))
try:
    import ann as ann_mod  # noqa: E402
except Exception as _e:  # 公告通道挂了不能拖垮日卡
    ann_mod = None
    print(f"[ann] import failed: {_e}")

# 只把"会影响明天怎么开"的公告挑出来，纯程序性公告（股东会通知、法律意见书）不显示
ANN_KEYS = ("异常波动", "风险提示", "减持", "增持", "回购", "中标", "停牌", "复牌",
            "立案", "问询", "终止", "重大合同", "业绩预告", "业绩快报", "股权激励",
            "限售", "解禁", "退市", "重整", "举牌",
            "持股变动", "权益变动", "减持计划", "预披露", "被动减持", "质押")

# 风险预算上限：这是你自己愿意承担多少，不是信号。本卡不推荐开仓。
POS = {
    "up":  dict(single=12, total=40, txt="单票 12% / 总仓 40%（最多 3 只）"),
    "base": dict(single=8, total=24, txt="单票 8% / 总仓 24%（最多 3 只）"),
    "cold": dict(single=0, total=0, txt="空仓 0%"),
}

# 回测读数（2024-01-02~2026-11-13，5224 只，693 天，见 out/回测报告.md）
BT_LU_LOW, BT_LU_HIGH = 43, 93      # 涨停数五分位首尾边界
BT_LD_PANIC = 40                    # 跌停家数恐慌线

# 外部事件日历：只作提醒，不作交易信号（日期为触发日，北京时间）
EVENTS = [
    ("2026-12-10 03:00", "FOMC 决议：准备金措辞 / 2027 点阵图 / 沃什回应降息"),
]


def event_lines(date, days=7):
    """未来 N 天内（含当天）的日历事件，供日卡提醒。样本不足/无事件返回 []。"""
    try:
        d0 = dt.date.fromisoformat(date)
    except Exception:
        return []
    out = []
    for ts, txt in EVENTS:
        try:
            d1 = dt.date.fromisoformat(ts[:10])
        except Exception:
            continue
        gap = (d1 - d0).days
        if 0 <= gap <= days:
            when = f"{d1.month}/{d1.day}"
            if len(ts) > 11 and ts[10] == " ":
                when += f" {ts[11:16]}"
            out.append(f"· {when}（{'今天' if gap == 0 else f'T+{gap}'}）{txt}")
    return out


LEVEL_NAME = {"kill": "杀跌", "repair": "修复", "split": "分歧", "shrink": "收缩"}


def short(s, n=14):
    """板块全名太长，去掉「制造业」这类尾巴，保留识别度。"""
    for tail in ("制造业", "服务业", "业"):
        if len(s) > n and s.endswith(tail):
            s = s[: -len(tail)]
    return s if len(s) <= n else s[: n - 1] + "…"


def ma(rows, n):
    closes = [r[4] for r in rows[-n:] if r[4] > 0]
    return sum(closes) / len(closes) if len(closes) == n else None


from pathlib import Path as _Path

GAP_FILE = _Path(HERE) / "out" / "gap_hist.json"


def _load_gap() -> dict:
    import json as _json
    try:
        return _json.loads(GAP_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_gap(date: str, gap: float) -> None:
    import json as _json
    d = _load_gap()
    d[date] = round(gap, 3)
    GAP_FILE.parent.mkdir(exist_ok=True)
    GAP_FILE.write_text(_json.dumps(dict(sorted(d.items())), ensure_ascii=False), encoding="utf-8")

def judge(res):
    """机械判定档位（只用当日宽度数据）。"""
    lu, ld, zb = res["limit_up"], res["limit_down"], res["max_board"]
    if ld >= 40 or lu <= 20:
        return "kill", f"杀跌/退潮（跌停 {ld} 家）"
    if lu >= 60 and ld <= 15:
        return "repair", f"修复（涨停 {lu} 家、跌停 {ld} 家）"
    if lu >= 45:
        return "split", f"分歧（涨停 {lu}、跌停 {ld}）"
    return "shrink", f"收缩（涨停 {lu}、跌停 {ld}、最高 {zb} 板）"


def _norm(code: str) -> str:
    """统一成 sh.600000 形式：同花顺口径给的是 600000.SH，shard 给的是 sh.600000。"""
    if not code:
        return code
    if code[:3] in ("sh.", "sz.", "bj."):
        return code
    body, _, ex = code.partition(".")
    if ex.upper() in ("SH", "SZ", "BJ"):
        return ex.lower() + "." + body
    return code


def _sr_get(series, code):
    """series 的键是无点的 sh603373，同花顺给的是 603373.SH / _norm 之后是 sh.603373，两种都试。"""
    if not series or not code:
        return None
    for k in (code, code.replace(".", ""), _norm(code), _norm(code).replace(".", "")):
        v = series.get(k)
        if v:
            return v
    return None


def fail_txt(w):
    """把「看好」翻译成可证伪的条件：价格位 + 板块状态 + 高度状态。"""
    parts = [f'收盘破 {w["fail_px"]:.2f}（较今收 -5%）',
             f'收盘破 5 日线 {w["fail_ma5"]:.2f}']
    if (w.get("sect_cnt") or 0) >= 3:
        parts.append(f'板块涨停数从 {w["sect_cnt"]} 降到 ≤{w["sect_fail"]}')
    if (w.get("board") or 1) >= 3:
        parts.append("次日未封板")
    return "证伪：" + "或".join(p_ + "，" for p_ in parts[:-1]) + parts[-1] + f'；观察 {w.get("window") or 3} 个交易日'


def observe(res, pool, series, level):
    """观察名单：今日连板>=2 的封板股，取高度最高、成交额最大的 3 只。

    只用于读情绪（高度是否延续），不是买入候选。
    """
    top = [s for s, _ in res["sectors"][:3]]
    board_of = {_norm(x["code"]): int(k) for k, lst in res["ladder"].items() for x in lst}
    # 候选必须来自 ladder（连板梯队），而不是涨停池 lu_codes——同花顺涨停池只回前 200 条，
    # 高板票（如 6 板）常被截断掉，只遍历 lu_codes 会让观察名单漏掉真正的最高板。
    cands, seen = [], set()
    for k, lst in res["ladder"].items():
        try:
            b = int(k)
        except Exception:
            continue
        if b < 2:
            continue
        for x in lst:
            c = _norm(x.get("code") or "")
            if c and c not in seen:
                seen.add(c)
                cands.append(c)
    for raw in res["lu_codes"]:
        c = _norm(raw)
        if c and c not in seen:
            seen.add(c)
            cands.append(c)
    out = []
    pn = {str(k).replace(".", ""): v for k, v in pool.items()}  # 池键带点、ladder 可能给 sh600797
    for raw in cands:
        code = _norm(raw)
        info = (pool.get(code) or pn.get(code.replace(".", "")) or {})
        sr = _sr_get(series, code)
        board = board_of.get(code, 1)
        if not sr or board < 2:
            continue
        close = sr[-1][4]
        m5 = ma(sr, 5)
        if not m5:
            continue
        pct = exact.board_pct(code, info.get("name", ""))
        zt = exact.limit_prices(close, pct)[0]
        amount = (sr[-1][7] or 0) / 1e8
        ind = (info.get("industry") or "").strip()
        # 同行业涨停数：用当日涨停池自己数（THS 板块数据常常只有 "?"，不能直接读 res["sectors"]）
        sect_cnt = 0
        if ind:
            for _c in (res.get("lu_codes") or []):
                _k = _norm(_c)
                _info = (pool.get(_k) or pn.get(_k.replace(".", "")) or {})
                if ((_info.get("industry") or "").strip() == ind):
                    sect_cnt += 1
        hot = sect_cnt >= 3
        if board >= 5:
            why = "高度票，断板即归零，接力赔率差"
        elif not hot:
            why = "不在当日主线板块，缺承接"
        else:
            why = "接力规则没有验证出边际（见下方局限）"
        out.append(dict(code=code, name=info.get("name", ""), industry=info.get("industry", ""),
                        close=close, board=board, zt=zt, m5=m5, amount=amount, hot=hot, why=why,
                        fail_px=round(close * 0.95, 2), fail_ma5=round(m5, 2),
                        sect_cnt=sect_cnt, sect_fail=(max(2, int(round(sect_cnt * 0.45))) if sect_cnt >= 3 else 0),
                        window=3))
    out.sort(key=lambda x: (-x["board"], -x["amount"]))
    return out[:3]


def save_watch(date, watch):
    """把当日观察名单落盘，供下一交易日核对兑现情况。"""
    os.makedirs(OUT, exist_ok=True)
    payload = [{k: w.get(k) for k in ("code", "name", "board", "close", "zt", "amount", "hot",
                                      "fail_px", "fail_ma5", "sect_cnt", "sect_fail", "window")}
               for w in watch]
    path = os.path.join(OUT, f"watch_{date}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"date": date, "items": payload}, f, ensure_ascii=False, indent=1)


def load_watch(date):
    path = os.path.join(OUT, f"watch_{date}.json")
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("items") or []
    except Exception:
        return []


def watch_result(prev_date, watch, series, pool, date):
    """昨天观察名单在今天的结果：封板晋级 / 触板未封 / 断板，以及开→收的走势。"""
    if not watch:
        return [f"· 昨天（{prev_date[5:]}）没有观察名单，今天开始记录"]
    rows, chgs, seals, breaks, fries = [], [], 0, 0, 0
    for w in watch:
        code = w["code"]
        disp = code.split(".")[-1]
        name = w.get("name") or code
        sr = _sr_get(series, code) or []
        bar = next((b for b in reversed(sr) if b[0] == date), None)
        if not bar:
            rows.append(f"· {name} {disp}（昨 {w.get('board', '?')} 板）：今天没有行情（停牌或未交易）")
            continue
        pre, o, h, c = bar[5], bar[1], bar[2], bar[4]
        if not pre or pre <= 0:
            continue
        real_name = pool.get(code, {}).get("name") or name
        lu, _ld, br = exact.classify(code, real_name, c, h, pre)
        po, pc, ph = (o / pre - 1) * 100, (c / pre - 1) * 100, (h / pre - 1) * 100
        chgs.append(pc)
        if lu:
            seals += 1
            tag = f"封板，晋级 {int(w.get('board') or 1) + 1} 板"
        elif br:
            fries += 1
            tag = "触板未封（炸板）"
        else:
            breaks += 1
            tag = "断板，" + ("红盘" if pc > 0 else "绿盘")
        rows.append(f"· {name} {disp}（昨 {w.get('board', '?')} 板）：开 {po:+.1f}% → 收 {pc:+.1f}%"
                    f"（{tag}）｜最高 {ph:+.1f}%")
    if not chgs:
        return rows
    avg = sum(chgs) / len(chgs)
    rows.append("")
    rows.append(f"结果：{len(chgs)} 只里封板 {seals}、炸板 {fries}、断板 {breaks}｜"
                f"平均收盘 {avg:+.1f}%（最强 {max(chgs):+.1f}%、最弱 {min(chgs):+.1f}%）")
    return rows


def readout(res):
    """把当日读数翻译成「它历史上意味着什么」，只做描述，不给指令。"""
    lu, ld, mb = res["limit_up"], res["limit_down"], res["max_board"]
    L = []
    if lu <= BT_LU_LOW:
        L.append(f"· 涨停 {lu} 家，落在最低五分位（≤{BT_LU_LOW}）：宽度冰点。"
                 f"回测里这类日子之后 3 日等权 −0.39%（t=−1.24），冰点不等于买点")
    elif lu >= BT_LU_HIGH:
        L.append(f"· 涨停 {lu} 家，落在最高五分位（≥{BT_LU_HIGH}）：宽度过热。"
                 f"回测里之后 3 日等权 +0.63%（t=2.00），惯性而非反转")
    else:
        L.append(f"· 涨停 {lu} 家，处于中间区间（{BT_LU_LOW}~{BT_LU_HIGH}），宽度本身没有方向性读数")
    if ld >= BT_LD_PANIC:
        L.append(f"· 跌停 {ld} 家 ≥{BT_LD_PANIC}：恐慌日。跌停家数是这批指标里唯一勉强站住的"
                 f"（r=+0.15，t=2.34，恐慌后 3 日 +0.19%），但幅度不够付手续费和滑点")
    else:
        L.append(f"· 跌停 {ld} 家，未到恐慌线 {BT_LD_PANIC}，无均值回归读数")
    L.append(f"· 最高 {mb} 板：连板高度对次日收益没有预测力（r=0.03，t=0.44），只当情绪温度计")
    _pm = res.get("premium_rate")
    if _pm is not None:
        if _pm >= 2.0:
            L.append(f"· 昨日涨停今日溢价 {_pm:+.2f}% ≥2%：5 年回测这类日子次日涨停 59.7 家（基准 54.7，+5.1，t=2.69），"
                     f"情绪偏强；但对次日指数无预测力（+0.05pp，t=0.99）")
        elif _pm < 1.0:
            L.append(f"· 昨日涨停今日溢价 {_pm:+.2f}% <1%：5 年回测这类日子次日涨停 50.4 家（基准 54.7，−4.2，t=−3.59），"
                     f"隔日接力要小心；同样不预测指数")
        else:
            L.append(f"· 昨日涨停今日溢价 {_pm:+.2f}%，处在 1%~2% 的中性区，历史上对次日没有显著读数")
    return L


def _g(x, fmt, unit=""):
    """(值) 形式的变化量；None 就留空，正好 0 写成（0）。"""
    if x is None:
        return ""
    body = "0" if abs(x) < 1e-9 else fmt.format(x)
    return "（" + body + unit + "）"


def _verdict(prev):
    """按「广度 / 尾部 / 高度」三个方向投票，给一句人话判定。"""
    if not prev:
        return ""
    s = 0
    if prev.get("dmed") is not None:          # 广度：中位涨幅的 pp 变化
        s += 1 if prev["dmed"] >= 0.3 else (-1 if prev["dmed"] <= -0.3 else 0)
    if prev.get("dld") is not None:           # 尾部：跌停家数
        s += 1 if prev["dld"] <= -5 else (-1 if prev["dld"] >= 5 else 0)
    if prev.get("dpro") is not None:          # 高度：晋级率
        s += 1 if prev["dpro"] >= 0.05 else (-1 if prev["dpro"] <= -0.05 else 0)
    if prev.get("dl1") is not None:           # 引擎综合分
        s += 1 if prev["dl1"] >= 1 else (-1 if prev["dl1"] <= -1 else 0)
    if s >= 3: return "明显变好"
    if s == 2: return "变好"
    if s == 1: return "略好"
    if s == 0: return "基本没变"
    if s == -1: return "略差"
    if s == -2: return "变坏"
    return "明显变坏"


def ann_lines(codes, names, date, days=3, limit=8):
    """持仓 / 候选票近 N 天的关键公告。返回渲染行（没有关键公告就返回空列表）。"""
    if ann_mod is None or not codes:
        return []
    try:
        d0 = dt.date.fromisoformat(date)
    except Exception:
        d0 = dt.date.today()
    cutoff = d0 - dt.timedelta(days=days)
    hits, u_map = [], {}
    for c in codes:
        try:
            rows = ann_mod.fetch(c, days + 6)  # 接口按自然日给区间，多抓几天再在本地筛
        except Exception as e:
            print(f"[ann] {c}: {e}")
            continue
        nm = names.get(c) or c
        for r in rows:
            try:
                rd = dt.date.fromisoformat(r["date"])
            except Exception:
                continue
            if rd < cutoff or rd > d0:
                continue
            if not any(k in r["title"] for k in ANN_KEYS):
                continue
            hits.append((r["date"], nm, r["title"]))
            u_map[(nm, r["title"])] = r.get("url") or ""
    if not hits:
        return []
    hits.sort(reverse=True)
    out = [f"▍持仓与观察票的公告（近 {days} 日）"]
    facts = 0
    for d, nm, t in hits[:limit]:
        tt = t
        if len(tt) > 44:
            tt = tt[:42] + "…"
        out.append(f"· {d[5:]} {nm} {tt}")
        # 减持/回购/中标这类，把正文里的硬数字带出来（最多 3 次，控制出卡时间）
        if facts < 3 and u_map.get((nm, t)):
            try:
                f = ann_mod.fact_line(t, u_map[(nm, t)])
            except Exception:
                f = ""
            if f:
                out.append(f"    → {f}")
                facts += 1
    if len(hits) > limit:
        out.append(f"  （另有 {len(hits) - limit} 条未显示）")
    out.append("")
    return out


def render(res, state, watch, zha, date, wout=None, paper_lines=None, prev=None, anns=None):
    snap = state["snapshot"]
    level, label = judge(res)
    pos = POS["up"] if level == "repair" else POS["base"] if level in ("split", "shrink") else POS["cold"]
    tier = snap.get("position_tier")
    idx = state.get("index_ret")

    L = []
    A = L.append
    A(f"【{date} 盘后复盘】")
    dl1 = None
    if prev and prev.get("l1") is not None and snap.get("l1") is not None:
        dl1 = snap["l1"] - prev["l1"]
    A(f"判定：{label}" + (f"｜沪深300 {idx*100:+.2f}%" if idx is not None else "")
      + (f'｜L1 {snap["l1"]:.1f}{_g(dl1, "{:+.1f}")}' if snap.get("l1") is not None else ""))
    try:
        _cl = cycle_line(date, res, idx)
        if _cl:
            A(_cl)
    except BaseException as _e:  # noqa: BLE001
        A(f"周期位置 取数失败：{type(_e).__name__}")
    # 头部：国家队实际持仓指标（沪深300ETF 规模 / 沪深300 流通市值）。抓不到就不出这一行。
    try:
        import hs300_etf
        _hs_line = hs300_etf.line(date)
    except Exception as _e:  # noqa: BLE001
        _hs_line = ""
        print(f"[hs300etf] {_e}")
    if _hs_line:
        A(_hs_line)
    A("")
    A("▍今天实际发生了什么")
    _extra = _extra_in(date, res)
    A(f'涨 {res["up"]}{_g(prev and res["up"]-prev["up"], "{:+.0f}")}'
      f' / 跌 {res["down"]}{_g(prev and res["down"]-prev["down"], "{:+.0f}")}'
      f' / 平 {res["flat"]}，中位 {res["median"]:+.2f}%{_g(prev and res["median"]-prev["median"], "{:+.2f}", "pp")}'
      f'，均值 {res["mean"]:+.2f}%' + (f'（宽口径，另含北交所等 {_extra} 只）' if _extra else ''))
    A(f'封板涨停 {res["limit_up"]}{_g(prev and res["limit_up"]-prev["limit_up"], "{:+.0f}")}'
      f'｜跌停 {res["limit_down"]}{_g(prev and res["limit_down"]-prev["limit_down"], "{:+.0f}")}'
      f'｜炸板 {res["broken"]}{_g(prev and res["broken"]-prev["broken"], "{:+.0f}")}'
      f'｜炸板率 {res["fry_rate"]:.2f}{_g(prev and res["fry_rate"]-prev["fry_rate"], "{:+.2f}")}'
      + (f'｜晋级率 {res["promote_rate"]:.2f}'
         + _g(prev and res["promote_rate"]-prev["promote_rate"] if prev and prev.get("promote_rate") is not None else None, "{:+.2f}")
         if res["promote_rate"] is not None else "")
      + (f'｜溢价率 {res["premium_rate"]:+.2f}%'
         + _g((res["premium_rate"] - prev["premium_rate"]) if (res.get("premium_rate") is not None and prev and prev.get("premium_rate") is not None) else None, "{:+.2f}", "pp")
         if res.get("premium_rate") is not None else ""))
    # 口径说明（同花顺池子覆盖时）
    if res.get("src") == "ths" and res.get("local_counts"):
        lc = res["local_counts"]
        A(f'口径：同花顺涨停池/跌停池/炸板池（炸板＝封住过又打开）'
          f'｜本地算法 涨停{lc["limit_up"]}/跌停{lc["limit_down"]}/炸板{lc["broken"]}'
          + ("（一致）" if (lc["limit_up"], lc["limit_down"], lc["broken"]) ==
             (res["limit_up"], res["limit_down"], res["broken"]) else ""))
    # 护盘裂口：指数涨跌 − 个股中位数。只做读数，不做仓位依据（见 out/gap_study 结论）
    if idx is not None:
        gap = idx * 100 - res["median"]
        hist = _load_gap()
        prev_gaps = [hist[k] for k in sorted(hist)[-4:]]
        cum = gap + sum(prev_gaps)
        tail = f"，近 5 日累计 {cum:+.1f}pp" if prev_gaps else ""
        note = "指数被权重托住" if gap >= 1.0 else ("个股强于指数" if gap <= -1.0 else "")
        A(f'护盘裂口 {gap:+.1f}pp（沪深300 {idx*100:+.2f}% − 个股中位 {res["median"]:+.2f}%）{tail}'
          + (f"｜{note}" if note else ""))
        _save_gap(date, gap)
    # 明日风险倍数：2 状态 HMM 压力态概率 → 历史同档次日杀跌率（见 out/hmm_结论.md）
    try:
        import hmm_risk
        _rk = hmm_risk.line(date)
        if _rk:
            A(_rk)
    except Exception as _e:
        print("[hmm_risk]", _e)
    _sec = [(s, n) for s, n in (res.get("sectors") or []) if s and str(s).strip() not in ("", "?", "None")]
    _main = "、".join(f'{short(s)}({n} 只)' for s, n in _sec[:3]) if _sec else "—（涨停池无板块标签）"
    A(f'最高 {res["max_board"]} 板{_g(prev and res["max_board"]-prev["max_board"], "{:+.0f}")}'
      f'｜主线 {_main}')
    A("梯队：" + "｜".join(f'{k}板 ' + "、".join(x["name"] for x in res["ladder"][k][:5] if x.get("name"))
                          for k in sorted(res["ladder"], key=lambda x: -int(x))[:3]))
    _st = res.get("structure") or {}
    if _st:
        _gap = f'·断档 {_st.get("gap_n") or 0} 层' if (_st.get("gap_n") or 0) >= 2 else ""
        A(f'结构：{_st["verdict"]}（高度 {_st["max_board"]} 板·梯队 {_st["layers"]} 层{_gap}'
          f'｜晋级 {res["promote_rate"] if res.get("promote_rate") is not None else "-"}'
          f'·炸板率 {res["fry_rate"]}｜扩散 {_st["n_diff"]} 个行业）')
    # 判定回填：把每天的档位判定落成记录、回填次日结果算命中率；按档位拆开，样本不足的行自动省略
    try:
        _jl = judge_log.summary_lines(20)
    except Exception as _e:
        _jl = []
        print("[judge_log]", _e)
    for _ln in _jl:
        A(_ln)
    # 三条纪律：外部心法落成可执行规则（盘前推演 / 只止损不补仓 / 按档位出手）
    _vch = (_st or {}).get("verdict", "")
    _disc = []
    if _vch == "共振":
        _disc.append(f"①盘前推演：结构共振，明日先看高度能否守住 {_st.get('max_board')} 板、梯队不塌；"
                     f"把观察名单 {len(watch)} 只的 20 日线写死在纸上，开盘只执行不改判")
    elif _vch == "断层":
        _disc.append("①盘前推演：结构断层，明日默认空仓/轻仓；把今天缩量抗跌的票记进名单，"
                     "等修复档再出手——盘前把「不交易」也写成计划")
    else:
        _disc.append(f"①盘前推演：结构半共振，明日只做名单内 {len(watch)} 只；开盘前把买卖条件写死，盘中不临时加戏")
    _disc.append("②只止损不补仓：破 20 日最低收盘＝走人（历史：破位后 20 日 −2.04%，未破 +0.43%）；"
                 "跌了不买第二次，摊低成本是最贵的习惯")
    if level == "kill":
        _disc.append("③kill 档建名单：今天 kill 档，不砍不追；把未跌停、缩量抗跌的票记进名单"
                     "（kill 档后 20 日 +1.44%），等 repair 再出手")
    else:
        _lb = {"kill": "杀跌", "repair": "修复", "split": "分化", "shrink": "收缩"}.get(level, level)
        _disc.append(f"③按档位出手：今天{_lb}档；repair 档只做首板高开 0~3% 且收盘>开盘"
                     "（历史 +0.96%、t=4.83），其余档只观察不建仓")
    A("") 
    A("▍纪律（心法落成规则）")
    for _d in _disc:
        A("· " + _d)
    if prev:
        A(f'较前一交易日（{prev["date"][5:]}）：' + _verdict(prev)
          + (f'（L1 {prev["dl1"]:+.1f}）' if prev.get("dl1") is not None else ""))
        A('  广度 中位 ' + ("%+.2fpp" % prev["dmed"] if prev.get("dmed") is not None else "-")
          + '｜尾部 跌停 ' + ("%+.0f 家" % prev["dld"] if prev.get("dld") is not None else "-")
          + '｜高度 晋级率 ' + ("%+.2f" % prev["dpro"] if prev.get("dpro") is not None else "-")
          + '、最高板 ' + ("%+.0f" % (prev.get("dmb") if prev.get("dmb") is not None else 0))
          + ('｜溢价率 ' + ("%+.2fpp" % prev["dprem"] if prev.get("dprem") is not None else "-")))
    A("")
    A("▍这些读数历史上意味着什么")
    L.extend(readout(res))
    A("")
    A("▍昨天观察名单的结局")
    L.extend(wout or ["· 昨天没有观察名单"])
    A("")
    A("▍今天的观察名单（明天核对）")
    if not watch:
        A("· 今天没有连板≥2 的封板股，高度断档，明天没有观察对象")
    for i, c in enumerate(watch, 1):
        code6 = str(c["code"]).replace(".", "")[-6:]
        nm = (c.get("name") or "").strip() or code6
        ind = (c.get("industry") or "").strip()[:10] or "—"
        head = f'{nm} {code6}' if nm != code6 else code6
        A(f'{i}. {head}（{c["board"]}板｜收 {c["close"]:.2f}｜成交 {c["amount"]:.1f} 亿｜'
          f'{ind}｜{"主线" if c["hot"] else "非主线"}）')
        A(f'   看：明天能否 {c["board"]+1} 板（封板价 {c["zt"]:.2f}）；断板=本轮高度归零')
        A(f'   只观察：{c["why"]}')
        A("   " + fail_txt(c))
    A("")
    A("▍明确不追")
    top_board = max(int(k) for k in res["ladder"]) if res["ladder"] else 0
    if top_board >= 4:
        names = "、".join(f'{x["name"]}({top_board}板)' for x in res["ladder"][str(top_board)][:3])
        A(f'· {names} —— 高度票不接，等断板后再看')
    if zha:
        txt = "、".join(f'{nm}(收 {chg:+.1f}%，触板未封)' for nm, chg in zha)
        A(f'· 今日炸板 {txt} —— 退潮期次日多为低开，不抄')
    A("")
    if anns:
        L.extend(anns)
    if paper_lines:
        L.extend(paper_lines)
        A("")
    _ev = event_lines(date)
    if _ev:
        A("▍事件日历（只提醒，不作信号）")
        L.extend(_ev)
        A("")
    A("▍口径与局限")
    A("· 封板 = 收盘价等于交易所涨停价（腾讯快照 47/48 字段），不是 ±9.5% 阈值")
    A("· 观察名单只做兑现核对：昨天列出的票今天逐只标结局（封板晋级 / 触板未封 / 断板，并给开盘→收盘的走势），然后再列新的一批")
    A("· 这一张卡不含买卖建议、不含仓位建议；观察名单是情绪温度计，不是候选池")
    A("· 不构成投资建议")
    return "\n".join(L)


def main():
    try:  # 控制台是 GBK，卡片里有 − / → 这类符号，直接 print 会崩
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    args = sys.argv[1:]
    dates = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(SNAPDIR, "*.json")))
    date = args[args.index("--date") + 1] if "--date" in args else (dates[-1] if dates else None)
    if not date:
        raise SystemExit("no snapshot; run fetch_snap.py")
    push = "--no-push" not in args
    if os.environ.get("WX_NO_PUSH", "").lower() in ("1", "true", "yes"):
        push = False  # 云端没有微信 context token 时用这个开关

    ths_pools = None
    if ths_mod is not None:
        try:
            ths_pools = ths_mod.cached(date, "pools")
            if (ths_pools.get("limit_up") or {}).get("total") is None:
                ths_pools = None
        except Exception as e:
            print(f"[ths] {e}")
            ths_pools = None
    res = compute(date, ths=ths_pools)
    state = engine_run.run(date)
    pool = load_pool()
    series = merge_all(load_history(), load_snapshots(upto=date), date)
    prev = None
    try:
        ds = sorted(os.path.basename(x)[:10] for x in glob.glob(os.path.join(SNAPDIR, "*.json")))
        if date in ds and ds.index(date) > 0:
            pd = ds[ds.index(date) - 1]
            pd_ths = None
            if ths_mod is not None:
                try:
                    pd_ths = ths_mod.cached(pd, "pools")
                except Exception:
                    pd_ths = None
            pr = compute(pd, pool, load_history(), load_snapshots(upto=date), ths=pd_ths)
            pl1 = None
            pf = os.path.join(OUT, f"state_{pd}.json")
            if os.path.exists(pf):
                with open(pf, encoding="utf-8") as f:
                    pl1 = json.load(f).get("snapshot", {}).get("l1")
            dl1 = None
            if pl1 is not None and state["snapshot"].get("l1") is not None:
                dl1 = state["snapshot"]["l1"] - pl1
            prev = dict(date=pd, l1=pl1, dl1=dl1, dmb=res["max_board"] - pr["max_board"],
                        up=pr["up"], down=pr["down"], median=pr["median"],
                        limit_up=pr["limit_up"], limit_down=pr["limit_down"], broken=pr["broken"],
                        fry_rate=pr["fry_rate"], max_board=pr["max_board"],
                        promote_rate=pr["promote_rate"],
                        premium_rate=pr.get("premium_rate"),
                        dmed=res["median"] - pr["median"],
                        dlu=res["limit_up"] - pr["limit_up"],
                        dld=res["limit_down"] - pr["limit_down"],
                        dpro=(None if res["promote_rate"] is None or pr["promote_rate"] is None
                              else res["promote_rate"] - pr["promote_rate"]),
                        dprem=(None if res.get("premium_rate") is None or pr.get("premium_rate") is None
                               else res["premium_rate"] - pr["premium_rate"]))
    except Exception as e:
        print(f"[prev] {e}")
    level, _ = judge(res)
    watch = observe(res, pool, series, level)
    zha = []
    def _amt(c):
        sr = _sr_get(series, _norm(c))
        return -(sr[-1][7] if sr else 0)
    for c in sorted(res["zha_codes"], key=_amt)[:3]:
        key = _norm(c)
        sr = _sr_get(series, key)
        if sr and sr[-1][5]:
            zha.append((pool.get(key, {}).get("name", key.split(".")[-1]), (sr[-1][4] / sr[-1][5] - 1) * 100))
    p_lines = []
    try:
        paper_mod.advance(date)
        p_lines = paper_mod.report()
    except Exception as e:
        print(f"[paper] {e}")
    prev_watch = load_watch(prev["date"]) if prev else []
    wout = watch_result(prev["date"], prev_watch, series, pool, date) if prev else []
    # 公告：只看持仓 + 今日观察票，避免整卡变成公告流水
    a_lines = []
    try:
        acc = paper_mod.load()
        codes = [p["code"] for p in acc.get("positions", [])] + [p["code"] for p in acc.get("pending", [])]
        codes += [c["code"] for c in watch]
        seen, uniq = set(), []
        for c in codes:
            if c not in seen:
                seen.add(c)
                uniq.append(c)
        a_lines = ann_lines(uniq, {k: v.get("name", k) for k, v in (pool or {}).items()}, date)
    except Exception as e:
        print(f"[ann] {e}")
    text = render(res, state, watch, zha, date, wout, p_lines, prev, a_lines)
    save_watch(date, watch)

    # 明日候选（妖股首板·只观察）—— 组合规则见 tools/yaogu_combo.py 与 out/妖股三阶段_回测.md
    try:
        sys.path.insert(0, os.path.join(HERE, "tools"))
        import yaogu_cand  # noqa: E402
        _cand = yaogu_cand.card_lines(date)
        if _cand:
            _block = "\n".join(_cand)
            _anchor = "\n▍口径与局限"
            if _anchor in text:
                text = text.replace(_anchor, "\n" + _block + "\n" + _anchor, 1)
            else:
                text = text + "\n\n" + _block
    except Exception as _e:  # 候选段失败不能拖垮日卡
        print(f"[yaogu] {_e}")

    # 指定关注票的收盘复核（data/focus.json）
    try:
        import focus_check  # noqa: E402
        _focus = focus_check.lines(date)
        if _focus:
            _block = "\n".join(_focus)
            _anchor = "\n▍口径与局限"
            if _anchor in text:
                text = text.replace(_anchor, "\n" + _block + "\n" + _anchor, 1)
            else:
                text = text + "\n\n" + _block
    except Exception as _e:
        print(f"[focus] {_e}")

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"daily_{date}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"\n[saved] {path} ({len(text)} chars)")
    marker = os.path.join(OUT, ".last_daily")
    done = open(marker, encoding="utf-8").read().strip() if os.path.exists(marker) else ""
    if push and done == date and "--force" not in args:
        print(f"[skip] {date} 已经推送过（要重发加 --force）")
        return 0
    if push:
        for i in range(3):
            r = subprocess.run([sys.executable, "im_push.py", "--file", path], cwd=HERE)
            print(f"[push] attempt {i + 1} exit={r.returncode}")
            if r.returncode == 0:
                with open(marker, "w", encoding="utf-8") as f:
                    f.write(date)
                return 0
            if i < 2:
                time.sleep(15)
        qdir = os.path.join(OUT, "pending")
        os.makedirs(qdir, exist_ok=True)
        with open(os.path.join(qdir, f"{date}.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        print(f"[queued] 推送失败，卡片已存 out/pending/{date}.txt；微信要求先有一条入站消息才允许主动发送")
        return 1
    return 0


# ---------------- 周期位置（老龙头断板 → 新周期起点 的口径） ----------------
_CYCLE_CACHE = os.path.join(HERE, "out", "cycle_cache.json")


def _cycle_rows(date, res):
    """最近 12 个交易日的 [日期, 最高板, 涨停家数, 晋级率]。带磁盘缓存，避免每天重算。"""
    cache = {}
    try:
        with open(_CYCLE_CACHE, encoding="utf-8") as f:
            cache = json.load(f)
    except Exception:  # noqa: BLE001
        cache = {}
    snaps = load_snapshots(upto=date)
    days = sorted(k for k in snaps if k <= date)[-21:]
    out = []
    for d in days:
        if d == date:
            row = [d, res.get("max_board") or 0, res.get("limit_up") or 0,
                   res.get("promote_rate") or 0]
        elif isinstance(cache.get(d), list) and len(cache[d]) == 4:
            row = cache[d]
        else:
            try:
                r = compute(d)
                row = [d, r.get("max_board") or 0, r.get("limit_up") or 0,
                       r.get("promote_rate") or 0]
            except BaseException:  # noqa: BLE001
                continue
        out.append(row)
        cache[row[0]] = row
    try:
        os.makedirs(os.path.dirname(_CYCLE_CACHE), exist_ok=True)
        with open(_CYCLE_CACHE, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except Exception:  # noqa: BLE001
        pass
    return out


def _extra_in(date, res):
    """快照只数与 compute 统计只数的差（compute 用合并日线，含北交所），返回额外只数。"""
    fp = os.path.join(HERE, "data", "snap", f"{date}.json")
    if not os.path.exists(fp):
        return 0
    try:
        with open(fp, encoding="utf-8") as f:
            d = json.load(f)
        n_snap = len((d.get("rows") or {}))
        n_all = int(res.get("stocks") or 0)
        return max(0, n_all - n_snap)
    except Exception:
        return 0


def _top_turnover(date, res, mb):
    """当日最高板那批票的平均换手率（%）。直接读快照 rows（metrics.load_pool() 不带行情）。"""
    try:
        codes = (res.get("ladder") or {}).get(str(mb)) or []
        if not codes:
            return None
        fp = os.path.join(HERE, "data", "snap", f"{date}.json")
        if not os.path.exists(fp):
            return None
        with open(fp, encoding="utf-8") as f:
            snap = json.load(f)
        rows = snap.get("rows") or {}
        vals = []
        for it in codes:
            c = it.get("code") if isinstance(it, dict) else it
            if not c:
                continue
            k = str(c).replace(".", "")
            forms = (k, k[:2] + "." + k[2:] if len(k) >= 8 else k, str(c))
            for fm in forms:
                row = rows.get(fm)
                if row and row.get("turnover"):
                    vals.append(float(row["turnover"]))
                    break
        return sum(vals) / len(vals) if vals else None
    except Exception:
        return None


def cycle_line(date, res, idx=None):
    """「周期位置」一行；数据不足返回空串。"""
    rows = _cycle_rows(date, res)
    if not rows:
        return ""
    mb, lu, pr = rows[-1][1], rows[-1][2], rows[-1][3]
    start = None
    for i in range(len(rows) - 2, -1, -1):
        if rows[i][1] <= 2 or rows[i][2] < 40:
            start = i
            break
    n = (len(rows) - start) if start is not None else len(rows)
    cyc = rows[start:] if start is not None else rows
    mx_cycle = max(r[1] for r in cyc[:-1]) if len(cyc) > 1 else 0
    if lu < 40 or mb <= 2:
        phase = "冰点"
    elif mb >= mx_cycle and (pr or 0) >= 0.35:
        phase = "加速"
    elif mb < mx_cycle and (pr or 0) < 0.25:
        phase = "退潮"
    elif mb <= 3:
        phase = "启动"
    else:
        phase = "发酵"
    env = ""
    try:
        with open(os.path.join(HERE, "out", "index_daily.json"), encoding="utf-8") as f:
            idxd = json.load(f)
        sh = (idxd.get("sh000001") or {}).get("rows") or []
        closes = [(r[0], float(r[2])) for r in sh if r[0] <= date]
        if closes:
            k = 0
            for i in range(len(closes) - 1, 0, -1):
                if closes[i][1] < closes[i - 1][1]:
                    k += 1
                else:
                    break
            env = (f"｜上证连阴 {k} 日" if k else "｜上证未收阴")
            if closes[-1][0] != date:
                env += f"（截至 {closes[-1][0][5:]}）"
    except Exception:  # noqa: BLE001
        pass
    # ---- 拐点类型（作手彩田路口径的机械版）----
    tags = []
    prev = rows[-2] if len(rows) >= 2 else None
    if len(cyc) > 1 and mb > mx_cycle and mb >= 4 and phase != "冰点":
        tags.append("突破天花板")
    _to = _top_turnover(date, res, mb)
    if _to is not None and _to >= 20 and (pr or 0) >= 0.30:
        tags.append(f"放量分歧（最高板换手 {_to:.0f}%）")
    if prev and prev[1] > mb and (prev[3] - pr) >= 0.10:
        tags.append("缩量分歧")
    if prev and idx is not None and idx < 0 and mb >= prev[1]:
        tags.append("逆势抱团")
    tag = "/".join(tags) if tags else "无"

    origin = rows[start][0] if start is not None else rows[0][0]
    head = f"周期位置 {phase}期第 {n} 日（起点 {origin}）｜最高 {mb} 板｜涨停 {lu} 家"
    return head + (f"｜晋级率 {pr:.2f}" if pr else "") + env + f"｜拐点 {tag}"


if __name__ == "__main__":
    sys.exit(main())
