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


EM_SECID = {  # 腾讯偶发 501，全部用东财兜底（沪 1.xxxxxx / 深 0.xxxxxx / 北证 0.899050）
    "sh000001": "1.000001", "sz399001": "0.399001", "sz399006": "0.399006",
    "sh000688": "1.000688", "sh000300": "1.000300", "bj899050": "0.899050",
}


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
    try:
        d = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    except Exception as exc:
        print(f"[warn] 东财兜底失败 {code}: {exc}")
        return []
    rows = ((d.get("data") or {}).get("klines") or [])
    out = []
    for r in rows:
        f = r.split(",")
        if len(f) >= 6:
            out.append([f[0], float(f[1]), float(f[2]), float(f[3]), float(f[4]), float(f[5])])
    return out


def fetch_sina_kline(code: str, days: int = 300):
    """新浪日线兜底：[date,open,close,high,low,volume]。北证50 唯一可用源。"""
    url = ("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
           f"CN_MarketData.getKLineData?symbol={code}&scale=240&ma=no&datalen={days}")
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Referer": "https://finance.sina.com.cn/",
    })
    try:
        raw = json.loads(urllib.request.urlopen(req, timeout=15).read().decode("utf-8"))
    except Exception as exc:
        print(f"[warn] 新浪兜底失败 {code}: {exc}")
        return []
    out = []
    for r in raw or []:
        try:
            out.append([r["day"], float(r["open"]), float(r["close"]),
                        float(r["high"]), float(r["low"]), float(r["volume"])])
        except Exception:
            continue
    return out


def fetch_index_daily(days: int = 300, upto: str = "") -> dict:
    """腾讯日线，缓存到 out/index_daily.json；只补缺失/未更新到 upto 的标的。"""
    cache_path = os.path.join(OUT, "index_daily.json")
    cache = {}
    if os.path.exists(cache_path):
        cache = json.load(open(cache_path, encoding="utf-8"))
    changed = False
    for code, name in IDX:
        rows = (cache.get(code) or {}).get("rows") or []
        fresh = bool(upto) and len(rows) >= 60 and rows[-1][0] >= upto
        if code in cache and len(rows) >= days and (not upto or fresh):
            continue
        url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
               f"param={code},day,,,{days},qfq")
        try:
            _req = urllib.request.Request(url, headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Referer": "https://gu.qq.com/",
            })
            raw = json.load(urllib.request.urlopen(_req, timeout=20))
            node = raw["data"][code]
            rows = node.get("qfqday") or node.get("day") or []
        except Exception as exc:  # 网络抖动就沿用旧缓存
            try:
                rows = fetch_em_kline(code, days)
            except Exception:
                rows = []
            if not rows:
                rows = fetch_sina_kline(code, days)
                if rows:
                    print(f"[info] {name} 用新浪补 {len(rows)} 根")
            if not rows:
                print(f"[warn] {name} 拉取失败：{exc}")
                continue
            print(f"[info] {name} 用东财补 {len(rows)} 根")
        else:
            if len(rows) < 60:
                got = len(rows)
                alt = fetch_em_kline(code, days) or fetch_sina_kline(code, days)
                if alt:
                    rows = alt
                    print(f"[info] {name} 腾讯仅 {got} 根，改用兜底源 {len(alt)} 根")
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


def _pool_industry() -> dict:
    """代码 → 行业全称（带门类代码，如 C26化学原料和化学制品制造业），来自 _pool.json。"""
    idx = {}
    try:
        pool = json.load(open(os.path.join(ROOT, "_pool.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return idx
    for p in pool:
        code = str(p.get("code") or "")
        ind = (p.get("industry") or "").strip()
        if not code or not ind:
            continue
        idx[code] = ind
        if "." in code:
            num, mkt = code.rsplit(".", 1)
            m = mkt.lower()
            if m in ("sh", "sz", "bj"):
                idx[f"{m}{num}"] = ind
                idx[f"{num}.{mkt.upper()}"] = ind
    return idx


def sector_stocks(dates, cards) -> dict:
    """当日主线行业的涨停股名单：{date: {行业代码: [{code, name}]}}。

    行业取 _pool.json（与复盘原文「主线」口径一致）；涨停按交易所限价判定（exact.classify，
    收盘价封住涨停价）。只保留复盘原文主线列出的行业，个股按 6 位代码升序。
    """
    sys.path.insert(0, ROOT)
    import exact
    pool = _pool_industry()
    out = {}
    for d in dates:
        m = re.search(r"主线\s*([^\n]+)", cards.get(d) or "")
        if not m:
            continue
        codes = []
        for label, _n in re.findall(r"([^()]+?)\((\d+)\s*只\)", m.group(1)):
            cm = re.match(r"^[、,，\s]*([A-Z]\d{2})", label)
            if cm:
                codes.append(cm.group(1))
        codes = list(dict.fromkeys(codes))[:3]
        if not codes:
            continue
        try:
            snap = json.load(open(os.path.join(SNAP, f"{d}.json"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        groups = {}
        for key, b in (snap.get("rows") or {}).items():
            if b.get("open") is None or not b.get("preclose"):
                continue
            name = b.get("name") or ""
            ok, _, _ = exact.classify(key, name, b["close"], b["high"], b["preclose"], b)
            if not ok:
                continue
            ind = pool.get(key) or pool.get(key.replace(".", "")) or ""
            cm = re.match(r"^([A-Z]\d{2})", ind)
            if not cm or cm.group(1) not in codes:
                continue
            num = key.rsplit(".", 1)[-1]
            groups.setdefault(cm.group(1), []).append({"code": num, "name": name})
        for k in groups:
            groups[k].sort(key=lambda x: x["code"])
        out[d] = {c: groups.get(c, []) for c in codes}
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--dest", default=None, help="输出 webdata.json 路径")
    args = ap.parse_args()

    date = args.date or latest_snap_date()
    t0 = time.time()
    charts = json.load(open(os.path.join(OUT, "charts.json"), encoding="utf-8"))
    idx_cache = fetch_index_daily(upto=date)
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
    data["sectorStocks"] = sector_stocks(data["dates"], data["cards"])
    dest = ap.parse_args().dest or os.path.join(OUT, "webdata.json")
    json.dump(data, open(dest, "w", encoding="utf-8"), ensure_ascii=False)
    size = os.path.getsize(dest)
    print(f"[ok] {dest}  {size / 1024:.1f} KB  asof={date}  {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
