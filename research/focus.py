# -*- coding: utf-8 -*-
"""回测焦点分析：分月稳定性 / 只做2板 / 换成收盘直接买 / 市场同期漂移"""
import statistics as st
from collections import defaultdict
import backtest as bt

pool, bars = bt.load()
limit, lu, ld = bt.build_flags(pool, bars)
dates = sorted(lu)
idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}
FEE = bt.FEE

def picks_of(date, sf=0, only_board=None):
    out = []
    for code in lu.get(date, []):
        b = limit.get((code, date), 0)
        if b < 2 or (only_board and b != only_board):
            continue
        info = pool.get(code, {})
        if sf and info.get("industry") not in TOP.get(date, []):
            continue
        rows, i = bars.get(code), idx.get((code, date))
        if not rows or i is None:
            continue
        close = rows[i][4]; m5 = bt.ma(rows, i, 5)
        if not m5:
            continue
        lo = max(m5, close * 0.93); hi = close * 0.97
        if lo >= hi:
            continue
        out.append((code, lo, hi, b, rows[i][6]))
    out.sort(key=lambda x: (-x[3], -x[4]))
    return out[:2]

TOP = {}
for d in dates:
    from collections import Counter
    sec = Counter(pool.get(c, {}).get("industry", "") for c in lu[d])
    TOP[d] = [s for s, _ in sec.most_common(3)]

def sim(mode="pullback", sf=0, only_board=None, hold=3, gate=True):
    """mode: pullback=次日限价回踩; close=次日收盘直接买"""
    trades = []
    for di, d in enumerate(dates):
        if d < bt.START or di + 1 >= len(dates):
            continue
        if gate and (ld.get(d, 0) >= 40 or len(lu[d]) <= 20):
            continue
        nxt = dates[di + 1]
        for code, lo, hi, b, amt in picks_of(d, sf, only_board):
            j = idx.get((code, nxt))
            if j is None:
                continue
            rows = bars[code]
            o, h, l, c = rows[j][1], rows[j][2], rows[j][3], rows[j][4]
            if mode == "pullback":
                if l > hi:
                    continue
                entry = min(o, hi) if o > 0 else hi
            else:
                entry = c
            if entry <= 0:
                continue
            stop = round(lo * 0.93, 2)
            k_end = min(j + hold, len(rows) - 1)
            px = None
            for k in range(j, k_end + 1):
                r = rows[k]
                if k > j:
                    if r[1] and r[1] <= stop:
                        px = r[1]; break
                    if r[3] <= stop:
                        px = stop; break
                if k == k_end:
                    px = r[4]
            if px is None:
                continue
            trades.append((d, b, (px / entry - 1) - FEE, mode))
    return trades

def show(tag, trades):
    if not trades:
        print(f"{tag}: 无成交"); return
    rets = [t[2] for t in trades]
    win = [r for r in rets if r > 0]
    print(f"{tag:26s} n={len(rets):3d} 胜率{len(win)/len(rets)*100:5.1f}% 期望{st.mean(rets)*100:+5.2f}% 中位{st.median(rets)*100:+5.2f}%")

print("=== 主线变体（杀跌档已过滤）===")
A = sim("pullback", sf=0, hold=3); show("不限板块/2板+/持3/回踩", A)
B = sim("pullback", sf=3, hold=3); show("前三板块/2板+/持3/回踩", B)
C = sim("pullback", sf=0, only_board=2, hold=3); show("不限板块/只2板/持3", C)
D = sim("close", sf=0, hold=3); show("不限板块/次日收盘直接买/持3", D)
E = sim("close", sf=3, hold=3); show("前三板块/次日收盘买/持3", E)

print("\n=== 分月（不限板块/2板+/持3/回踩）===")
mm = defaultdict(list)
for d, b, r, _ in A:
    mm[d[:7]].append(r)
for k in sorted(mm):
    v = mm[k]
    print(f"  {k}: n={len(v):2d} 胜率{sum(1 for x in v if x>0)/len(v)*100:5.1f}% 期望{st.mean(v)*100:+5.2f}%")

print("\n=== 市场同期 3 日漂移（全市场等权，随机日抽样）===")
drifts = []
for di, d in enumerate(dates):
    if d < bt.START or di + 3 >= len(dates):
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
        drifts.append(st.mean(rs))
print(f"  均值 {st.mean(drifts)*100:+.2f}% / 中位 {st.median(drifts)*100:+.2f}%（n={len(drifts)} 天）")
