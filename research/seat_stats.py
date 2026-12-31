"""紫阳东路席位的交易行为统计：到底是在赚钱，还是在砸盘。

用法：python seat_stats.py [营业部全名关键字]
"""
from __future__ import annotations

import glob
import json
import statistics as st
import sys
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SEAT = "国泰海通证券股份有限公司武汉紫阳东路证券营业部"
API = "https://datacenter-web.eastmoney.com/api/data/v1/get"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}


def dc(report: str, filt: str, size: int = 1000):
    q = {
        "reportName": report,
        "columns": "ALL",
        "pageSize": size,
        "pageNumber": 1,
        "source": "WEB",
        "client": "WEB",
        "filter": filt,
        "sortColumns": "TRADE_DATE",
        "sortTypes": "-1",
    }
    url = API + "?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def parse_code(c: str) -> str:
    c = c.strip()
    if "." in c:
        return c.replace(".", "").lower()
    return ("sh" if c[0] == "6" else "bj" if c[0] in "48" else "sz") + c


def load_prices() -> dict[str, list[tuple[str, float, float, float, float]]]:
    """code -> [(date, open, high, low, close)]"""
    bars: dict[str, list] = defaultdict(list)
    for f in sorted(glob.glob("data/hist/shard_*.jsonl")):
        for line in open(f, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            o = json.loads(line)
            code = o["code"].replace(".", "").lower()
            for r in o["rows"]:
                bars[code].append((r[0], r[1], r[2], r[3], r[4], r[5]))
    for f in sorted(Path("data/snap").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for code, v in (d.get("rows") or {}).items():
            c = code.replace(".", "").lower()
            if v.get("open") is None:
                continue
            bars[c].append((d["date"], v["open"], v["high"], v["low"], v["close"], v["preclose"]))
    out = {}
    for c, rows in bars.items():
        seen = {}
        for r in rows:
            seen[r[0]] = r
        out[c] = [seen[k] for k in sorted(seen)]
    return out


def fwd(series: dict, code: str, date: str, n: int):
    """date 当天为 0，返回第 n 个交易日收盘相对 date 收盘的收益。"""
    rows = series.get(code)
    if not rows:
        return None
    idx = next((i for i, r in enumerate(rows) if r[0] == date), None)
    if idx is None or idx + n >= len(rows):
        return None
    c0, c1 = rows[idx][4], rows[idx + n][4]
    if not c0:
        return None
    return c1 / c0 - 1


def next_intraday(series: dict, code: str, date: str):
    """次日 开盘->收盘 的收益（判断是不是高开被砸）。"""
    rows = series.get(code)
    if not rows:
        return None
    idx = next((i for i, r in enumerate(rows) if r[0] == date), None)
    if idx is None or idx + 1 >= len(rows):
        return None
    _, o1, _, _, c1, _ = rows[idx + 1]
    if not o1:
        return None
    return c1 / o1 - 1


def stat(xs: list[float]):
    if not xs:
        return None
    m = sum(xs) / len(xs)
    win = sum(1 for x in xs if x > 0) / len(xs)
    sd = st.stdev(xs) if len(xs) > 1 else 0.0
    t = m / (sd / len(xs) ** 0.5) if sd else 0.0
    return m, st.median(xs), win, t, len(xs)


def show(label: str, xs: list[float]):
    s = stat(xs)
    if not s:
        print(f"  {label:<16} 无样本")
        return
    m, med, win, t, n = s
    print(f"  {label:<16} 均值 {m*100:+.2f}%  中位 {med*100:+.2f}%  胜率 {win*100:.0f}%  t={t:.2f}  n={n}")


def main():
    series = load_prices()
    print(f"价格库 {len(series)} 只")

    res = {}
    for kind, rep, field in (("买", "RPT_BILLBOARD_DAILYDETAILSBUY", "BUY"),
                             ("卖", "RPT_BILLBOARD_DAILYDETAILSSELL", "SELL")):
        r = dc(rep, f'(OPERATEDEPT_NAME="{SEAT}")', 1000)
        rows = (r.get("result") or {}).get("data") or []
        seen = {}
        for x in rows:
            key = (x["TRADE_DATE"][:10], x["SECURITY_CODE"])
            if key not in seen or (x.get(field) or 0) > (seen[key].get(field) or 0):
                seen[key] = x
        res[kind] = sorted(seen.values(), key=lambda x: x["TRADE_DATE"], reverse=True)
        print(f"\n=== 上榜{kind}入 {len(res[kind])} 次（{res[kind][-1]['TRADE_DATE'][:10]} ~ {res[kind][0]['TRADE_DATE'][:10]}）")

        r1, r3, r5, r0, ni = [], [], [], [], []
        for x in res[kind]:
            code = parse_code(x["SECURITY_CODE"])
            d = x["TRADE_DATE"][:10]
            r0.append((x.get("CHANGE_RATE") or 0) / 100)
            for n, bucket in ((1, r1), (3, r3), (5, r5)):
                v = fwd(series, code, d, n)
                if v is not None:
                    bucket.append(v)
            v = next_intraday(series, code, d)
            if v is not None:
                ni.append(v)
        show("当日涨跌", r0)
        show("次日开盘→收盘", ni)
        show("T+1 收盘收益", r1)
        show("T+3 收盘收益", r3)
        show("T+5 收盘收益", r5)

        # 次日高开幅度（买日之后的开盘跳空）
        gaps = []
        for x in res[kind]:
            code = parse_code(x["SECURITY_CODE"])
            rows = series.get(code)
            d = x["TRADE_DATE"][:10]
            if not rows:
                continue
            idx = next((i for i, r in enumerate(rows) if r[0] == d), None)
            if idx is None or idx + 1 >= len(rows):
                continue
            c0, o1 = rows[idx][4], rows[idx + 1][1]
            if c0 and o1:
                gaps.append(o1 / c0 - 1)
        show("次日开盘跳空", gaps)

    # 最近 12 笔明细
    print("\n=== 最近 12 次买入后的走势")
    for x in res["买"][:12]:
        code = parse_code(x["SECURITY_CODE"])
        d = x["TRADE_DATE"][:10]
        v1, v3 = fwd(series, code, d, 1), fwd(series, code, d, 3)
        print(f"{d} {x['SECURITY_CODE']} 当日{(x.get('CHANGE_RATE') or 0):+.2f}% "
              f"T+1 {v1*100:+.2f}%" if v1 is not None else f"{d} {x['SECURITY_CODE']} 无后续", end="")
        print(f"  T+3 {v3*100:+.2f}%" if v3 is not None else "")

    # 基准：全市场等权次日
    panel = json.loads(Path("data/market_panel.json").read_text(encoding="utf-8"))
    ew = [p["ew"] for p in panel if p.get("ew") is not None]
    print("\n=== 基准")
    show("全市场等权次日", ew)


if __name__ == "__main__":
    main()
