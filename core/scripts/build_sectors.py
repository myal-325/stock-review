#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""build_sectors.py —— 行业板块涨跌榜（腾讯口径，替代已不可用的新浪行业接口）。

用法：
    python tools/build_sectors.py [--out D:\\code\\stock-review\\data\\sectors.json]
                                  [--date 2026-12-11]

数据源：
    https://proxy.finance.qq.com/ifzqgtimg/appstock/app/mktHs/rank
        ?l=50&p=<页码>&t=01/averatio&v=list_data
    返回 data: [{bd_name, bd_code, bd_zxj(指数), bd_zd(涨跌点), bd_zdf(当日%),
                bd_zdf5(5日%), bd_zdf20(20日%), nzg_*(领涨股)}]

输出（与前端 app.js sectorsData 兼容）：
    {fetched_at, close_date, src, n,
     idx:{code:"sh000300", chg5, chg20},
     top:[{code,name,chg,chg5,chg20,ex5,ex20,leader,leader_name,leader_chg}],
     bottom:[...]}
    ex5/ex20 = 相对沪深300 同期涨幅的超额（pp）。
"""
import argparse
import io
import json
import os
import sys
import time
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
API = ("https://proxy.finance.qq.com/ifzqgtimg/appstock/app/mktHs/rank"
       "?l=50&p={p}&t=01/averatio&v=list_data")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def fetch_page(p: int, retry: int = 3):
    url = API.format(p=p)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://gu.qq.com/"})
    last = None
    for i in range(retry):
        try:
            raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8")
            js = json.loads(raw)
            if js.get("code") == 0:
                return js.get("data") or []
            last = "code=%s msg=%s" % (js.get("code"), js.get("msg"))
        except Exception as exc:
            last = str(exc)
        time.sleep(0.8 * (i + 1))
    print("[warn] 第 %s 页失败：%s" % (p, last))
    return []


def close_date() -> str:
    snap = os.path.join(ROOT, "data", "snap")
    if os.path.isdir(snap):
        ds = sorted(f[:-5] for f in os.listdir(snap) if f.endswith(".json"))
        if ds:
            return ds[-1]
    return time.strftime("%Y-%m-%d")


def index_ret(code: str = "sh000300", n: int = 5):
    """从 out/index_daily.json 取指数 n 日涨幅（%）。"""
    p = os.path.join(ROOT, "out", "index_daily.json")
    try:
        js = json.load(io.open(p, encoding="utf-8"))
        rows = (js.get(code) or {}).get("rows") or []
        closes = [float(r[2]) for r in rows if len(r) > 2]
        if len(closes) < n + 1:
            return None
        return round((closes[-1] / closes[-1 - n] - 1) * 100, 2)
    except Exception:
        return None


def _f(r, key):
    try:
        return round(float(r.get(key)), 2)
    except Exception:
        return None


def build(out: str, date: str = "") -> dict:
    rows, seen = [], set()
    for p in range(1, 5):
        page = fetch_page(p)
        if not page:
            break
        for r in page:
            code = r.get("bd_code") or ""
            if not code or code in seen:
                continue
            seen.add(code)
            try:
                chg = float(r.get("bd_zdf"))
            except Exception:
                continue
            rows.append({
                "code": code,
                "name": (r.get("bd_name") or "").strip(),
                "chg": round(chg, 2),
                "chg5": _f(r, "bd_zdf5"),
                "chg20": _f(r, "bd_zdf20"),
                "idx": r.get("bd_zxj"),
                "leader": r.get("nzg_code") or "",
                "leader_name": (r.get("nzg_name") or "").strip(),
                "leader_chg": r.get("nzg_zdf"),
            })
        if len(page) < 50:
            break

    if not rows:
        raise SystemExit("腾讯行业板块接口无数据")

    i5, i20 = index_ret("sh000300", 5), index_ret("sh000300", 20)
    for x in rows:
        x["ex5"] = round(x["chg5"] - i5, 2) if (x.get("chg5") is not None and i5 is not None) else None
        x["ex20"] = round(x["chg20"] - i20, 2) if (x.get("chg20") is not None and i20 is not None) else None

    rows.sort(key=lambda x: x["chg"], reverse=True)
    data = {
        "fetched_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "close_date": date or close_date(),
        "src": "tencent",
        "n": len(rows),
        "idx": {"code": "sh000300", "chg5": i5, "chg20": i20},
        "top": rows[:12],
        "bottom": sorted(rows, key=lambda x: x["chg"])[:12],
    }
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with io.open(out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    return data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join("D:\\code\\stock-review\\data", "sectors.json"))
    ap.add_argument("--date", default="")
    a = ap.parse_args()
    d = build(a.out, a.date)
    print("[ok] %s  %s 个行业  asof=%s  src=%s" % (a.out, d["n"], d["close_date"], d["src"]))
    print("  涨：" + "、".join("%s%+.2f%%" % (x["name"], x["chg"]) for x in d["top"][:6]))
    print("  跌：" + "、".join("%s%+.2f%%" % (x["name"], x["chg"]) for x in d["bottom"][:6]))
    print("  沪深300：5日 %s%%  20日 %s%%" % (d["idx"]["chg5"], d["idx"]["chg20"]))


if __name__ == "__main__":
    main()
