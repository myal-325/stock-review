# -*- coding: utf-8 -*-
"""把每日市场面板算一次存盘，之后所有统计都秒出。
data/market_panel.json = [{date, lu, ld, mb, ew}]
"""
import json
import os
import statistics as st

from oos import load, build

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "market_panel.json")


def main():
    pool, bars = load()
    limit, lu, ld = build(pool, bars)
    dates = sorted(lu)
    idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}
    panel = []
    for di, d in enumerate(dates):
        n = dates[di + 1] if di + 1 < len(dates) else None
        ew = None
        if n:
            rs = []
            for code, rows in bars.items():
                i, k = idx.get((code, d)), idx.get((code, n))
                if i is None or k is None:
                    continue
                c0, c1 = rows[i][4], rows[k][4]
                if c0 > 0 and c1 > 0 and abs(c1 / c0 - 1) < 0.35:
                    rs.append(c1 / c0 - 1)
            if rs:
                ew = st.mean(rs)
        mb = max([limit.get((c, d), 0) for c in lu.get(d, [])] or [0])
        panel.append({"date": d, "lu": len(lu.get(d, [])), "ld": ld.get(d, 0), "mb": mb, "ew": ew})
    json.dump(panel, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    print(f"存入 {OUT}：{len(panel)} 天，{os.path.getsize(OUT)/1024:.0f}KB")
    print("样例", panel[-5:])


if __name__ == "__main__":
    main()
