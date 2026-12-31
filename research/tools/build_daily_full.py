# -*- coding: utf-8 -*-
"""全市场十年日度宽度（对齐日卡 5,224 只口径）：涨跌停/中位/上涨占比

源：D:/exe/marketdb/market.duckdb  raw_kline_daily（2016-11-21 起，5,580 只，含创业板/科创板/北交所）
涨跌停：按板块与时期判定——主板 10%、创业板 2020-08-24 前 10% 后 20%、科创板 20%、北交所 30%
除权噪声：|涨跌| > 31% 视为公司行为/脏数据，不计入涨跌停
输出：out/hmm_daily_full.csv（date,lu,ld,med,upr,n）
"""
import os
import sys

import duckdb
import numpy as np

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "out")
DB = r"D:/exe/marketdb/market.duckdb"

SQL = """
WITH base AS (
  SELECT thscode, date, close,
         lag(close) OVER (PARTITION BY thscode ORDER BY date) AS preclose
  FROM raw_kline_daily
),
raw AS (
  SELECT date, thscode, close / preclose - 1.0 AS chg,
         CASE
           WHEN substr(thscode,1,3) IN ('300','301') AND date >= DATE '2020-08-24' THEN 0.20
           WHEN substr(thscode,1,3) IN ('300','301') THEN 0.10
           WHEN substr(thscode,1,3) = '688' THEN 0.20
           WHEN substr(thscode,1,3) IN ('920','430') OR substr(thscode,1,2) IN ('83','87','88','82') THEN 0.30
           ELSE 0.10
         END AS lim
  FROM base
  WHERE preclose IS NOT NULL AND preclose > 0 AND close > 0
),
ok AS (
  SELECT date, chg, lim FROM raw WHERE chg BETWEEN -0.31 AND 0.35
)
SELECT date,
       count(*) AS n,
       sum(CASE WHEN chg >= lim - 0.005 THEN 1 ELSE 0 END) AS lu,
       sum(CASE WHEN chg <= -lim + 0.005 THEN 1 ELSE 0 END) AS ld,
       quantile_cont(chg, 0.5) * 100 AS med,
       avg(CASE WHEN chg > 0 THEN 1.0 ELSE 0.0 END) AS upr
FROM ok
GROUP BY date
ORDER BY date
"""


def main():
    con = duckdb.connect(DB, read_only=True)
    rows = con.execute(SQL).fetchall()
    print("已聚合 %d 个交易日" % len(rows))
    path = os.path.join(OUT, "hmm_daily_full.csv")
    with open(path, "w", encoding="utf-8") as f:
        for d, n, lu, ld, med, upr in rows:
            f.write("%s,%d,%d,%.4f,%.4f,%d\n" % (d, lu, ld, med, upr, n))
    arr = np.array([[r[2], r[3], r[4], r[5], r[1]] for r in rows], dtype=float)  # lu, ld, med, upr, n
    print("日期 %s → %s" % (rows[0][0], rows[-1][0]))
    print("每日样本 中位 %d  最小 %d  最大 %d" % (np.median(arr[:, 4]), arr[:, 4].min(), arr[:, 4].max()))
    print("涨停 中位 %.0f P90 %.0f P99 %.0f｜跌停 中位 %.0f P90 %.0f P99 %.0f"
          % (np.median(arr[:, 0]), np.percentile(arr[:, 0], 90), np.percentile(arr[:, 0], 99),
             np.median(arr[:, 1]), np.percentile(arr[:, 1], 90), np.percentile(arr[:, 1], 99)))
    print("跌停≥40 的日子 %d 天（%.1f%%）" % ((arr[:, 1] >= 40).sum(), (arr[:, 1] >= 40).mean() * 100))
    print("已存", path)


if __name__ == "__main__":
    main()
