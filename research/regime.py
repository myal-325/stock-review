# -*- coding: utf-8 -*-
"""「适合现在市场」的策略候选：流动性(≈大盘)池 + 趋势回踩 / 超跌反弹 / S04加流动性闸门

背景：中信观点——机构大票先出清、小微盘持续失血、成交中枢下移。
所以测三类「只在成交额靠前的票里做」的规则，用 2024-01~2025-12 定、2026 验。

口径与 sweep.py 完全一致：主板、剔 ST/退、价≥2、20 日均额门槛、次日开盘买、
一字板/开盘>9.5% 跳过、topk=3、成本 买 0.125% / 卖 0.175%。
输出 out/regime.json
"""
import os, sys, json, math
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import sweep as SW                      # noqa: E402
from oos import load, build, board_pct, ma, f   # noqa: E402

MIN_PX = 2.0
MIN_AMT = 2e8


def cols(bars, pool):
    """code -> dict(d, o,h,l,c,pc,amt, pos) 前复权 + 均线 + 20日均额"""
    D = {}
    for code, rows in bars.items():
        if code not in pool or not rows:
            continue
        d = [r[0] for r in rows]
        o = [r[1] for r in rows]; h = [r[2] for r in rows]; l = [r[3] for r in rows]
        c = [r[4] for r in rows]; pc = [r[5] for r in rows]; amt = [r[6] for r in rows]
        F = [1.0] * len(d)
        for i in range(1, len(d)):
            r = 1.0
            if pc[i] > 0 and c[i - 1] > 0:
                q = pc[i] / c[i - 1]
                if abs(q - 1.0) > 0.005:
                    r = q
            F[i] = F[i - 1] * r
        ac = [c[i] / F[i] for i in range(len(d))]
        ao = [o[i] / F[i] for i in range(len(d))]
        ah = [h[i] / F[i] for i in range(len(d))]
        al = [l[i] / F[i] for i in range(len(d))]
        apc = [pc[i] / F[i] for i in range(len(d))]
        D[code] = dict(d=d, o=ao, h=ah, l=al, c=ac, pc=apc, amt=amt,
                       pos={x: i for i, x in enumerate(d)})
    return D


def rolling(vals, n, fn=sum):
    out = [None] * len(vals)
    run = 0.0
    for i, v in enumerate(vals):
        run += v
        if i >= n:
            run -= vals[i - n]
        if i >= n - 1:
            out[i] = run / n
    return out


def prep(D):
    """给每只票算 ma5/10/20/60、amt20、ret5"""
    for code, x in D.items():
        c, amt = x["c"], x["amt"]
        x["ma5"] = rolling(c, 5); x["ma10"] = rolling(c, 10)
        x["ma20"] = rolling(c, 20); x["ma60"] = rolling(c, 60)
        x["amt20"] = rolling(amt, 20)
        r5 = [None] * len(c)
        for i in range(5, len(c)):
            if c[i - 5] > 0:
                r5[i] = c[i] / c[i - 5] - 1
        x["ret5"] = r5
    return D


def liq_rank(D):
    """date -> {code: rank}，按当日 amt20 从大到小"""
    by = defaultdict(list)
    for code, x in D.items():
        for i, v in enumerate(x["amt20"]):
            if v:
                by[x["d"][i]].append((v, code))
    out = {}
    for d, lst in by.items():
        lst.sort(reverse=True)
        out[d] = {code: k + 1 for k, (v, code) in enumerate(lst)}
    return out


def signals_trend(D, rank, topn=300):
    sig = []
    for code, x in D.items():
        d, c, l, ma10, ma20, ma60 = x["d"], x["c"], x["l"], x["ma10"], x["ma20"], x["ma60"]
        for i in range(60, len(d) - 1):
            m10, m20, m60 = ma10[i], ma20[i], ma60[i]
            if not (m10 and m20 and m60) or c[i] < MIN_PX:
                continue
            if rank.get(d[i], {}).get(code, 99999) > topn:
                continue
            if not (c[i] > m20 > m60):
                continue
            if not (l[i] <= m10 * 1.02 and c[i] >= m10 * 0.98):
                continue
            sig.append((d[i], code, x["amt20"][i] or 0))
    return sig


def signals_reversal(D, rank, topn=300, drop=-0.08):
    sig = []
    for code, x in D.items():
        d, c, o, ma5, r5 = x["d"], x["c"], x["o"], x["ma5"], x["ret5"]
        for i in range(60, len(d) - 1):
            if c[i] < MIN_PX or not ma5[i] or r5[i] is None:
                continue
            if rank.get(d[i], {}).get(code, 99999) > topn:
                continue
            if r5[i] > drop or c[i] <= o[i] or c[i] <= ma5[i]:
                continue
            sig.append((d[i], code, -x["ret5"][i]))
    return sig


def signals_ice_liq(D, rank, topn=300, min_amt20=None):
    """s_ice 原条件 + 流动性闸门（20日均额下限 或 排名门槛）"""
    sig = []
    for code, x in D.items():
        d, c, ma20, amt20 = x["d"], x["c"], x["ma20"], x["amt20"]
        for i in range(30, len(d) - 1):
            if c[i] < MIN_PX or not ma20[i]:
                continue
            if min_amt20 and (not amt20[i] or amt20[i] < min_amt20):
                continue
            if topn and rank.get(d[i], {}).get(code, 99999) > topn:
                continue
            if not (c[i - 2] < x["c"][i - 3] and c[i - 1] < c[i - 2]):
                continue
            if x["ret5"][i] is None or x["ret5"][i] > -0.06:
                continue
            if c[i] <= ma20[i]:
                continue
            sig.append((d[i], code, -x["ret5"][i]))
    return sig


def split_rep(tr, dates, cut="2026-01-01"):
    ins = [t for t in tr if t["date"] < cut]
    oos = [t for t in tr if t["date"] >= cut]
    return SW.rep(ins), SW.rep(oos), SW.rep(tr)


def main():
    print("[load] …", flush=True)
    pool, bars = load()
    pool = SW.main_pool(pool)
    print(f"[load] 主板 {len(pool)} 只", flush=True)
    limit, lu, ld = build(pool, bars)
    dates = sorted({d for c in bars for d in [r[0] for r in bars[c]]})
    cap = {dates[i]: dates[i + 1] for i in range(len(dates) - 1)}
    print("[prep] 复权/均线 …", flush=True)
    D = prep(cols(bars, pool))
    rank = liq_rank(D)
    print(f"[prep] {len(dates)} 交易日 {dates[0]} ~ {dates[-1]}", flush=True)

    cfg = []
    # A 流动性池 + 趋势回踩（量能池 = 大盘/机构票代理）
    for topn in (100, 300, 800):
        for hold in (5, 10):
            cfg.append((f"趋势回踩·额前{topn}·持{hold}日",
                        signals_trend(D, rank, topn), hold, 0.0))
    # B 流动性池 + 超跌反弹
    for topn in (100, 300, 800):
        cfg.append((f"超跌反弹·额前{topn}·持3日",
                    signals_reversal(D, rank, topn), 3, 0.0))
    # C 现有 S04 加流动性闸门
    cfg.append(("冰点S04·额前300", signals_ice_liq(D, rank, 300), 3, 0.0))
    cfg.append(("冰点S04·20日均额≥5亿", signals_ice_liq(D, rank, None, 5e8), 3, 0.0))
    cfg.append(("冰点S04·20日均额≥10亿", signals_ice_liq(D, rank, None, 1e9), 3, 0.0))
    cfg.append(("冰点S04·全市场(对照)", signals_ice_liq(D, rank, None, None), 3, 0.0))

    out = {"meta": {"stocks": len(pool), "days": len(dates),
                    "start": dates[0], "end": dates[-1]}, "rows": []}
    for name, sig, hold, stop in cfg:
        print(f"[run] {name} 信号 {len(sig)} 条", flush=True)
        tr = SW.run(sig, SW.arrs(bars) if False else
                    {c: (x["d"], x["o"], x["h"], x["l"], x["c"], x["pc"], x["amt"], x["pos"])
                     for c, x in D.items() if c in pool},
                    limit, dates, hold, stop, None, lu, ld, cap=cap)
        a, b, allr = split_rep(tr, dates)
        out["rows"].append(dict(name=name, hold=hold, ins=a, oos=b, all=allr))
        print(f"    {name}: 全期 n={allr.get('n',0)} 均={allr.get('avg',0)*100:.2f}% "
              f"t={allr.get('t',0):.2f} | 2024-25 n={a.get('n',0)} 均={a.get('avg',0)*100:.2f}% "
              f"t={a.get('t',0):.2f} | 2026 n={b.get('n',0)} 均={b.get('avg',0)*100:.2f}% "
              f"t={b.get('t',0):.2f}", flush=True)

    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    with open(os.path.join(HERE, "out", "regime.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print("[done] out/regime.json", flush=True)


if __name__ == "__main__":
    main()
