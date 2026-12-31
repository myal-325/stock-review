import sys, io, json
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import duckdb
con = duckdb.connect(r"D:\exe\marketdb\market.duckdb", read_only=True)
# 45日涨幅前30
q = """
WITH d AS (SELECT max(date) md FROM raw_kline_daily)
SELECT thscode, max(CASE WHEN date=(SELECT md FROM d) THEN close END) c_last,
       max(CASE WHEN date<= (SELECT md FROM d)-45 THEN close END) c_old
FROM raw_kline_daily
GROUP BY thscode
"""
# 简化：取 45 日前后
q2 = """
WITH t AS (SELECT thscode, date, close,
  ROW_NUMBER() OVER (PARTITION BY thscode ORDER BY date DESC) rn
  FROM raw_kline_daily WHERE interval='1d' AND date>=DATE '2026-10-01')
SELECT thscode,
  max(CASE WHEN rn=1 THEN close END) AS last,
  max(CASE WHEN rn=32 THEN close END) AS old32
FROM t GROUP BY thscode
"""
try:
    df = con.execute(q2).fetchdf()
    df["chg"] = (df["last"]/df["old32"]-1)*100
    df = df[(df.old32>0) & (df.last>0)].dropna()
    tops = df.sort_values("chg", ascending=False).head(25)
    for r in tops.itertuples():
        print(f"{r.thscode:12s} {r.old32:8.2f} -> {r.last:8.2f}  {r.chg:+6.1f}%")
except Exception as e:
    print("ERR", repr(e))
con.close()
