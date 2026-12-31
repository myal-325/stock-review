"""集合竞价快照（09:25 竞价结果），用于验证「竞价量比」战法。

用法：
  python fetch_auction.py            # 抓一次 -> data/auction/YYYY-MM-DD.json
  python fetch_auction.py --show 8   # 顺便打印竞价额最大的 8 只
  python fetch_auction.py --stats    # 只打印分布摘要（不落盘）

字段（复用 fetch_snap 的腾讯解析）：
  close      竞价成交价（09:25 撮合价）
  preclose   昨收
  chg_pct    竞价涨幅 %
  amount_wan 竞价成交额（万元）
  prev_amt   上一交易日全天成交额（万元，来自 data/snap/<上一交易日>.json）
  ratio      竞价额 / 昨日全天额 * 100（%，战法里的「竞价量比」）

注意：必须在 09:25 之后、09:30 之前跑；09:30 之后抓到的是「开盘至今」而不是竞价。
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from fetch_snap import grab, load_pool  # noqa: E402

SNAPDIR = os.path.join(HERE, "data", "snap")
AUCDIR = os.path.join(HERE, "data", "auction")

BUCKETS = [(0, 3), (3, 5), (5, 8), (8, 10), (10, 15), (15, 25), (25, 999)]


def prev_snapshot(today: str):
    """找严格早于今天的最近一份快照，返回 (date, rows)。"""
    files = sorted(glob.glob(os.path.join(SNAPDIR, "*.json")))
    for path in reversed(files):
        date = os.path.basename(path)[:-5]
        if date >= today:
            continue
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except Exception:
            continue
        rows = doc.get("rows") or {}
        if rows:
            return doc.get("date", date), rows
    return None, {}


def build(snap: dict, prev_rows: dict) -> list:
    out = []
    for code, v in snap.items():
        amt = v.get("amount_wan") or 0.0
        p = prev_rows.get(code) or {}
        prev_amt = p.get("amount_wan") or 0.0
        ratio = round(amt / prev_amt * 100, 2) if prev_amt > 0 else None
        out.append(dict(
            code=code, name=v["name"],
            auction_price=v["close"], preclose=v["preclose"], chg_pct=v["chg_pct"],
            amount_wan=round(amt, 1), prev_amt=round(prev_amt, 1), ratio=ratio,
            up_limit=v.get("up_limit"), down_limit=v.get("down_limit"),
        ))
    out.sort(key=lambda r: -(r["amount_wan"] or 0))
    return out


def stats(rows: list) -> list:
    lines = []
    total = len(rows)
    if not total:
        return ["空数据"]
    zero = sum(1 for r in rows if not r["amount_wan"])
    lines.append(f"样本 {total} 只，竞价额=0 {zero} 只（{zero / total * 100:.1f}%，停牌/新股/一字的可能）")

    priced = [r for r in rows if r["ratio"] is not None and r["amount_wan"]]
    lines.append(f"有效量比 {len(priced)} 只")
    if priced:
        rs = sorted(r["ratio"] for r in priced)
        am = sorted(r["amount_wan"] for r in priced)
        lines.append(f"全样本量比 中位 {rs[len(rs) // 2]:.1f}% / 均值 {sum(rs) / len(rs):.1f}%；"
                     f"竞价额 中位 {am[len(am) // 2]:.0f} 万")
    lines.append("竞价量比分布（占有效样本）:")
    for lo, hi in BUCKETS:
        n = sum(1 for r in priced if lo <= r["ratio"] < hi)
        tag = f"{lo:>2}~{hi if hi < 999 else '+':>3}%"
        lines.append(f"  {tag}: {n:5d}  {n / max(1, len(priced)) * 100:5.1f}%")

    zt = [r for r in priced if r.get("up_limit") and r["auction_price"] >= r["up_limit"] - 0.005]
    if zt:
        ratios = sorted(r["ratio"] for r in zt)
        med = ratios[len(ratios) // 2]
        lines.append(f"竞价即涨停（一字）{len(zt)} 只，量比中位 {med:.1f}%（一字板量能天然小）")

    top = sorted(priced, key=lambda r: -r["ratio"])[:10]
    lines.append("量比最大的 10 只（注意分母小会放大）:")
    for r in top:
        lines.append(f"  {r['code']} {r['name'][:6]:<8} 竞价额 {r['amount_wan']:>9.0f} 万 "
                     f"昨日 {r['prev_amt']:>10.0f} 万  量比 {r['ratio']:>6.2f}%  竞价涨幅 {r['chg_pct']:+.2f}%")
    return lines


def main():
    args = sys.argv[1:]
    show = int(args[args.index("--show") + 1]) if "--show" in args else 0
    only_stats = "--stats" in args

    now = time.localtime()
    hm = now.tm_hour * 60 + now.tm_min
    in_window = (9 * 60 + 25) <= hm <= (9 * 60 + 31)
    if not in_window and "--force" not in args:
        print(f"[warn] 现在 {now.tm_hour:02d}:{now.tm_min:02d} 不在 09:25-09:31 竞价窗口，"
              f"抓到的成交额是「开盘至今累计」而不是竞价额；如仍要写入请加 --force", file=sys.stderr)
        return 2

    pool = load_pool()
    codes = [p["code"] for p in pool]
    t0 = time.time()
    snap = grab(codes)
    dt = time.time() - t0
    if not snap:
        print("[error] 抓取为空（网络或接口异常）", file=sys.stderr)
        return 1

    ts = next(iter(snap.values()))["ts"]
    date = f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}"
    prev_date, prev_rows = prev_snapshot(date)
    rows = build(snap, prev_rows)

    print(f"pool={len(codes)} got={len(snap)} in {dt:.1f}s  行情日期={date}  上一交易日={prev_date or '无'}")
    if not only_stats:
        os.makedirs(AUCDIR, exist_ok=True)
        path = os.path.join(AUCDIR, f"{date}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(date=date, fetched_at=time.strftime("%Y-%m-%d %H:%M:%S"),
                           quote_ts=ts, prev_date=prev_date, rows=rows), f, ensure_ascii=False)
        print(f"saved {path} ({os.path.getsize(path) / 1e6:.2f} MB, {len(rows)} rows)")

    for line in stats(rows):
        print(line)
    if show:
        for r in rows[:show]:
            print(f"  {r['code']} {r['name']} 竞价 {r['auction_price']} ({r['chg_pct']:+.2f}%) "
                  f"额 {r['amount_wan']:.0f} 万 量比 {r['ratio']}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
