"""购买建议：session-d17353b0 那份「27 位游资全市场回测」的累计收益前三名。

来源与口径（照抄 D:/新建文件夹/yz2 的 strategies.py + engine.py，未改规则）：
  样本 沪深主板 3194 只（剔除创业板/科创板）× 693 个交易日（2024-01-02 ~ 2026-11-13）
  信号 t 日收盘算 → t+1 开盘买 → 最多同时持 8 只等权 → T+1
  一字板买不到跳过、开盘涨幅 >9.5% 不追、成本 佣金0.025%/边 + 印花0.05% + 滑点0.1%/边
  排序口径 = **无止损**的累计净收益（报告里的名次就是这么排的）

前三名
  1 乔帮主 S20    回踩 5 日线缩量低吸   1112 笔 胜率 50.0% 单笔 +0.72% 累计 +40.1% PF1.19 回撤 -44.6%  持8日 止损5%
  2 炒股养家 S04  情绪冰点低吸          598 笔 胜率 49.7% 单笔 +0.70% 累计 +23.1% PF1.19 回撤 -30.1%  持5日 止损4%
  3 爱在冰川 S15  回踩 10 日线缩量低吸  1073 笔 胜率 47.0% 单笔 +0.24% 累计 +2.8%  PF1.06 回撤 -47.1%  持8日 止损5%

⚠ 必须一起说的事实：名次是「无止损」口径。按它们各自设计的止损跑，乔帮主 -53.4%、
  爱在冰川 -54.5%，只有炒股养家还剩 +5.3%。报告自己也写了「27 套里 25 套加止损变差」。

信号定义（与 yz2 逐条一致；唯一替换：成交量 V 换成成交额 amt 做同样比值）
  pullback(ma, tol, max_vr):
      M = MA(ma) 收盘均值
      L <= M*(1+tol) 且 C >= M*(1-tol)        # 最低价踩到均线、收盘没跌破
      amt / mean(amt[-5:-1]) <= max_vr        # 缩量（不含当日）
      C/C[-20]-1 > 0.05 且 C > MA20           # 中期仍强
  ice(drop_days=3, min_drop=-6%, need_ld=8):
      近 3 日内至少一天下跌
      C/C[-5]-1 <= -6%
      C < MA20
      amt >= 0.8 亿
      当日全市场跌停家数 >= 8
"""
from __future__ import annotations

import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exact  # noqa: E402
from metrics import load_pool, load_history, load_snapshots, merge_all  # noqa: E402

MIN_BARS = 26
LIQ_TOP = 300      # 只做主板成交额前 300 名（≈大票/机构票；2026-11-19 中信观点 + 本机回测）
# 同行业最多几只（5 年回测 2021-11-22~2026-11-19：不限净值1.117/回撤-50.2%，cap2 1.152/-49.6%，cap1 反降到1.067）
IND_CAP = 2
# 回测的样本池：沪深主板（剔除 30x 创业板 / 68x 科创板 / 北交所），3194 只
MAIN = ("sh.60", "sz.00")

# 2026-11-17 用户定「1和2」：①乔帮主回踩 5 日线加回来做第二档，只在修复档开；
# ②按参数敏感性（sweep.py）重定两条的持有期与止损——两条都改成「持 3 日、不设机械止损」，
#    因为 scan 出来的数据是：止损越紧越差（止损率 50~70%），宽止损/不止损才是唯一较优的一档。
#    注意：这是「在本卡口径下最少亏」的参数，不是「能赚钱」的参数，见 out/sweep.json。
STRATS = [
    dict(tag="S04", name="炒股养家", arch="ice", stop=0.0, hold=3, gate=None, advise=False,
         stats="598 笔 · 胜率 49.7% · 单笔 +0.70% · 累计 +23.1% · PF 1.19 · 回撤 -30.1%",
         with_stop="+5.3%",
         sweep="-0.25%/笔（t=-1.09，持3日、不止损）"),
    dict(tag="S20", name="乔帮主", arch="pullback5", stop=0.0, hold=3, gate="repair", idx_ma=True,
         stats="1112 笔 · 胜率 50.0% · 单笔 +0.72% · 累计 +40.1% · PF 1.19 · 回撤 -44.6%",
         with_stop="-53.4%",
         sweep="+0.04%/笔（t=+0.17，持3日、不止损、只在修复档）"),
]
STRATS_OFF = [
    dict(tag="S15", name="爱在冰川", arch="pullback10", stop=5.0, hold=8,
         stats="1073 笔 · 胜率 47.0% · 单笔 +0.24% · 累计 +2.8% · PF 1.06 · 回撤 -47.1%",
         with_stop="-54.5%"),
]


def _chg(rows, i):
    if i < 1:
        return None
    pc = rows[i][5]
    if not pc or pc <= 0:
        return None
    return (rows[i][4] / pc - 1) * 100


def _ma(rows, i, n):
    if i < n - 1:
        return None
    vals = [rows[j][4] for j in range(i - n + 1, i + 1)]
    if any(v is None or v <= 0 for v in vals):
        return None
    return sum(vals) / n


def _vr(rows, i, n=5):
    """量比：当日成交额 / 前 n 日均额（不含当日，与回测的 vma5 一致）。"""
    if i < n:
        return None
    vals = [rows[j][7] or 0 for j in range(i - n, i)]
    if not any(vals):
        return None
    return (rows[i][7] or 0) / (sum(vals) / n)


def _sig_pullback(rows, i, ctx, ma=5, tol=0.02, max_vr=1.0):
    if i < 21:
        return None
    M = _ma(rows, i, ma)
    ma20 = _ma(rows, i, 20)
    if not M or not ma20:
        return None
    C, L = rows[i][4], rows[i][3]
    if not L or not C or C <= ma20:
        return None
    c20 = rows[i - 20][4]
    if not c20 or c20 <= 0:
        return None
    ret20 = (C / c20 - 1) * 100
    if ret20 <= 5:
        return None
    if not (L <= M * (1 + tol) and C >= M * (1 - tol)):
        return None
    vr = _vr(rows, i)
    if vr is None or vr > max_vr:
        return None
    return dict(chg=_chg(rows, i) or 0.0, score=(rows[i][7] or 0), ref=M, ref_name=f"{ma} 日线",
                why=f"最低 {L:.2f} 踩回 {ma} 日线 {M:.2f}，缩量 {vr:.2f} 倍，20 日仍涨 {ret20:+.0f}%")


def _sig_pullback5(rows, i, ctx):
    return _sig_pullback(rows, i, ctx, ma=5, tol=0.02, max_vr=1.0)


def _sig_pullback10(rows, i, ctx):
    return _sig_pullback(rows, i, ctx, ma=10, tol=0.02, max_vr=0.9)


def _sig_ice(rows, i, ctx, drop_days=3, min_drop=-6.0, need_ld=8):
    if i < 20:
        return None
    c5 = rows[i - 5][4]
    C = rows[i][4]
    ma20 = _ma(rows, i, 20)
    if not c5 or not C or not ma20 or C >= ma20:
        return None
    ret5 = (C / c5 - 1) * 100
    if ret5 > min_drop:
        return None
    downs = []
    for k in range(drop_days):
        if i - k < 0:
            break
        c = _chg(rows, i - k)
        if c is None:
            return None
        downs.append(c)
    if not any(c < 0 for c in downs):
        return None
    amt_yi = (rows[i][7] or 0) / 1e8
    if amt_yi < 0.8:
        return None
    ld = ctx.get("mkt_ld") or 0
    if ld < need_ld:
        return None
    return dict(chg=_chg(rows, i) or 0.0, score=-ret5, ref=ma20, ref_name="20 日线",
                why=f"5 日跌 {ret5:+.1f}%、收盘 {C:.2f} 在 20 日线 {ma20:.2f} 下方，"
                    f"全市场跌停 {ld} 家 ≥ {need_ld}")


SIG = {"pullback5": _sig_pullback5, "pullback10": _sig_pullback10, "ice": _sig_ice}


def _streak(rows, code, name):
    """从最后一根往前数连续封板天数（用交易所限幅价反推）。"""
    n = 0
    for j in range(len(rows) - 1, -1, -1):
        lu, _, _ = exact.classify(code, name, rows[j][4], rows[j][2], rows[j][5])
        if not lu:
            break
        n += 1
        if n >= 30:
            break
    return n


def _cap_pick(ranked, top_n, cap):
    """按打分取前 top_n 只，但同一行业最多 cap 只（cap=0 表示不限）。"""
    if not cap:
        return ranked[:top_n]
    picked, used = [], {}
    for x in ranked:
        ind = (x.get("industry") or "?")[:3]
        if used.get(ind, 0) >= cap:
            continue
        used[ind] = used.get(ind, 0) + 1
        picked.append(x)
        if len(picked) >= top_n:
            break
    return picked


_IDX_ROWS = None


def _idx_rows():
    """沪深300 日线（out/index_daily.json），行格式 [date, open, close, high, low, vol]。"""
    global _IDX_ROWS
    if _IDX_ROWS is None:
        try:
            with open(os.path.join(HERE, "out", "index_daily.json"), encoding="utf-8") as f:
                _IDX_ROWS = json.load(f).get("sh000300", {}).get("rows") or []
        except Exception:
            _IDX_ROWS = []
    return _IDX_ROWS


def _idx_ma(date, n=20):
    """返回 (当日收盘, MA20)；数据不足返回 (None, None)。"""
    rows = _idx_rows()
    for i, r in enumerate(rows):
        if r[0] == date:
            if i < n - 1:
                return None, None
            cl = r[2]
            ma = sum(x[2] for x in rows[i - n + 1:i + 1]) / float(n)
            return cl, ma
    return None, None


def scan(date, pool=None, series=None, res=None, top_n=3, level=None, liq_top=None):
    """返回 [(策略, [候选...], 触发总数)]，候选按回测里的打分降序。"""
    pool = pool or load_pool()
    if series is None:
        series = merge_all(load_history(), load_snapshots(upto=date), date)
    # 冰点闸门的口径必须与回测一致：只数沪深主板的跌停家数
    mkt_ld = 0
    for code, rows in series.items():
        if not code.startswith(MAIN) or not rows or rows[-1][0] != date or len(rows) < 2:
            continue
        info = pool.get(code, {})
        _, dn, _ = exact.classify(code, info.get("name", ""), rows[-1][4], rows[-1][2], rows[-1][5])
        if dn:
            mkt_ld += 1
    ctx = dict(mkt_ld=mkt_ld)
    # 流动性门槛：20 日均成交额排名（中信：小微盘持续失血；本机回测 S04 加闸门后 -0.20%→+0.07%）
    liq_top = LIQ_TOP if liq_top is None else liq_top
    amt20 = {}
    if liq_top:
        for code, rows in series.items():
            if not code.startswith(MAIN) or not rows or rows[-1][0] != date or len(rows) < 20:
                continue
            v = [r[7] or 0 for r in rows[-20:]]
            amt20[code] = sum(v) / len(v)
        order = sorted(amt20.items(), key=lambda kv: -kv[1])
        amt20 = {c: k + 1 for k, (c, _v) in enumerate(order)}
    hits = {s["tag"]: [] for s in STRATS}
    for code, rows in series.items():
        if not code.startswith(MAIN) or not rows or rows[-1][0] != date or len(rows) < MIN_BARS:
            continue
        info = pool.get(code, {})
        name = info.get("name", "")
        if "ST" in name.upper() or "退" in name:
            continue
        close = rows[-1][4]
        if not close:
            continue
        if liq_top and amt20.get(code, 10 ** 9) > liq_top:
            continue
        i = len(rows) - 1
        for s in STRATS:
            got = SIG[s["arch"]](rows, i, ctx)
            if not got:
                continue
            hits[s["tag"]].append(dict(
                code=code, name=name, industry=info.get("industry", ""), close=close,
                amount=(rows[-1][7] or 0) / 1e8, chg=got["chg"], why=got["why"],
                score=got["score"], board=_streak(rows, code, name),
                ref=got.get("ref"), ref_name=got.get("ref_name", ""),
            ))
    out = []
    for s in STRATS:
        ranked = sorted(hits[s["tag"]], key=lambda x: -x["score"])
        gate = s.get("gate")
        # 档位不对就整条关掉（用档位代替止损）；
        # kill（跌停≥40 或 涨停≤20）单独显式拦一道，防止以后把 gate 放宽时漏掉崩盘日
        blocked = bool(gate) and (level != gate or (level or "") == "kill")
        # 第二道闸：沪深300 收盘站上 MA20 才做（回测：2024+ 由 +0.07%/笔 提到 +0.12%，回撤 -56%→-30%）
        if not blocked and s.get("idx_ma"):
            _c, _m = _idx_ma(date)
            if _c and _m and _c <= _m:
                blocked = True
        lst = [] if blocked else _cap_pick(ranked, top_n, IND_CAP)
        for x in lst:
            x["strat"] = s
        out.append((s, lst, 0 if blocked else len(ranked)))
    return out


def brief(scan_result):
    return "｜".join(f'{s["name"]}{tot}' for s, lst, tot in scan_result)


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else None
    if not d:
        import glob
        dates = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(HERE, "data", "snap", "*.json")))
        d = dates[-1]
    for s, lst, tot in scan(d):
        print(f'\n[{s["tag"]} {s["name"]}] {s["stats"]} ｜ 持{s["hold"]}日 止损-{s["stop"]:.0f}%'
              f' → 触发 {tot} 只，列前 {len(lst)}')
        for x in lst:
            print(f'  {x["name"]} {x["code"]} 收 {x["close"]:.2f} 涨 {x["chg"]:+.1f}% 成交 {x["amount"]:.1f}亿')
            print(f'    {x["why"]}')
