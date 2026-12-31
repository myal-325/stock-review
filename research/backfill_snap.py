"""用 shard 历史回补「合成快照」（只有一根日 K，没有交易所限价，按板块规则推算），
用于回放历史交易日 / 周复盘，等真实快照抓到后会被同路径覆盖。

用法：python backfill_snap.py --from 2026-11-09 --to 2026-11-13
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from metrics import load_history, load_pool, SNAPDIR  # noqa: E402


def main():
    args = sys.argv[1:]
    d0 = args[args.index("--from") + 1] if "--from" in args else "2026-11-09"
    d1 = args[args.index("--to") + 1] if "--to" in args else "2026-11-13"
    hist = load_history()
    pool = load_pool()
    os.makedirs(SNAPDIR, exist_ok=True)
    dates = sorted({r[0] for rows in hist.values() for r in rows if d0 <= r[0] <= d1})
    made = 0
    for date in dates:
        path = os.path.join(SNAPDIR, f"{date}.json")
        if os.path.exists(path):
            print(f"skip {date} (exists)")
            continue
        rows = {}
        for code, rs in hist.items():
            r = next((x for x in rs if x[0] == date), None)
            if not r or r[5] <= 0 or r[4] <= 0:
                continue
            rows[code] = dict(name=pool.get(code, {}).get("name", ""), close=r[4], preclose=r[5],
                              open=r[1], high=r[2], low=r[3], volume=r[6] / 100,
                              amount_wan=r[7] / 1e4, turnover=r[8],
                              up_limit=None, down_limit=None,
                              chg_pct=round((r[4] / r[5] - 1) * 100, 2), ts=date.replace("-", "") + "150000")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(dict(date=date, fetched_at="synth", synth=True, rows=rows), f, ensure_ascii=False)
        made += 1
        print(f"synth {date}: {len(rows)} rows")
    print(f"done, {made} file(s) created in {SNAPDIR}")


if __name__ == "__main__":
    main()
