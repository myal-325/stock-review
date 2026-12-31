# -*- coding: utf-8 -*-
"""既然选股没有边际，就验证这个项目真正的核心主张：
   情绪周期高低 → 全市场未来 3 日收益，是否单调可预测？
不做选股，只做择时。数据 2024-01 ~ 2026-11，693 天。
"""
import math
import statistics as st

from oos import load, build

FWD = 3


def main():
    print("加载 ...", flush=True)
    pool, bars = load()
    limit, lu, ld = build(pool, bars)
    dates = sorted(lu)
    idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}
    print(f"{len(dates)} 天", flush=True)

    # 每日等权收益（全市场，剔除停牌/异常）
    daily = {}
    for di in range(len(dates) - 1):
        d, n = dates[di], dates[di + 1]
        rs = []
        for code, rows in bars.items():
            i, k = idx.get((code, d)), idx.get((code, n))
            if i is None or k is None:
                continue
            c0, c1 = rows[i][4], rows[k][4]
            if c0 > 0 and c1 > 0:
                rs.append(c1 / c0 - 1)
        if rs:
            daily[d] = st.mean(rs)

    def fwd3(d):
        i = dates.index(d) if False else None  # 占位，用索引表
        return None

    pos = {d: i for i, d in enumerate(dates)}
    rows = []
    for d in dates:
        i = pos[d]
        if i + FWD >= len(dates):
            continue
        win = dates[i + 1:i + 1 + FWD]
        if not all(w in daily for w in win):
            continue
        f = 1.0
        for w in win:
            f *= 1 + daily[w]
        f -= 1
        mb = max([limit.get((c, d), 0) for c in lu.get(d, [])] or [0])
        rows.append((d, len(lu.get(d, [])), ld.get(d, 0), mb, f))

    def table(name, key, buckets):
        print(f"\n【{name} → 未来 {FWD} 日等权收益】")
        for lo, hi in buckets:
            sel = [r[4] for r in rows if lo <= key(r) < hi]
            if len(sel) < 20:
                print(f"  {lo:>5}~{hi:<5} n={len(sel):4d} 样本太少")
                continue
            print(f"  {lo:>5}~{hi:<5} n={len(sel):4d} 均值{st.mean(sel)*100:+5.2f}% "
                  f"中位{st.median(sel)*100:+5.2f}% 胜率{sum(1 for x in sel if x>0)/len(sel)*100:4.1f}%")

    table("涨停家数", lambda r: r[1], [(0, 20), (20, 40), (40, 60), (60, 80), (80, 120), (120, 999)])
    table("跌停家数", lambda r: r[2], [(0, 2), (2, 5), (5, 10), (10, 20), (20, 40), (40, 999)])
    table("最高连板", lambda r: r[3], [(0, 3), (3, 4), (4, 5), (5, 6), (6, 8), (8, 99)])

    # 分位数检验：涨停数 5 组
    print("\n【涨停家数分 5 组（等频）】")
    s = sorted(r[1] for r in rows)
    qs = [s[int(len(s) * p)] for p in (0.2, 0.4, 0.6, 0.8)]
    edges = [0] + qs + [9999]
    for a, b in zip(edges, edges[1:]):
        sel = [r[4] for r in rows if a <= r[1] < b]
        if sel:
            print(f"  {a:>4}~{b:<5} n={len(sel):4d} 均值{st.mean(sel)*100:+5.2f}% 中位{st.median(sel)*100:+5.2f}%")

    allr = [r[4] for r in rows]
    print(f"\n  全期基准：未来{FWD}日等权 均值{st.mean(allr)*100:+.2f}% 中位{st.median(allr)*100:+.2f}%（{len(allr)}天）")


if __name__ == "__main__":
    main()
