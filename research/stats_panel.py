# -*- coding: utf-8 -*-
"""统计检验：宽度指标到底有没有预测力（非重叠采样，避免重叠窗口把 t 值放大 3 倍）"""
import json
import math
import os
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
P = json.load(open(os.path.join(HERE, "data", "market_panel.json"), encoding="utf-8"))


def fwd3(i):
    if i + 3 >= len(P):
        return None
    f = 1.0
    for j in range(i + 1, i + 4):
        if P[j]["ew"] is None:
            return None
        f *= 1 + P[j]["ew"]
    return f - 1


def corr(xs, ys):
    n = len(xs)
    mx, my = st.mean(xs), st.mean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if not sx or not sy:
        return 0, 0
    r = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / (sx * sy)
    t = r * math.sqrt(n - 2) / math.sqrt(max(1e-12, 1 - r * r))
    return r, t


def main():
    rows = []
    for i, d in enumerate(P):
        f = fwd3(i)
        if f is not None:
            rows.append((d["date"], d["lu"], d["ld"], d["mb"], f))
    print(f"可用 {len(rows)} 天（{rows[0][0]} ~ {rows[-1][0]}）\n")

    print("【重叠 vs 非重叠 相关性：当日涨停数 → 未来3日等权收益】")
    for step, tag in ((1, "全部（重叠）"), (3, "每3天取1个（非重叠）")):
        s = rows[::step]
        r, t = corr([x[1] for x in s], [x[4] for x in s])
        print(f"  {tag:22s} n={len(s):4d} r={r:+.3f} t={t:+.2f}")
    print()
    for k, nm in ((1, "涨停家数"), (2, "跌停家数"), (3, "最高连板")):
        s = rows[::3]
        r, t = corr([x[k] for x in s], [x[4] for x in s])
        print(f"  {nm:8s} 非重叠 r={r:+.3f} t={t:+.2f} n={len(s)}")

    print("\n【极端日之后的表现】")
    for lo, hi, nm in ((0, 43, "涨停<=43（冰点）"), (93, 999, "涨停>=93（过热）"),
                       (40, 999, "跌停>=40（恐慌）"), (0, 5, "跌停<=5（平静）")):
        sel = [x[4] for x in rows if lo <= x[1 if "涨停" in nm else 2] < hi]
        if len(sel) > 10:
            t = st.mean(sel) / (st.stdev(sel) / math.sqrt(len(sel)))
            print(f"  {nm:14s} n={len(sel):4d} 未来3日 均值{st.mean(sel)*100:+5.2f}% "
                  f"中位{st.median(sel)*100:+5.2f}% 胜率{sum(1 for x in sel if x>0)/len(sel)*100:4.1f}% t={t:+.2f}")

    print("\n【简单择时：昨涨停数>=60 就持股，否则空仓（全市场等权，单边费万3）】")
    import itertools
    for thr in (50, 60, 70, 80):
        nav, navb, curve, curveb = 1.0, 1.0, [], []
        for i in range(1, len(P) - 1):
            r = P[i]["ew"]
            if r is None:
                continue
            hold = P[i - 1]["lu"] >= thr
            nav *= 1 + (r - 0.0003 if hold else 0)
            navb *= 1 + r
            curve.append(nav); curveb.append(navb)
            curve2 = curve
        def dd(c):
            peak, m = 0, 0
            for v in c:
                peak = max(peak, v)
                m = min(m, v / peak - 1)
            return m
        yrs = len(curve) / 243
        print(f"  阈值{thr}: 净值{nav:.3f}（年化{(nav**(1/yrs)-1)*100:+.1f}%）回撤{dd(curve)*100:.1f}%  |  "
              f"一直持有 净值{navb:.3f}（年化{(navb**(1/yrs)-1)*100:+.1f}%）回撤{dd(curveb)*100:.1f}%")


if __name__ == "__main__":
    main()
