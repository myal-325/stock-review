#!/usr/bin/env python3
"""把当日快照（data/snap/<date>.json）追加进 data/hist_recent/shard_0.jsonl。

云端没有本地 DuckDB，靠这个脚本让「连板梯队 / 晋级率 / 昨日观察兑现」
每天都能看到前一天的数据（否则 hist_recent 停在打包那天）。

行格式必须与 hist_recent 一致（10 字段）：
    [date, 0, open, high, low, close, preclose, volume*100, amount_wan*1e4, 0]

用法：
    python tools/append_hist.py                 # 用 data/snap 里最新一天
    python tools/append_hist.py --date 2026-11-28
    python tools/append_hist.py --rebuild 60    # 用 data/snap 最近 N 天重建（会保留更早的行）
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
SNAP_DIR = HERE / "data" / "snap"
HIST = HERE / "data" / "hist_recent" / "shard_0.jsonl"


def load_shard() -> dict[str, dict[str, list]]:
    """{code: {date: row}}"""
    out: dict[str, dict[str, list]] = {}
    if not HIST.exists():
        return out
    with HIST.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            o = json.loads(line)
            d = out.setdefault(o["code"], {})
            for r in o["rows"]:
                d[r[0]] = r
    return out


def snap_rows(date: str) -> int:
    p = SNAP_DIR / f"{date}.json"
    if not p.exists():
        raise SystemExit(f"没有快照 {p}")
    snap = json.loads(p.read_text(encoding="utf-8"))
    rows = snap.get("rows") or {}
    hist = load_shard()
    added = 0
    for raw_code, r in rows.items():
        code = str(raw_code).replace(".", "")
        try:
            close = float(r["close"])
            pre = float(r["preclose"] or close)
            row = [date, 0.0, float(r["open"] or close), float(r["high"] or close),
                   float(r["low"] or close), close, pre,
                   float(r["volume"] or 0) * 100.0,
                   float(r["amount_wan"] or 0) * 1e4, 0.0]
        except (KeyError, TypeError, ValueError):
            continue
        hist.setdefault(code, {})[date] = row
        added += 1
    tmp = HIST.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for code in sorted(hist):
            rs = [hist[code][d] for d in sorted(hist[code])]
            f.write(json.dumps({"code": code, "rows": rs}, ensure_ascii=False) + "\n")
    tmp.replace(HIST)
    return added


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default="")
    ap.add_argument("--rebuild", type=int, default=0, help="用最近 N 个快照重建")
    a = ap.parse_args()
    if a.rebuild:
        snaps = sorted(p.stem for p in SNAP_DIR.glob("*.json"))[-a.rebuild:]
    elif a.date:
        snaps = [a.date]
    else:
        snaps = sorted(p.stem for p in SNAP_DIR.glob("*.json"))[-1:]
    total = 0
    for d in snaps:
        n = snap_rows(d)
        total += n
        print(f"[append] {d} +{n} 行")
    print(f"[append] 共 {total} 行 → {HIST} ({HIST.stat().st_size/1e6:.1f} MB)")


if __name__ == "__main__":
    main()
