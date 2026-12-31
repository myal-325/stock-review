# -*- coding: utf-8 -*-
"""改规则后的重测：不设板块硬过滤 + 次日尾盘站上 5 日线按收盘买 + 持 3 日 + -7% 止损"""
import math
import statistics as st
from collections import Counter, defaultdict

import backtest as bt

pool, bars = bt.load()
limit, lu, ld = bt.build_flags(pool, bars)
dates = sorted(lu)
idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}
FEE = bt.FEE
START = bt.START


def picks_of(d):
    out = []
    for code in lu.get(d, []):
        b = limit.get((code, d), 0)
        if b < 2:
            continue
        rows, i = bars.get(code), idx.get((code, d))
        if not rows or i is None:
            continue
        close, m5 = rows[i][4], bt.ma(rows, i, 5)
        if not m5 or m5 > close * 1.08:      # 结构已坏：价在 5 日线下方 7%+ 不碰
            continue
        out.append((code, close, b, rows[i][6]))
    out.sort(key=lambda x: (-x[2], -x[3]))
    return out[:2]


def sim(hold=3, gate=True):
    trades, skipped = [], 0
    for di, d in enumerate(dates):
        if d < START or di + hold >= len(dates):
            continue
        if gate and (ld.get(d, 0) >= 40 or len(lu[d]) <= 20):
            continue
        j = di + 1
        nxt = dates[j]
        for code, close, b, amt in picks_of(d):
            k = idx.get((code, nxt))
            if k is None:
                continue
            rows = bars[code]
            c1 = rows[k][4]
            m5n = bt.ma(rows, k, 5)
            if not m5n or c1 < m5n:          # 尾盘没站上 5 日线 → 不买
                skipped += 1
                continue
            entry = c1
            stop = round(entry * 0.93, 2)
            px, why = None, ""
            for kk in range(k + 1, min(k + hold, len(rows) - 1) + 1):
                r = rows[kk]
                if r[1] and r[1] <= stop:
                    px, why = r[1], "gap"
                    break
                if r[3] <= stop:
                    px, why = stop, "stop"
                    break
                if kk == min(k + hold, len(rows) - 1):
                    px, why = r[4], "time"
            if px is None:
                continue
            trades.append(dict(d=d, code=code, b=b, entry=entry, exit=px, why=why,
                               ret=(px / entry - 1) - FEE))
    return trades, skipped


def rep(tag, tr):
    if not tr:
        print(f"{tag:22s} 无成交"); return None
    r = [t["ret"] for t in tr]
    win = [x for x in r if x > 0]
    loss = [x for x in r if x <= 0]
    pf = sum(win) / abs(sum(loss)) if loss else 9.99
    m, sd = st.mean(r), st.stdev(r)
    tstat = m / (sd / math.sqrt(len(r)))
    eq, peak, mdd, curve = 1.0, 1.0, 0.0, []
    for x in sorted(tr, key=lambda t: t["d"]):
        eq *= (1 + 0.08 * x["ret"])
        curve.append(eq)
    for v in curve:
        peak = max(peak, v); mdd = min(mdd, v / peak - 1)
    print(f"{tag:22s} n={len(r):3d} 胜率{len(win)/len(r)*100:5.1f}% 期望{m*100:+5.2f}% 中位{st.median(r)*100:+5.2f}% "
          f"PF{pf:4.2f} t={tstat:5.2f} 净值{eq:5.3f} 回撤{mdd*100:5.1f}% 最差{min(r)*100:+5.1f}%")
    return dict(n=len(r), win=len(win) / len(r), mean=m, median=st.median(r), pf=pf,
                t=tstat, eq=eq, mdd=mdd, worst=min(r), best=max(r))


print("=== 新规则（无板块硬过滤 / 尾盘站上5日线买入 / 持3日 / -7%止损）===")
tr, sk = sim()
full = rep("全样本", tr)
print(f"  被 5 日线条件挡掉的候选：{sk} 个")

print("\n=== 分月 ===")
mm = defaultdict(list)
for t in tr:
    mm[t["d"][:7]].append(t["ret"])
for k in sorted(mm):
    v = mm[k]
    print(f"  {k}: n={len(v):2d} 胜率{sum(1 for x in v if x>0)/len(v)*100:5.1f}% 期望{st.mean(v)*100:+5.2f}%")

print("\n=== 前后半段（时间切分，近似样本外）===")
rep("8-03 ~ 9-30", [t for t in tr if t["d"] <= "2026-09-30"])
rep("10-01 ~ 11-13", [t for t in tr if t["d"] > "2026-09-30"])

print("\n=== 对照：旧规则（前三板块 + 回踩限价，同区间）===")
import focus as F
old = F.sim("pullback", sf=3, hold=3)
rep("旧规则", [dict(d=a, ret=r) for a, b, r, _ in old])

print("\n=== 敏感性（持 2/3/5 日）===")
for h in (2, 3, 5):
    t2, _ = sim(hold=h)
    rep(f"持{h}日", t2)
