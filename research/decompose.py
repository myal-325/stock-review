# -*- coding: utf-8 -*-
"""拆解：新规则里哪一条在拖后腿；止损宽度敏感性"""
import math
import statistics as st

import backtest as bt

pool, bars = bt.load()
limit, lu, ld = bt.build_flags(pool, bars)
dates = sorted(lu)
idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}
FEE, START = bt.FEE, bt.START


def run(use_ma5=True, struct=True, stop_pct=0.07, hold=3, gate=True):
    trades = []
    for di, d in enumerate(dates):
        if d < START or di + hold >= len(dates):
            continue
        if gate and (ld.get(d, 0) >= 40 or len(lu[d]) <= 20):
            continue
        cand = []
        for code in lu.get(d, []):
            b = limit.get((code, d), 0)
            if b < 2:
                continue
            rows, i = bars.get(code), idx.get((code, d))
            if not rows or i is None:
                continue
            close, m5 = rows[i][4], bt.ma(rows, i, 5)
            if not m5:
                continue
            if struct and m5 > close * 1.08:
                continue
            cand.append((code, b, rows[i][6]))
        cand.sort(key=lambda x: (-x[1], -x[2]))
        k = di + 1
        for code, b, _ in cand[:2]:
            kk0 = idx.get((code, dates[k]))
            if kk0 is None:
                continue
            rows = bars[code]
            c1 = rows[kk0][4]
            if use_ma5:
                m5n = bt.ma(rows, kk0, 5)
                if not m5n or c1 < m5n:
                    continue
            entry = c1
            stop = round(entry * (1 - stop_pct), 2)
            px = None
            for kk in range(kk0 + 1, min(kk0 + hold, len(rows) - 1) + 1):
                r = rows[kk]
                if r[1] and r[1] <= stop:
                    px = r[1]; break
                if r[3] <= stop:
                    px = stop; break
                if kk == min(kk0 + hold, len(rows) - 1):
                    px = r[4]
            if px is None:
                continue
            trades.append(dict(d=d, ret=(px / entry - 1) - FEE))
    return trades


def rep(tag, tr):
    if not tr:
        print(f"{tag:34s} 无成交"); return
    r = [t["ret"] for t in tr]
    win = [x for x in r if x > 0]
    loss = [x for x in r if x <= 0]
    pf = sum(win) / abs(sum(loss)) if loss else 9.99
    m, sd = st.mean(r), st.stdev(r)
    t = m / (sd / math.sqrt(len(r)))
    print(f"{tag:34s} n={len(r):3d} 胜率{len(win)/len(r)*100:5.1f}% 期望{m*100:+5.2f}% "
          f"中位{st.median(r)*100:+5.2f}% PF{pf:4.2f} t={t:5.2f}")


print("=== 逐条拆解（持3日，止损-7%，无板块过滤，含杀跌档闸门）===")
rep("① 收盘直接买（无任何附加条件）", run(use_ma5=False, struct=False))
rep("② ①+站上5日线", run(use_ma5=True, struct=False))
rep("③ ①+结构过滤(价在MA5上方8%内)", run(use_ma5=False, struct=True))
rep("④ 新规则=②+③", run(use_ma5=True, struct=True))

print("\n=== 止损宽度（新规则配置 ④）===")
for sp in (0.05, 0.07, 0.10, 0.12, 0.15):
    rep(f"止损 -{int(sp*100)}%", run(stop_pct=sp))

print("\n=== 持有期（止损-10%）===")
for h in (2, 3, 5):
    rep(f"持{h}日 止损-10%", run(stop_pct=0.10, hold=h))

print("\n=== 前后半段（新规则 ④）===")
tr = run()
rep("8-03~9-30", [t for t in tr if t["d"] <= "2026-09-30"])
rep("10-01~11-13", [t for t in tr if t["d"] > "2026-09-30"])
