# -*- coding: utf-8 -*-
"""择时规则的样本外验证：2024-2025 选阈值，2026 只验不改。"""
import json
import os
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
P = [x for x in json.load(open(os.path.join(HERE, "data", "market_panel.json"), encoding="utf-8"))]

FEE = 0.0003


def sim(thr, lo, hi):
    nav, curve, hold_prev = 1.0, [], None
    days = 0
    for i in range(1, len(P) - 1):
        d = P[i]["date"]
        r = P[i]["ew"]
        if r is None or d < lo or d > hi:
            continue
        hold = P[i - 1]["lu"] >= thr
        cost = FEE if (hold_prev is not None and hold != hold_prev) else 0
        if hold:
            nav *= 1 + r - cost
        days += 1
        hold_prev = hold
        curve.append(nav)
    peak, dd = 0, 0
    for v in curve:
        peak = max(peak, v)
        dd = min(dd, v / peak - 1)
    return nav, dd, days


def main():
    print("【阈值在 2024-2025 上挑，2026 只验】")
    print("  阈值   2024-25净值  年化    2026净值  2026年化   2026回撤")
    best = None
    for thr in (40, 50, 60, 70, 80, 90, 100):
        a, da, na = sim(thr, "2024-01-01", "2025-12-31")
        b, db, nb = sim(thr, "2026-01-01", "2026-12-31")
        print(f"  {thr:>4}   {a:8.3f}   {(a**(243/na)-1)*100:+6.1f}%  {b:8.3f}  "
              f"{(b**(243/nb)-1)*100:+7.1f}%  {db*100:7.1f}%")
        if best is None or a > best[1]:
            best = (thr, a, b, db)
    # 基准
    for lo, hi, nm in (("2024-01-01", "2025-12-31", "2024-25"), ("2026-01-01", "2026-12-31", "2026")):
        nav, n = 1.0, 0
        for i in range(1, len(P) - 1):
            r = P[i]["ew"]
            if r is None or not (lo <= P[i]["date"] <= hi):
                continue
            nav *= 1 + r
            n += 1
        print(f"\n  一直持有 {nm}: 净值{nav:.3f} 年化{(nav**(243/n)-1)*100:+.1f}%")

    thr = best[0]
    print(f"\n  2024-25 最优阈值 = {thr} → 2026 实际净值 {best[2]:.3f}")


if __name__ == "__main__":
    main()
