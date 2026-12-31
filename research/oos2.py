# -*- coding: utf-8 -*-
"""样本外验证第二刀：分年稳定性 + 关键参数是否真有作用（不求最优，只求"是否稳定为正"）"""
import math
import statistics as st
from collections import Counter

from oos import load, build, ma, board_pct, FEE


def run(pool, bars, limit, lu, ld, idx, dates, lo, hi,
        board_min=2, use_sector=False, entry="close", stop=0.87, hold=3, gate=True, pick=2):
    top = {}
    for d in dates:
        if lo <= d <= hi:
            sec = Counter(pool.get(c, {}).get("industry", "") for c in lu.get(d, []))
            top[d] = {s for s, _ in sec.most_common(3)}
    trades = []
    for di, d in enumerate(dates):
        if d < lo or d > hi or di + 1 + hold >= len(dates):
            continue
        if gate and (ld.get(d, 0) >= 40 or len(lu.get(d, [])) <= 20):
            continue
        cand = []
        for code in lu.get(d, []):
            b = limit.get((code, d), 0)
            if b < board_min:
                continue
            if use_sector and pool.get(code, {}).get("industry") not in top.get(d, set()):
                continue
            rows, i = bars.get(code), idx.get((code, d))
            if not rows or i is None:
                continue
            cand.append((code, b, rows[i][6]))
        cand.sort(key=lambda x: (-x[1], -x[2]))
        nxt = dates[di + 1]
        for code, b, _ in cand[:pick]:
            rows = bars[code]
            k = idx.get((code, nxt))
            if k is None:
                continue
            o1, h1, l1, c1 = rows[k][1], rows[k][2], rows[k][3], rows[k][4]
            if entry == "close":
                e = c1
            else:
                hi_px = rows[idx[(code, d)]][4] * 0.97
                if l1 > hi_px:
                    continue
                e = min(o1, hi_px)
            if e <= 0:
                continue
            sp = round(e * stop, 2)
            px = None
            end = min(k + hold, len(rows) - 1)
            for kk in range(k + 1, end + 1):
                r = rows[kk]
                if r[1] and r[1] <= sp:
                    px = r[1]; break
                if r[3] <= sp:
                    px = sp; break
                if kk == end:
                    px = r[4]
            if px is None:
                continue
            trades.append((d, px / e - 1 - FEE))
    return trades


def rep(tag, tr, ind=""):
    if not tr:
        print(f"  {tag:26s} 无成交"); return
    r = [x for _, x in tr]
    win = [x for x in r if x > 0]
    loss = [x for x in r if x <= 0]
    pf = sum(win) / abs(sum(loss)) if loss else 9.99
    t = st.mean(r) / (st.stdev(r) / math.sqrt(len(r))) if len(r) > 2 and st.stdev(r) else 0
    print(f"  {tag:26s} n={len(r):4d} 胜率{len(win)/len(r)*100:5.1f}% 期望{st.mean(r)*100:+5.2f}% "
          f"中位{st.median(r)*100:+5.2f}% PF{pf:4.2f} t={t:5.2f} {ind}")


def main():
    print("加载 ...", flush=True)
    pool, bars = load()
    limit, lu, ld = build(pool, bars)
    dates = sorted(lu)
    idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}
    print(f"{len(bars)} 只 / {len(dates)} 天 {dates[0]}~{dates[-1]}", flush=True)

    print("\n【按年拆分：新规则 B（连板>=2 收盘买 -13% 持3 杀跌闸门）】")
    for y in ("2024", "2025", "2026"):
        rep(f"{y} 年", run(pool, bars, limit, lu, ld, idx, dates, y + "-01-01", y + "-12-31"))
    for h1, h2, nm in (("2024-01-01", "2024-12-31", "样本内 24"), ("2025-01-01", "2025-12-31", "样本内 25")):
        rep(nm, run(pool, bars, limit, lu, ld, idx, dates, h1, h2))

    print("\n【连板门槛：是真的有信息，还是随便买涨停都一样】（同出场规则，2024-2026 全期）")
    for bm in (1, 2, 3):
        rep(f"连板>={bm}", run(pool, bars, limit, lu, ld, idx, dates, "2024-01-01", "2026-11-13", board_min=bm))

    print("\n【杀跌档闸门是否必要】连板>=2")
    rep("开闸门", run(pool, bars, limit, lu, ld, idx, dates, "2024-01-01", "2026-11-13"))
    rep("关闸门", run(pool, bars, limit, lu, ld, idx, dates, "2024-01-01", "2026-11-13", gate=False))

    print("\n【持有期】连板>=2 收盘买 -13%")
    for hd in (1, 2, 3, 5, 10):
        rep(f"持{hd}日", run(pool, bars, limit, lu, ld, idx, dates, "2024-01-01", "2026-11-13", hold=hd))

    print("\n【止损宽度】连板>=2 持3")
    for sp in (0.95, 0.93, 0.90, 0.87, 0.85):
        rep(f"止损 -{(1-sp)*100:.0f}%", run(pool, bars, limit, lu, ld, idx, dates, "2024-01-01", "2026-11-13", stop=sp))

    print("\n【同期对照：沪深300 与等权全市场】")
    for lo, hi in (("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-12-31"), ("2026-01-01", "2026-11-13")):
        dr, n = [], 0
        for di, d in enumerate(dates):
            if d < lo or d > hi or di + 3 >= len(dates):
                continue
            d3 = dates[di + 3]
            rs = []
            for code, rows in bars.items():
                i, k = idx.get((code, d)), idx.get((code, d3))
                if i is None or k is None:
                    continue
                c0, c3 = rows[i][4], rows[k][4]
                if c0 > 0 and c3 > 0:
                    rs.append(c3 / c0 - 1)
            if rs:
                dr.append(st.mean(rs)); n += 1
        if dr:
            print(f"  {lo[:4]} 年 等权3日漂移 均值{st.mean(dr)*100:+.2f}% 中位{st.median(dr)*100:+.2f}%（{n}天）")


if __name__ == "__main__":
    main()
