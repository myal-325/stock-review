"""把 data/snap/YYYY-MM-DD.json 的当日行情并入 marketdb 的 raw_kline_daily。

为什么需要它：`marketdb update-daily` 走 REST 逐只请求（每只一次 HTTP，客户端限速
0.2s/请求），5000+ 只票光是排队就要 17 分钟以上；而腾讯快照是全市场一次批量拉完
（fetch_snap.py 8 线程 0.7 秒），同一批数据已经落盘在 data/snap/。

单位换算是实测对齐过的（拿 2026-11-20 的 DB 行和快照逐字段比对）：
  快照 volume 单位是「手」 → DB volume = volume * 100（股）
  快照 amount_wan 单位是「万元」 → DB turnover = amount_wan * 10000（元）

用法：
  python tools/db_append_snap.py --snap data/snap/2026-11-24.json
  python tools/db_append_snap.py --snap data/snap/2026-11-23.json --snap data/snap/2026-11-24.json
  python tools/db_append_snap.py --snap data/snap/2026-11-24.json --rebuild-factors
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

API_PY = Path(r"D:\exe\finapi\Financial-API-main\python")
DEFAULT_DB = r"D:/exe/marketdb/market.duckdb"

_EX_MAP = {"sh": "SH", "sz": "SZ", "bj": "BJ"}


def to_thscode(key: str) -> str | None:
    """sh.600000 -> 600000.SH"""
    if "." not in key:
        return None
    ex, code = key.split(".", 1)
    ex = _EX_MAP.get(ex.lower())
    if not ex:
        return None
    return f"{code}.{ex}"


def load_rows(snap_path: Path) -> tuple[str, list[tuple], int]:
    snap = json.loads(snap_path.read_text(encoding="utf-8"))
    day = snap["date"]
    rows: list[tuple] = []
    skipped = 0
    for key, r in snap.get("rows", {}).items():
        thscode = to_thscode(key)
        if not thscode:
            skipped += 1
            continue
        try:
            o = float(r["open"])
            h = float(r["high"])
            lo = float(r["low"])
            c = float(r["close"])
            vol = float(r.get("volume") or 0.0)
            amt = float(r.get("amount_wan") or 0.0)
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        if c <= 0:
            skipped += 1
            continue
        rows.append((thscode, day, o, h, lo, c, vol * 100.0, amt * 10000.0))
    return day, rows, skipped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--snap", action="append", required=True, help="可重复传入多个快照")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rebuild-factors", action="store_true", help="顺便重建复权因子与视图（很慢）")
    args = ap.parse_args()

    sys.path.insert(0, str(API_PY))
    import duckdb
    from marketdb.batch import new_batch_id, record_batch_finish, record_batch_start

    for snap_arg in args.snap:
        snap_path = Path(snap_arg)
        day, rows, skipped = load_rows(snap_path)
        if not rows:
            print(f"[skip] {snap_path} 没有可用行")
            continue
        print(f"[load] {snap_path.name} date={day} rows={len(rows)} skipped={skipped}")
        if args.dry_run:
            print("       样本:", rows[0])
            continue

        t0 = time.time()
        con = duckdb.connect(args.db)
        try:
            batch_id = new_batch_id("snap-kline")
            record_batch_start(
                con,
                batch_id=batch_id,
                source="tencent-snap",
                kind="kline_daily",
                notes=f"snapshot {day} ({snap_path.name})",
            )
            before = con.execute(
                "SELECT COUNT(*) FROM raw_kline_daily WHERE date = ?", [day]
            ).fetchone()[0]
            con.executemany(
                "INSERT OR REPLACE INTO raw_kline_daily "
                "(thscode, date, open, high, low, close, volume, turnover, "
                " currency, interval, adjusted, source_batch_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'CNY', '1d', 'none', ?)",
                [(*r, batch_id) for r in rows],
            )
            after = con.execute(
                "SELECT COUNT(*) FROM raw_kline_daily WHERE date = ?", [day]
            ).fetchone()[0]
            record_batch_finish(con, batch_id=batch_id, row_count=len(rows))
            print(
                f"[done] {day} 写入 {len(rows)} 行（原有 {before} → 现有 {after}），"
                f"batch={batch_id}，{time.time()-t0:.1f}s"
            )
            if args.rebuild_factors:
                from marketdb.calculations.adjustment import rebuild_adjustment_factors
                from marketdb.schema import rebuild_views

                t1 = time.time()
                n = rebuild_adjustment_factors(con)
                print(f"[factors] {n} 行，{time.time()-t1:.1f}s")
                t2 = time.time()
                rebuild_views(con)
                print(f"[views] {time.time()-t2:.1f}s")
        finally:
            con.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
