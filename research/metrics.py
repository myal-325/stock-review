"""当日全市场宽度与情绪指标（严格口径 = 收在交易所涨跌停价上），从「历史 shard + 当日快照」合并算出。

用法：python metrics.py [--date 2026-11-13]
输出：out/metrics_<date>.json + 控制台摘要
"""
from __future__ import annotations

import glob
import json
import os
import statistics
import sys
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import exact  # noqa: E402

PROJ = os.environ.get("WX_PROJ") or (
    HERE if os.path.exists(os.path.join(HERE, "src")) else
    r"D:\sc\123456\新建文件夹\yal\yal\yal-a股")
OUT = os.path.join(HERE, "out")
SNAPDIR = os.path.join(HERE, "data", "snap")


def load_pool():
    for cand in (os.path.join(HERE, "_pool.json"), os.path.join(PROJ, "_pool.json")):
        if os.path.exists(cand):
            with open(cand, encoding="utf-8") as f:
                return {p["code"]: p for p in json.load(f)}
    raise FileNotFoundError("_pool.json 不在仓库根，也不在 PROJ 下")


def load_history():
    """code -> list[[date, open, high, low, close, preclose, volume, amount, turnover]]（升序）"""
    hist = {}
    shards = []
    for base in (os.path.join(PROJ, "_data"), os.path.join(HERE, "data", "hist_recent")):
        shards += sorted(glob.glob(os.path.join(base, "shard_*.jsonl")))
    for path in shards:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                o = json.loads(line)
                by_date = hist.setdefault(o["code"], {})
                for r in o["rows"]:
                    try:
                        by_date[r[0]] = [r[0], float(r[2]), float(r[3]), float(r[4]),
                                         float(r[5]), float(r[6]), float(r[7] or 0),
                                         float(r[8] or 0), float(r[9] or 0)]
                    except (ValueError, IndexError):
                        continue
    return {code: [rows[d] for d in sorted(rows)] for code, rows in hist.items()}


def load_snapshots(upto=None):
    snaps = {}
    for path in sorted(glob.glob(os.path.join(SNAPDIR, "*.json"))):
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
        d = obj["date"]
        if upto and d > upto:
            continue
        rows = {}
        for k, v in obj["rows"].items():
            rows[k] = v                      # 原样：sz.000530
            rows.setdefault(k.replace(".", ""), v)   # 无点别名：sz000530（hist 用的键）
        snaps[d] = rows
    return snaps


def merge_series(hist, snaps, upto):
    """code -> rows（shard 到 upto 的历史 + upto 当日快照）

    注意：只合并 upto 当天。要用「含所有中间交易日」的序列（算 MA/新高/连板）请用 merge_all。
    """
    series = {}
    for code, rows in hist.items():
        series[code] = [r for r in rows if r[0] <= upto]
    for code, b in (snaps.get(upto) or {}).items():
        if "." in code or b.get("open") is None:
            continue          # 跳过 sz.000530 这类带点别名，避免同一只票被算两次
        bar = [upto, b["open"], b["high"], b["low"], b["close"], b["preclose"],
               (b["volume"] or 0) * 100, (b["amount_wan"] or 0) * 1e4, b["turnover"] or 0.0]
        rows = series.setdefault(code, [])
        if rows and rows[-1][0] == upto:
            rows[-1] = bar
        else:
            rows.append(bar)
    return series


def merge_all(hist, snaps, upto):
    """code -> rows：shard 历史 + 截至 upto 的每一天快照（按日期升序，同日快照覆盖 shard）。

    shard 停在 2026-11-13，之后每个交易日只有快照，所以算 20 日新高/5 日均额/连板
    必须用这一版，否则序列会缺日。
    """
    series = {}
    for code, rows in hist.items():
        series[code] = [r for r in rows if r[0] <= upto]
    for d in sorted(snaps):
        if d > upto:
            continue
        for code, b in (snaps[d] or {}).items():
            if "." in code or b.get("open") is None:
                continue
            bar = [d, b["open"], b["high"], b["low"], b["close"], b["preclose"],
                   (b["volume"] or 0) * 100, (b["amount_wan"] or 0) * 1e4, b["turnover"] or 0.0]
            rows = series.setdefault(code, [])
            if rows and rows[-1][0] == d:
                rows[-1] = bar
            elif not rows or rows[-1][0] < d:
                rows.append(bar)
    return series


def compute(date, pool=None, hist=None, snaps=None, ths=None):
    pool = pool or load_pool()
    hist = hist or load_history()
    snaps = snaps if snaps is not None else load_snapshots(upto=date)
    snap = snaps.get(date)
    if not snap:
        raise SystemExit(f"no snapshot for {date}; run fetch_snap.py first")
    series = merge_all(hist, snaps, date)   # 必须含中间交易日：连板/昨日涨停溢价都要逐日序列
    _pool_n = {}
    for _k, _v in pool.items():
        _pool_n.setdefault(str(_k).replace(".", ""), _v)

    def _pinfo(c):
        k = str(c)
        v = pool.get(k) or _pool_n.get(k.replace(".", ""))
        if v:
            return v
        # 同花顺代码形如 600410.SH / 000001.SZ / 830799.BJ
        if "." in k:
            num, mkt = k.rsplit(".", 1)
            v = _pool_n.get(mkt.lower() + num)
            if v:
                return v
        return {}

    chg, lu, ld, zha, streak = {}, [], [], [], {}
    _seen = set()                     # load_snapshots 会给每只票同时挂 "sz.000530" 与 "sz000530" 两个键，
    for code, rows in series.items():  # 这里按去点后的代码去重，避免宽度/中位被重复计数
        _k = code.replace(".", "")
        if _k in _seen:
            continue
        _seen.add(_k)
        today = rows[-1] if rows and rows[-1][0] == date else None
        if not today or today[4] <= 0 or today[5] <= 0:
            continue
        name = _pinfo(code).get("name") or snap.get(code, {}).get("name", "")
        chg[code] = today[4] / today[5] - 1.0
        # 连板（逐日 classify，含当日）
        n = 0
        for r in reversed(rows):
            ok, _, _ = exact.classify(code, name, r[4], r[2], r[5], snaps.get(r[0], {}).get(code))
            if ok:
                n += 1
            else:
                break
        b = snap.get(code)
        ok_up, ok_dn, ok_br = exact.classify(code, name, today[4], today[2], today[5], b)
        if ok_up:
            lu.append(code)
            streak[code] = n
        elif ok_dn:
            ld.append(code)
        elif ok_br:
            zha.append(code)

    vals = list(chg.values())
    up = sum(1 for v in vals if v > 0.0001)
    down = sum(1 for v in vals if v < -0.0001)
    amount = {c: (snap.get(c, {}).get("amount_wan") or 0) for c in lu}
    sector = Counter((_pinfo(c).get("industry") or "?").strip() or "?" for c in lu)

    all_days = sorted({r[0] for rows in series.values() for r in rows if r[0] < date})
    prev_day = all_days[-1] if all_days else None
    promote = None
    premium = None
    if prev_day:
        prev_lu = []
        for code, rows in series.items():
            r = next((x for x in rows if x[0] == prev_day), None)
            if not r or r[4] <= 0 or r[5] <= 0:
                continue
            ok, _, _ = exact.classify(code, pool.get(code, {}).get("name", ""),
                                      r[4], r[2], r[5], snaps.get(prev_day, {}).get(code))
            if ok:
                prev_lu.append(code)
        if prev_lu:
            promote = sum(1 for c in prev_lu if c in set(lu)) / len(prev_lu)
        # 昨日涨停今日溢价率：昨日封板股今天的平均涨幅（%）。回测见 tools/emotion_factor_test2.py
        _pv = [chg[c] for c in prev_lu if c in chg]
        if _pv:
            premium = statistics.mean(_pv) * 100

    fry = len(zha) / (len(zha) + len(lu)) if (zha or lu) else 0.0
    ladder = {}
    for c, n in streak.items():
        ladder.setdefault(n, []).append(
            dict(code=c, name=pool.get(c, {}).get("name", "") or (snap.get(c, {}) or {}).get("name", ""),
                 industry=_pinfo(c).get("industry", "") or (snap.get(c, {}) or {}).get("industry", ""),
                 amount_wan=round(amount.get(c, 0), 0)))
    for v in ladder.values():
        v.sort(key=lambda x: -x["amount_wan"])

    # ---- 同花顺口径覆盖（涨停池 / 跌停池 / 炸板池）----
    ths_override = None   # 修复：ths 有值但缺 total 时会走不到赋值分支，后面引用即 UnboundLocal
    if ths:
        try:
            lu_t = ths.get("limit_up") or {}
            ld_t = ths.get("limit_down") or {}
            bk_t = ths.get("broken") or {}
            if lu_t.get("total") is not None and ld_t.get("total") is not None:
                res0 = dict(limit_up=len(lu), limit_down=len(ld), broken=len(zha),
                            fry_rate=round(fry, 3), max_board=max(streak.values()) if streak else 0,
                            lu_codes=lu, ld_codes=ld, zha_codes=zha,
                            ladder={str(k): ladder[k] for k in sorted(ladder, reverse=True)})
                lu = [i["code"] for i in lu_t.get("items", []) if i.get("code")]
                ld = [i["code"] for i in ld_t.get("items", []) if i.get("code")]
                zha = [i["code"] for i in bk_t.get("items", []) if i.get("code")]
                lad_th = {}
                # 涨停池 items 最多 200 条（按封板时间/封单额排序），连板梯队必须读独立的 ladder 接口，
                # 否则 6 板这种会被截断掉，最高板直接错。
                keymap = {"two_board": 2, "three_board": 3, "four_board": 4,
                          "five_board": 5, "six_board": 6, "seven_over": 7}
                try:
                    _lad = ((ths.get("ladder") or {}).get("item") or [{}])[0].get("boards") or {}
                except Exception:
                    _lad = {}
                for _k, _lst in _lad.items():
                    _b = keymap.get(_k)
                    if not _b:
                        continue
                    for _i in _lst or []:
                        _c = _i.get("thscode") or _i.get("code")
                        if not _c:
                            continue
                        lad_th.setdefault(_b, []).append(dict(
                            code=_c, name=_i.get("name") or pool.get(_c, {}).get("name", ""),
                            industry=pool.get(_c, {}).get("industry", ""),
                            amount_wan=None, chg=None, reason=None))
                if not lad_th:  # 没有 ladder 才退回涨停池
                    for i in lu_t.get("items", []):
                        b = i.get("board") or 1
                        lad_th.setdefault(b, []).append(dict(
                            code=i.get("code"), name=i.get("name") or pool.get(i.get("code"), {}).get("name", ""),
                            industry=pool.get(i.get("code"), {}).get("industry", ""),
                            amount_wan=None, chg=i.get("chg"), reason=i.get("reason")))
                try:
                    fry_t = round(len(zha) / (len(zha) + len(lu)), 3) if (zha or lu) else 0.0
                except Exception:
                    fry_t = fry
                ths_override = dict(
                    limit_up=lu_t.get("total"), limit_down=ld_t.get("total"), broken=bk_t.get("total"),
                    fry_rate=fry_t, max_board=max(lad_th) if lad_th else res0["max_board"],
                    lu_codes=lu, ld_codes=ld, zha_codes=zha,
                    ladder={str(k): lad_th[k] for k in sorted(lad_th, reverse=True)},
                    local_counts=dict(limit_up=res0["limit_up"], limit_down=res0["limit_down"],
                                      broken=res0["broken"], fry_rate=res0["fry_rate"],
                                      max_board=res0["max_board"]),
                    src="ths")
        except Exception:
            ths_override = None
    else:
        ths_override = None

    res = dict(
        date=date, stocks=len(vals), up=up, down=down, flat=len(vals) - up - down,
        median=round(statistics.median(vals) * 100, 2), mean=round(statistics.mean(vals) * 100, 2),
        up5=sum(1 for v in vals if v >= 0.05), down5=sum(1 for v in vals if v <= -0.05),
        up10=sum(1 for v in vals if v >= 0.10), down10=sum(1 for v in vals if v <= -0.10),
        limit_up=len(lu), limit_down=len(ld), broken=len(zha),
        fry_rate=round(fry, 3), promote_rate=None if promote is None else round(promote, 3),
        premium_rate=None if premium is None else round(premium, 2),
        max_board=max(streak.values()) if streak else 0,
        ladder={str(k): ladder[k] for k in sorted(ladder, reverse=True)},
        sectors=[[s, n] for s, n in sector.most_common(8)],
        lu_codes=lu, ld_codes=ld, zha_codes=zha, prev_day=prev_day,
    )
    if ths_override:
        # 只覆盖计数与列表，个股宽度/中位数等仍用本地全市场快照
        res["local_counts"] = ths_override.pop("local_counts")
        res.update(ths_override)
        # 板块统计跟着同花顺涨停池重算
        cnt = Counter((_pinfo(c).get("industry") or "?").strip() or "?" for c in res["lu_codes"])
        res["sectors"] = [[s0, n] for s0, n in cnt.most_common(8)]
    res["structure"] = structure(res)
    return res



def structure(res):
    """结构共振读数：高度 / 梯队层数 / 断档 / 晋级·炸板 / 行业扩散 → 共振 半共振 断层。"""
    lad = res.get("ladder") or {}
    levels = sorted((int(k) for k in lad), reverse=True)
    hi = max(levels) if levels else 0
    layers = sum(1 for b in levels if b >= 2)
    _miss = [b for b in range(2, hi) if b not in levels]
    gap = _miss[0] if _miss else None
    gap_n = len(_miss)
    promo = res.get("promote_rate")
    fry = res.get("fry_rate") or 0.0
    secs = [(s0, n) for s0, n in (res.get("sectors") or []) if s0 and str(s0).strip() not in ("", "?", "None")]
    n_diff = sum(1 for _, n in secs if n >= 3)
    main, main_n = (secs[0] if secs else ("", 0))
    score = (1 if hi >= 4 else 0) + (1 if layers >= 3 else 0)
    score += (1 if promo is not None and promo >= 0.30 else 0)
    score += (1 if fry <= 0.25 else 0)
    score += (1 if n_diff >= 3 else 0)
    if promo is not None and promo < 0.15:
        verdict = "断层"
    elif score <= 1:
        verdict = "断层"
    elif gap_n >= 2:
        verdict = "半共振"      # 高度与承接之间缺两层以上，结构不完整
    elif score >= 4:
        verdict = "共振"
    else:
        verdict = "半共振"
    return dict(max_board=hi, layers=layers, gap=gap, gap_n=gap_n, n_diff=n_diff,
                main=main, main_n=int(main_n), score=score, verdict=verdict)


def main():
    args = sys.argv[1:]
    files = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(SNAPDIR, "*.json")))
    date = args[args.index("--date") + 1] if "--date" in args else (files[-1] if files else None)
    if not date:
        raise SystemExit("no snapshot files")
    res = compute(date)
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"metrics_{date}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(f'{date}  股票 {res["stocks"]}  涨 {res["up"]} 跌 {res["down"]} 平 {res["flat"]}  '
          f'中位 {res["median"]}%  均值 {res["mean"]}%')
    print(f'封板涨停 {res["limit_up"]}  跌停 {res["limit_down"]}  炸板 {res["broken"]}  '
          f'炸板率 {res["fry_rate"]}  晋级率 {res["promote_rate"]}  最高 {res["max_board"]}板')
    print(f'±5%: +{res["up5"]}/-{res["down5"]}   ±10%: +{res["up10"]}/-{res["down10"]}')
    print("板块:", "  ".join(f"{s[:10]}{n}" for s, n in res["sectors"][:5]))
    for k in sorted(res["ladder"], key=lambda x: -int(x))[:4]:
        print(f'  {k}板: ' + "、".join(f'{x["name"]}({x["amount_wan"]/1e4:.0f}亿)' for x in res["ladder"][k][:8]))
    print(f"saved {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
