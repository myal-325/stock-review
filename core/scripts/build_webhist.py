# 构建「按日快照」history：给复盘页切日期时用
# 来源：out/index_daily.json（六大指数日线）+ out/daily_<date>.txt（当日读数）+ data/snap/<date>.json（成交额 / 涨跌分布兜底）
# 输出：out/webhist.json = {asof, dates:[...], byDate:{date:{tiles:[6], breadth:{...}}}}
# 用法：python tools/build_webhist.py [--dest-webdata <webdata.json 路径>]
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "out")
SNAP = os.path.join(ROOT, "data", "snap")

IDX = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("bj899050", "北证50"),
    ("sz399006", "创业板指"),
    ("sh000688", "科创50"),
    ("sh000300", "沪深300"),
]

RE_UP = re.compile(r"涨\s*(\d+)\s*（[^）]*）\s*/\s*跌\s*(\d+)\s*（[^）]*）\s*/\s*平\s*(\d+)[，,]\s*中位\s*([+-][\d.]+)%[^，,]*[，,]\s*均值\s*([+-][\d.]+)%")
RE_LIMIT = re.compile(r"封板涨停\s*(\d+)[^｜]*｜\s*跌停\s*(\d+)[^｜]*｜\s*炸板\s*(\d+)[^｜]*｜\s*炸板率\s*([\d.]+)[^｜]*｜\s*晋级率\s*([\d.]+)")
RE_MAXB = re.compile(r"最高\s*(\d+)\s*板")
RE_AMT = re.compile(r"两市成交\s*([\d.]+)\s*亿")


def load_dates() -> list[str]:
    ds = sorted(f[6:-4] for f in os.listdir(OUT) if re.fullmatch(r"daily_\d{4}-\d{2}-\d{2}\.txt", f))
    return ds


def load_snap_amount(date: str) -> float | None:
    p = os.path.join(SNAP, f"{date}.json")
    if not os.path.exists(p):
        return None
    try:
        rows = (json.load(open(p, encoding="utf-8")).get("rows") or {}).values()
        wan = sum(float(x.get("amount_wan") or 0) for x in rows)
        return round(wan / 1e4) if wan else None
    except Exception:
        return None


def snap_breadth(date: str) -> dict:
    """从 data/snap/<date>.json 直接算涨跌分布（口径同 metrics.compute）。

    部分早期日卡没有「涨 / 跌 / 平，中位，均值」这一行，切到那些日期时用它补全，
    避免页面的涨跌分布和市场温度因为缺字段显示为 0。
    """
    p = os.path.join(SNAP, f"{date}.json")
    if not os.path.exists(p):
        return {}
    try:
        rows = (json.load(open(p, encoding="utf-8")).get("rows") or {}).values()
    except Exception:
        return {}
    vals = []
    for b in rows:
        try:
            close = float(b.get("close") or 0)
            pre = float(b.get("preclose") or 0)
        except (TypeError, ValueError):
            continue
        if close > 0 and pre > 0:
            vals.append(close / pre - 1.0)
    if not vals:
        return {}
    up = sum(1 for v in vals if v > 0.0001)
    down = sum(1 for v in vals if v < -0.0001)
    return {
        "up": up, "down": down, "flat": len(vals) - up - down,
        "median": round(statistics.median(vals) * 100, 2),
        "mean": round(statistics.mean(vals) * 100, 2),
    }


def tiles_for(idx_cache: dict, date: str) -> list:
    out = []
    for code, name in IDX:
        rows = (idx_cache.get(code) or {}).get("rows") or []
        pick = prev = None
        for i, r in enumerate(rows):
            if r[0] == date:
                pick, prev = r, (rows[i - 1] if i else None)
                break
        if not pick:
            out.append({"code": code, "name": name, "missing": True})
            continue
        close = float(pick[2])
        pre = float(prev[2]) if prev else None
        out.append({
            "code": code, "name": name,
            "price": round(close, 2),
            "pre": round(pre, 2) if pre else None,
            "chg": round((close / pre - 1) * 100, 2) if pre else None,
            "pt": round(close - pre, 2) if pre else None,
        })
    return out


def breadth_from_card(text: str, date: str) -> dict:
    b: dict = {}
    m = RE_UP.search(text)
    if m:
        b.update(up=int(m.group(1)), down=int(m.group(2)), flat=int(m.group(3)),
                 median=float(m.group(4)), mean=float(m.group(5)))
    m = RE_LIMIT.search(text)
    if m:
        b.update(lu=int(m.group(1)), ld=int(m.group(2)), broken=int(m.group(3)),
                 fry=float(m.group(4)), promote=float(m.group(5)))
    m = RE_MAXB.search(text)
    if m:
        b["max_board"] = int(m.group(1))
    m = RE_AMT.search(text)
    if m:
        b["amount_yi"] = round(float(m.group(1)))
    amt = b.get("amount_yi") or load_snap_amount(date)
    if amt:
        b["amount_yi"] = amt
    # 卡面缺涨跌分布时用快照补全（有卡面值时保持与日卡一致）
    sb = snap_breadth(date)
    for k in ("up", "down", "flat", "median", "mean"):
        if b.get(k) is None and sb.get(k) is not None:
            b[k] = sb[k]
    # 前一日
    ds = load_dates()
    if date in ds:
        i = ds.index(date)
        if i > 0:
            b["prev_day"] = ds[i - 1]
    return b


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest-webdata", default=None, help="把 hist 合并进该 webdata.json")
    args = ap.parse_args()

    idx_path = os.path.join(OUT, "index_daily.json")
    idx_cache = json.load(open(idx_path, encoding="utf-8")) if os.path.exists(idx_path) else {}
    dates = load_dates()
    if not dates:
        raise SystemExit("out/ 下没有 daily_*.txt")

    by_date = {}
    for d in dates:
        p = os.path.join(OUT, f"daily_{d}.txt")
        text = open(p, encoding="utf-8").read()
        by_date[d] = {"tiles": tiles_for(idx_cache, d), "breadth": breadth_from_card(text, d)}
        n = len(by_date[d]["breadth"])
        print(f"[hist] {d} tiles={sum(1 for t in by_date[d]['tiles'] if not t.get('missing'))} breadth_fields={n}")

    payload = {"asof": dates[-1], "dates": dates, "byDate": by_date}
    out_path = os.path.join(OUT, "webhist.json")
    json.dump(payload, open(out_path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"[ok] {out_path} {os.path.getsize(out_path)}B dates={len(dates)}")

    if args.dest_webdata and os.path.exists(args.dest_webdata):
        wd = json.load(open(args.dest_webdata, encoding="utf-8"))
        wd["hist"] = {"asof": payload["asof"], "byDate": by_date}
        json.dump(wd, open(args.dest_webdata, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        print(f"[ok] merged hist into {args.dest_webdata} {os.path.getsize(args.dest_webdata)}B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
