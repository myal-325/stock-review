# 生成 webapp 用的静态数据包 out/webdata.json（构建期跑，不在请求里跑）
# 数据来源：out/charts.json（图表序列）、data/snap/<date>.json（宽度/涨跌停）、
#           腾讯指数日线缓存 out/index_daily.json、out/daily_<date>.txt（复盘卡片原文）
"""构建 webapp 数据包。

用法：
    python tools/build_webdata.py            # 用最新快照日
    python tools/build_webdata.py --date 2026-11-27
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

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


def latest_snap_date() -> str:
    days = sorted(f[:-5] for f in os.listdir(SNAP) if f.endswith(".json"))
    if not days:
        raise SystemExit("没有快照")
    return days[-1]


EM_SECID = {"bj899050": "0.899050"}   # 腾讯对北证50 返回 501，用东财补


def fetch_em_kline(code: str, days: int = 300):
    """东财日线兜底：[date,open,close,high,low,volume]"""
    secid = EM_SECID.get(code)
    if not secid:
        return []
    url = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?" + f"secid={secid}"
           + "&fields1=f1,f2,f3&fields2=f51,f52,f53,f54,f55,f56&klt=101&fqt=1&end=20500101"
           + f"&lmt={days}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                              "Referer": "https://quote.eastmoney.com/"})
    d = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    rows = ((d.get("data") or {}).get("klines") or [])
    out = []
    for r in rows:
        f = r.split(",")
        if len(f) >= 6:
            out.append([f[0], float(f[1]), float(f[2]), float(f[3]), float(f[4]), float(f[5])])
    return out


def fetch_index_daily(days: int = 300) -> dict:
    """指数日线：腾讯为主，北证50 走东财；缓存到 out/index_daily.json。"""
    cache_path = os.path.join(OUT, "index_daily.json")
    cache = {}
    if os.path.exists(cache_path):
        cache = json.load(open(cache_path, encoding="utf-8"))
    changed = False
    for code, name in IDX:
        if code in cache and len(cache[code]["rows"]) >= min(days, 20) and code not in EM_SECID:
            continue
        rows = []
        if code in EM_SECID:
            try:
                rows = fetch_em_kline(code, days)
            except Exception as e:  # noqa: BLE001
                print(f"[warn] {name} 东财失败：{e}")
        if len(rows) < 5:
            url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
                   f"param={code},day,,,{days},qfq")
            try:
                raw = json.load(urllib.request.urlopen(url, timeout=20))
                node = raw["data"][code]
                rows = node.get("qfqday") or node.get("day") or []
            except Exception as exc:  # noqa: BLE001
                print(f"[warn] {name} 腾讯失败：{exc}")
        if len(rows) < 5:                          # 都不行就沿用旧缓存
            old = (cache.get(code) or {}).get("rows") or []
            if old:
                rows = old
        cache[code] = {"name": name, "rows": rows}
        changed = True
        print(f"[idx] {name} {len(rows)} 根，最后 {rows[-1][0] if rows else '-'}")
    if changed:
        json.dump(cache, open(cache_path, "w", encoding="utf-8"), ensure_ascii=False)
    return cache


def tiles(idx_cache: dict, date: str) -> list:
    out = []
    for code, name in IDX:
        rows = (idx_cache.get(code) or {}).get("rows") or []
        # rows: [date, open, close, high, low, volume, amount]
        pick = None
        prev = None
        for i, r in enumerate(rows):
            if r[0] == date:
                pick = r
                prev = rows[i - 1] if i else None
                break
        if not pick:
            out.append({"code": code, "name": name, "missing": True})
            continue
        close = float(pick[2])
        pre = float(prev[2]) if prev else None
        out.append({
            "code": code,
            "name": name,
            "price": round(close, 2),
            "pre": round(pre, 2) if pre else None,
            "chg": round((close / pre - 1) * 100, 2) if pre else None,
            "pt": round(close - pre, 2) if pre else None,
        })
    return out


def breadth(date: str) -> dict:
    import metrics as m
    try:
        r = m.compute(date, m.load_pool(), m.load_history(), m.load_snapshots(upto=date))
    except BaseException as exc:  # compute 内部可能 sys.exit
        print(f"[warn] 宽度计算失败：{exc}")
        return {}
    amt = None
    snap_file = os.path.join(SNAP, f"{date}.json")
    if os.path.exists(snap_file):
        rows = (json.load(open(snap_file, encoding="utf-8")).get("rows") or {}).values()
        total_wan = sum(float(x.get("amount_wan") or 0) for x in rows)
        if total_wan:
            amt = round(total_wan / 1e4)
    return {
        "up": r.get("up"), "down": r.get("down"), "flat": r.get("flat"),
        "median": r.get("median"), "mean": r.get("mean"),
        "lu": r.get("limit_up"), "ld": r.get("limit_down"), "broken": r.get("broken"),
        "promote": r.get("promote_rate"), "max_board": r.get("max_board"),
        "fry": r.get("fry_rate"),
        "amount_yi": round(amt) if amt else None,
        "prev_day": r.get("prev_day"),
    }


def cards() -> dict:
    out = {}
    for f in os.listdir(OUT):
        m = re.fullmatch(r"daily_(\d{4}-\d{2}-\d{2})\.txt", f)
        if not m:
            continue
        try:
            out[m.group(1)] = open(os.path.join(OUT, f), encoding="utf-8").read()
        except OSError:
            pass
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--dest", default=None, help="输出 webdata.json 路径")
    args = ap.parse_args()

    date = args.date or latest_snap_date()
    t0 = time.time()
    charts = json.load(open(os.path.join(OUT, "charts.json"), encoding="utf-8"))
    idx_cache = fetch_index_daily()
    data = {
        "asof": date,
        "built": time.strftime("%Y-%m-%d %H:%M:%S"),
        "tiles": tiles(idx_cache, date),
        "breadth": breadth(date),
        "charts": charts,
        "etfNames": json.load(open(os.path.join(OUT, "etf_names.json"), encoding="utf-8")),
        "etfQuarter": json.load(open(os.path.join(OUT, "etf_quarter.json"), encoding="utf-8")),
        "cards": cards(),
    }
    data["dates"] = sorted(data["cards"].keys(), reverse=True)[:30]
    if date not in data["dates"]:
        data["dates"].insert(0, date)
    dest = ap.parse_args().dest or os.path.join(OUT, "webdata.json")
    json.dump(data, open(dest, "w", encoding="utf-8"), ensure_ascii=False)
    size = os.path.getsize(dest)
    print(f"[ok] {dest}  {size / 1024:.1f} KB  asof={date}  {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
