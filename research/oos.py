# -*- coding: utf-8 -*-
"""真·样本外验证：2024-01-01 ~ 2025-12-31 定规则，2026-01-01 ~ 2026-11-13 验规则。

规则固定不改：
  A 旧规则 = 封板 & 连板>=2 & 前三板块，次日限价 @收盘*0.97 回踩成交，止损 lo*0.93，持 3 日
  B 新规则 = 封板 & 连板>=2，次日收盘买，止损 -13%，持 3 日
  两者都过「杀跌档闸门」：当日跌停>=40 或涨停<=20 不开仓
"""
import glob
import json
import math
import os
import statistics as st
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
FEE = 0.0012


def f(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def board_pct(code, name):
    n = (name or "").upper()
    if "ST" in n:
        return 0.05
    if code.startswith("sz.30") or code.startswith("sh.68"):
        return 0.20
    if code.startswith("bj."):
        return 0.30
    return 0.10


def load():
    if os.environ.get("HIST_SRC", "db").lower() != "jsonl":
        try:
            return load_db(since=os.environ.get("DB_SINCE", "2021-01-01"))
        except Exception as exc:
            print(f"[load] duckdb 不可用，回退 jsonl: {exc}")
    pool = {p["code"]: p for p in json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))}
    bars = defaultdict(dict)          # code -> {date: (o,h,l,c,pc,amt)}
    # 新抓的历史（7 列紧凑格式）
    for fp in sorted(glob.glob(os.path.join(HERE, "data", "hist", "shard_*.jsonl"))):
        for line in open(fp, encoding="utf-8"):
            if not line.strip():
                continue
            o = json.loads(line)
            code = o["code"]
            if "." not in code:                 # sh600000 -> sh.600000，与 pool/shard 同一把钥匙
                code = code[:2] + "." + code[2:]
            b = bars[code]
            for r in o.get("rows") or []:
                if len(r) >= 6 and f(r[4]) > 0:
                    b[r[0]] = (f(r[1]), f(r[2]), f(r[3]), f(r[4]), f(r[5]), f(r[6]) if len(r) > 6 else 0)
    # 原有 shard（10 列 baostock 格式）覆盖同一天，精度更高
    for fp in sorted(glob.glob(os.path.join(PROJ, "_data", "shard_*.jsonl"))):
        for line in open(fp, encoding="utf-8"):
            if not line.strip():
                continue
            o = json.loads(line)
            code = o.get("code")
            b = bars[code]
            for r in o.get("rows") or []:
                if len(r) >= 9 and f(r[5]) > 0:
                    b[r[0]] = (f(r[2]), f(r[3]), f(r[4]), f(r[5]), f(r[6]), f(r[8]))
    out = {}
    for code, d in bars.items():
        rows = sorted(d.items())
        out[code] = [(k, v[0], v[1], v[2], v[3], v[4], v[5]) for k, v in rows]   # date,o,h,l,c,pc,amt
    return pool, out


DB_PATH = os.environ.get("MARKETDB", r"D:\exe\marketdb\market.duckdb")


def load_db(db_path: str = DB_PATH, since: str = "2015-01-01"):
    """从 marketdb 的 DuckDB 读全市场日线，返回与 load() 完全同构的 {code: [(date,o,h,l,c,pc,amt)]}。

    性能要点（10.4M 行）：
    - SQL 里做完重活：code→整数 cid（dense_rank）、date→日期、preclose=lag(close)、amt=volume*close；
    - 已知差异：除权日 preclose 与 jsonl（baostock 前收）不一致，抽样 4500 行里 7 行（0.16%），全部是分红除权日；
      build() 的 45% 除权守卫仍在，回测统计上影响可忽略。需要精确前收时用 HIST_SRC=jsonl。
    - 取回后**整列走 Arrow→numpy（零 Python 对象）**，只有日期做一次向量化 datetime64→str；
    - 按 code 的连续区间用 C 层 zip 拼元组，避免一千万次 Python 循环。
    """
    import duckdb
    import numpy as np
    con = duckdb.connect(db_path, read_only=True)
    try:
        sql = f"""
        with base as (
          select thscode, date, open, high, low, close, volume
          from raw_kline_daily
          where interval='1d' and adjusted='none' and date >= DATE '{since}'
        ), ranked as (
          select *, dense_rank() over (order by thscode) as cid,
                 lag(close) over (partition by thscode order by date) as pc
          from base
        )
        select cid, thscode, date, open, high, low, close, coalesce(pc, -1) as pc, volume*close as amt
        from ranked order by thscode, date
        """
        tb = con.execute(sql).fetch_arrow_table()
        names = con.execute(
            "select distinct thscode from raw_kline_daily where interval='1d' and adjusted='none' "
            f"and date >= DATE '{since}' order by thscode").fetchall()
    finally:
        con.close()
    if tb.num_rows == 0:
        return {}, {}
    n = tb.num_rows

    def col(name):
        return tb.column(name).to_numpy(zero_copy_only=False)

    cid = col("cid").astype(np.int32)
    di = col("date").astype("datetime64[D]")
    o_ = col("open").astype(np.float64)
    h_ = col("high").astype(np.float64)
    l_ = col("low").astype(np.float64)
    c_ = col("close").astype(np.float64)
    pc_ = col("pc").astype(np.float64)
    amt_ = col("amt").astype(np.float64)
    dates = np.datetime_as_string(di, unit="D")

    ok = (pc_ > 0) & (c_ > 0) & np.isfinite(o_)
    idx = np.nonzero(ok)[0]
    suff = {".SH": "sh.", ".SZ": "sz.", ".BJ": "bj."}
    pool = {p["code"]: p for p in json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))}
    bars = {}
    # cid 连续：按 cid 变换点切段
    cid_v = cid[idx]
    cut = np.nonzero(cid_v[1:] != cid_v[:-1])[0] + 1
    starts = np.concatenate(([0], cut)); ends = np.concatenate((cut, [len(cid_v)]))
    code_list = [nm[0] for nm in names]
    D, O, H, L, C, P, A = dates[idx], o_[idx], h_[idx], l_[idx], c_[idx], pc_[idx], amt_[idx]
    for a, b in zip(starts.tolist(), ends.tolist()):
        raw = code_list[int(cid_v[a]) - 1]
        pre = suff.get(raw[-3:].upper())
        if not pre:
            continue
        bars[pre + raw[:-3]] = list(zip(D[a:b].tolist(), O[a:b].tolist(), H[a:b].tolist(),
                                        L[a:b].tolist(), C[a:b].tolist(), P[a:b].tolist(), A[a:b].tolist()))
    return pool, bars


def ma(rows, i, n):
    if i + 1 < n:
        return 0.0
    s = [rows[j][4] for j in range(i - n + 1, i + 1)]
    return sum(s) / n if all(x > 0 for x in s) else 0.0


def build(pool, bars):
    limit, lu, ld = {}, defaultdict(list), defaultdict(int)
    for code, rows in bars.items():
        pct = board_pct(code, pool.get(code, {}).get("name", ""))
        cnt = 0
        for d, o, h, l, c, pc, amt in rows:
            if pc <= 0 or c <= 0:
                cnt = 0
                continue
            if c > pc * 1.45 or c < pc * 0.65:      # 除权/新股，别当涨跌停
                cnt = 0
                continue
            lim, rlim = round(pc * (1 + pct), 2), round(pc * (1 - pct), 2)
            tol = max(0.011, c * 0.0012)
            if abs(c - lim) <= tol:
                cnt += 1
                limit[(code, d)] = cnt
                lu[d].append(code)
            else:
                cnt = 0
                if abs(c - rlim) <= tol:
                    ld[d] += 1
    return limit, lu, ld


def test(pool, bars, limit, lu, ld, idx, dates, lo_date, hi_date, rule):
    trades = []
    top = {}
    for d in dates:
        if d < lo_date or d > hi_date:
            continue
        sec = Counter(pool.get(c, {}).get("industry", "") for c in lu.get(d, []))
        top[d] = {s for s, _ in sec.most_common(3)}
    for di, d in enumerate(dates):
        if d < lo_date or d > hi_date or di + 4 >= len(dates):
            continue
        if ld.get(d, 0) >= 40 or len(lu.get(d, [])) <= 20:
            continue
        cand = []
        for code in lu.get(d, []):
            b = limit.get((code, d), 0)
            if b < 2:
                continue
            if rule == "A" and pool.get(code, {}).get("industry") not in top.get(d, set()):
                continue
            rows, i = bars.get(code), idx.get((code, d))
            if not rows or i is None:
                continue
            close, m5 = rows[i][4], ma(rows, i, 5)
            if not m5:
                continue
            cand.append((code, close, m5, b, rows[i][6]))
        cand.sort(key=lambda x: (-x[3], -x[4]))
        nxt = dates[di + 1]
        for code, close, m5, b, _ in cand[:2]:
            rows = bars[code]
            k = idx.get((code, nxt))
            if k is None:
                continue
            o1, h1, l1, c1 = rows[k][1], rows[k][2], rows[k][3], rows[k][4]
            if rule == "A":
                hi = close * 0.97
                if l1 > hi:
                    continue
                entry = min(o1, hi)
                stop = round(max(m5, close * 0.93) * 0.93, 2)
            else:
                entry = c1
                stop = round(entry * 0.87, 2)
            if entry <= 0:
                continue
            px = None
            for kk in range(k + 1, min(k + 3, len(rows) - 1) + 1):
                r = rows[kk]
                if r[1] and r[1] <= stop:
                    px = r[1]; break
                if r[3] <= stop:
                    px = stop; break
                if kk == min(k + 3, len(rows) - 1):
                    px = r[4]
            if px is None:
                continue
            trades.append((d, (px / entry - 1) - FEE))
    return trades


def rep(tag, tr):
    if not tr:
        print(f"  {tag:22s} 无成交"); return
    r = [x for _, x in tr]
    win = [x for x in r if x > 0]
    loss = [x for x in r if x <= 0]
    pf = sum(win) / abs(sum(loss)) if loss else 9.99
    m, sd = st.mean(r), st.stdev(r)
    t = m / (sd / math.sqrt(len(r))) if sd else 0
    print(f"  {tag:22s} n={len(r):4d} 胜率{len(win)/len(r)*100:5.1f}% 期望{m*100:+5.2f}% "
          f"中位{st.median(r)*100:+5.2f}% PF{pf:4.2f} t={t:5.2f} 最差{min(r)*100:+5.1f}%")


def main():
    print("加载数据 ...", flush=True)
    pool, bars = load()
    print(f"  {len(bars)} 只", flush=True)
    limit, lu, ld = build(pool, bars)
    dates = sorted(lu)
    print(f"  {len(dates)} 个交易日 {dates[0]} ~ {dates[-1]}", flush=True)
    idx = {(c, r[0]): i for c, rows in bars.items() for i, r in enumerate(rows)}

    for lo, hi, name in (("2024-01-01", "2025-12-31", "样本内 2024-2025"),
                         ("2026-01-01", "2026-11-13", "样本外 2026")):
        print(f"\n=== {name} ===")
        rep("A 旧规则", test(pool, bars, limit, lu, ld, idx, dates, lo, hi, "A"))
        rep("B 新规则", test(pool, bars, limit, lu, ld, idx, dates, lo, hi, "B"))
        # 市场基准：等权 3 日漂移
        dr = []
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
                dr.append(st.mean(rs))
        if dr:
            print(f"  {'市场等权3日漂移':22s} 均值{st.mean(dr)*100:+.2f}% 中位{st.median(dr)*100:+.2f}%（n={len(dr)} 天）")


if __name__ == "__main__":
    main()
