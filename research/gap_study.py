#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""护盘裂口（指数 − 个股中位数）的预测力检验。

裂口 = 沪深300 当日涨跌 − 主板全体个股当日涨跌中位数（百分点）。
问题：裂口越大（指数被权重托住、个股在杀），之后 1/3/5 日的等权收益是好是坏？

    python gap_study.py            # 默认 data/hist10
"""
from __future__ import annotations

import json
import math
import os
import sys
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(r"D:\新建文件夹\wx")
HIST = HERE / (os.environ.get("HIST_DIR") or "data/hist10")
CACHE = HERE / "data" / "index_hs300.json"


def fetch_index(code: str = "sh000300") -> dict[str, float]:
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    out: dict[str, float] = {}
    for a, b in (("2015-01-01", "2019-12-31"), ("2020-01-01", "2030-01-01")):
        url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
               f"?param={code},day,{a},{b},1500,")
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        k = d["data"][code]
        rows = k.get("day") or k.get("qfqday") or []
        for x in rows:
            out[x[0]] = float(x[2])
    CACHE.parent.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def main() -> int:
    idx = fetch_index()
    chg = defaultdict(list)  # date -> [个股涨跌%]
    for f in sorted(HIST.glob("shard_*.jsonl")):
        with f.open(encoding="utf-8") as fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                rows = o.get("rows") or []
                for r in rows[1:]:
                    try:
                        c, pc = float(r[4]), float(r[5])
                    except (TypeError, ValueError, IndexError):
                        continue
                    if pc <= 0 or abs(c / pc - 1) > 0.45:  # 除权守卫
                        continue
                    chg[r[0]].append((c / pc - 1) * 100)

    dates = sorted(d for d in chg if d in idx)
    rows = []
    for d in dates:
        v = sorted(chg[d])
        n = len(v)
        if n < 800:
            continue
        med = v[n // 2]
        i = dates.index(d)
        if i == 0:
            continue
        prev = idx[dates[i - 1]]
        ir = (idx[d] / prev - 1) * 100
        rows.append({"date": d, "gap": ir - med, "ew": sum(v) / n, "n": n})

    # 之后 N 日的等权收益（用 ew 的滚动和）
    ew = {r["date"]: r["ew"] for r in rows}
    seq = [r["date"] for r in rows]
    for h in (1, 3, 5, 10):
        acc = []
        for j, d in enumerate(seq):
            if j + h >= len(seq):
                acc.append(None)
                continue
            acc.append(sum(ew[seq[k]] for k in range(j + 1, j + 1 + h)))
        for r, a in zip(rows, acc):
            r[f"f{h}"] = a

    def stat(xs: list[float]):
        xs = [x for x in xs if x is not None]
        n = len(xs)
        if n < 5:
            return 0.0, 0.0, 0.0, n
        m = sum(xs) / n
        sd = math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1)) or 1e-9
        return m, m / (sd / math.sqrt(n)), sd, n

    print(f"样本 {len(rows)} 个交易日（{seq[0]} ~ {seq[-1]}）")
    base = {h: stat([r[f"f{h}"] for r in rows])[0] for h in (1, 3, 5, 10)}
    print("基准（全样本等权）: " + " ".join(f"{h}日 {base[h]:+.2f}%" for h in (1, 3, 5, 10)))

    # 分档
    gaps = sorted(r["gap"] for r in rows)
    cuts = [gaps[int(len(gaps) * q)] for q in (0.2, 0.4, 0.6, 0.8)]
    buckets: list[list[dict]] = [[] for _ in range(5)]
    for r in rows:
        k = sum(1 for c in cuts if r["gap"] > c)
        buckets[k].append(r)
    print("\n护盘裂口分档（越大=指数越强于个股）")
    print(f"{'档':<14}{'n':>5}{'裂口均值':>10}{'次日':>9}{'3日':>9}{'5日':>9}{'10日':>9}")
    labels = ["最小20%", "20-40%", "40-60%", "60-80%", "最大20%"]
    for lab, b in zip(labels, buckets):
        if not b:
            continue
        g = sum(x["gap"] for x in b) / len(b)
        cells = []
        for h in (1, 3, 5, 10):
            m, t, _, _ = stat([x[f"f{h}"] for x in b])
            cells.append(f"{m:+.2f}({t:+.1f})")
        print(f"{lab:<12}{len(b):>6}{g:>+9.2f}{cells[0]:>11}{cells[1]:>10}{cells[2]:>10}{cells[3]:>10}")

    # 最近 10 天
    print("\n最近 10 个交易日")
    for r in rows[-10:]:
        print(f"  {r['date']}  裂口 {r['gap']:+5.2f}pp   等权 {r['ew']:+5.2f}%")

    (HERE / "out" / "gap_study.json").write_text(
        json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
