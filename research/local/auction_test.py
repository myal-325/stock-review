"""竞价量比 验证：把 data/auction 与前后两天的 data/snap 对齐，看「竞价量比」到底有没有预测力。

用法：
  python auction_test.py            # 全部已采集日期
  python auction_test.py --days 20  # 只看最近 20 个交易日

口径（沿用视频那套，但用可执行的方式定义）：
  prev_zt     昨日收盘 == 涨停价（容差 0.005），即「昨日涨停股」
  ratio       今日竞价成交额 / 昨日全天成交额 * 100  ← 视频里的「竞价量比」
  gap         今日竞价涨幅（= 昨日收盘到竞价价的涨幅，最接近「高开几个点」）
  intra       今日 close/open - 1（开盘后承接，9:25 买入的当日收益近似）
  zt         今日是否涨停收（close >= up_limit - 0.005）

输出：
  ①昨日涨停股 × 量比分档 → 今日 intra / 涨停率 / 均值 gap
  ②昨日涨停股 × 竞价涨幅分档 → 今日 intra（与 gap_next_test.py 的日线结论对照）
  ③全部股票作为基准（同一分档）
"""
from __future__ import annotations

import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
AUCDIR = os.path.join(HERE, "data", "auction")
SNAPDIR = os.path.join(HERE, "data", "snap")

RATIO_BUCKETS = [(0, 3), (3, 5), (5, 8), (8, 10), (10, 15), (15, 25), (25, 999)]
GAP_BUCKETS = [(-99, -4), (-4, -2), (-2, 0), (0, 2), (2, 4), (4, 6), (6, 8), (8, 99)]


def load_snap(date):
    path = os.path.join(SNAPDIR, f"{date}.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return (json.load(f).get("rows") or {})


def is_zt(row):
    up = row.get("up_limit")
    return bool(up) and row["close"] >= up - 0.005


def load_pairs(days=None):
    files = sorted(glob.glob(os.path.join(AUCDIR, "*.json")))
    out = []
    for path in files:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        date = doc["date"]
        prev = doc.get("prev_date") or None
        if not prev:
            continue
        out.append((prev, date, doc.get("rows") or []))
    return out[-days:] if days else out


def collect(pairs):
    recs = []  # 每行：prev_zt, ratio, gap, intra, zt
    for prev, date, arows in pairs:
        prev_rows = load_snap(prev)
        cur_rows = load_snap(date)
        if not prev_rows or not cur_rows:
            continue
        for r in arows:
            code = r["code"]
            ratio = r.get("ratio")
            cur = cur_rows.get(code)
            if ratio is None or not cur:
                continue
            p = prev_rows.get(code)
            op, cl = cur.get("open"), cur.get("close")
            if not op or not cl or op <= 0:
                continue
            recs.append(dict(code=code, name=r.get("name"), prev_zt=bool(p and is_zt(p)),
                             ratio=ratio, gap=r.get("chg_pct") or 0.0,
                             intra=(cl / op - 1) * 100, zt=is_zt(cur), amt=cur.get("amount_wan") or 0))
    return recs


def table(recs, key, buckets, title):
    print(f"\n{title}（样本 {len(recs)}）")
    print(f"{'分档':>10} {'n':>7} {'均值':>9} {'胜率':>7}")
    for lo, hi in buckets:
        sel = [r for r in recs if lo <= r[key] < hi]
        if not sel:
            continue
        vals = [r["intra"] for r in sel]
        tag = f"{lo if lo > -99 else '−∞'}~{hi if hi < 99 else '+∞'}"
        print(f"{tag:>10} {len(sel):>7} {sum(vals) / len(vals):>8.2f}% "
              f"{sum(1 for v in vals if v > 0) / len(vals) * 100:>6.1f}%")


def main():
    args = sys.argv[1:]
    days = int(args[args.index("--days") + 1]) if "--days" in args else None
    pairs = load_pairs(days)
    if not pairs:
        print("还没有竞价数据（data/auction 为空）。先等 09:26 的定时任务跑几天。")
        return 0
    print(f"已采集 {len(pairs)} 个交易日的竞价数据：{pairs[0][1]} ~ {pairs[-1][1]}")

    recs = collect(pairs)
    if not recs:
        print("[warn] 对齐后没有样本（检查对应日期的 snap 是否齐全）")
        return 0

    zt = [r for r in recs if r["prev_zt"]]
    print(f"\n总样本 {len(recs)}，其中「昨日涨停股」{len(zt)} 个")
    if zt:
        zt_vals = [r["intra"] for r in zt]
        print(f"昨日涨停股今日：开盘后均值 {sum(zt_vals) / len(zt_vals):+.2f}%，"
              f"胜率 {sum(1 for v in zt_vals if v > 0) / len(zt_vals) * 100:.1f}%，"
              f"今日涨停率 {sum(1 for r in zt if r['zt']) / len(zt) * 100:.1f}%")
        table(zt, "ratio", RATIO_BUCKETS, "①昨日涨停 × 竞价量比分档 → 今日开盘后收益")
        table(zt, "gap", GAP_BUCKETS, "②昨日涨停 × 竞价涨幅分档 → 今日开盘后收益")
    table(recs, "ratio", RATIO_BUCKETS, "③全部股票 × 竞价量比分档（基准）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
