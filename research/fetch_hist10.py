# -*- coding: utf-8 -*-
"""抓全市场 ~11 年（2015-01-01 起）未复权日线 -> data/hist10/shard_*.jsonl

腾讯接口单次最多 1500 根，所以每只票抓两段再合并：
    W1: 2015-01-01 .. 2019-12-31   (count 1500)
    W2: 2020-01-01 .. 2030-01-01   (count 1500，实际到今天)
行格式与 data/hist 一致：[date, open, high, low, close, preclose, amount_yuan]
preclose 用合并后的前一根收盘价推（除权跳空保留原样，回测脚本自己做复权修正）。

用法：python fetch_hist10.py            # 默认只要沪深主板（回测口径）
      python fetch_hist10.py --all      # 全池 5224 只
"""
import json
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
OUTDIR = os.path.join(HERE, "data", "hist10")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
      "Referer": "https://gu.qq.com/"}
BASE = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
        "?param={code},day,{start},{end},{count},")
WINDOWS = (("2015-01-01", "2019-12-31", 1500),
           ("2020-01-01", "2030-01-01", 1500))
lock = threading.Lock()
done = {"ok": 0, "fail": 0, "rows": 0}


def one_window(code, start, end, count):
    url = BASE.format(code=code, start=start, end=end, count=count)
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            raw = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
            d = json.loads(raw)
            data = (d.get("data") or {})
            node = data.get(code) if isinstance(data, dict) else None
            if not isinstance(node, dict):
                return []
            rows = node.get("day") or node.get("qfqday") or []
            return rows
        except Exception:
            if attempt == 2:
                return []
            time.sleep(0.6 + attempt)


def fetch(code):
    merged = {}
    for start, end, cnt in WINDOWS:
        for r in one_window(code, start, end, cnt):
            if len(r) < 6:
                continue
            try:
                date, o, c, h, l, v = r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
            except Exception:
                continue
            if c <= 0 or h <= 0 or l <= 0:
                continue
            merged[date] = (o, c, h, l, v)
    if not merged:
        with lock:
            done["fail"] += 1
        return code, []
    out, prev = [], None
    for date in sorted(merged):
        o, c, h, l, v = merged[date]
        pc = prev if prev else o
        amt = round(v * 100 * c, 2)
        out.append([date, round(o, 3), round(h, 3), round(l, 3), round(c, 3), round(pc, 3), amt])
        prev = c
    with lock:
        done["ok"] += 1
        done["rows"] += len(out)
    return code, out


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    pool = json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))
    all_mode = "--all" in sys.argv
    if all_mode:
        codes = [p["code"] for p in pool]
    else:
        codes = [p["code"] for p in pool
                 if p["code"].startswith(("sh.60", "sz.00")) and "ST" not in (p.get("name") or "").upper()
                 and "退" not in (p.get("name") or "")]
    codes = [c.replace(".", "") for c in codes]
    print(f"待抓 {len(codes)} 只（{'全池' if all_mode else '沪深主板非ST'}）", flush=True)
    t0 = time.time()
    files = [open(os.path.join(OUTDIR, f"shard_{i}.jsonl"), "w", encoding="utf-8") for i in range(8)]
    n = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        for code, rows in ex.map(fetch, codes):
            if rows:
                files[n % 8].write(json.dumps({"code": code, "rows": rows}, ensure_ascii=False) + "\n")
            n += 1
            if n % 300 == 0:
                print(f"  {n}/{len(codes)} ok={done['ok']} fail={done['fail']} "
                      f"rows={done['rows']:,} {time.time()-t0:.0f}s", flush=True)
    for f in files:
        f.close()
    size = sum(os.path.getsize(os.path.join(OUTDIR, f)) for f in os.listdir(OUTDIR)) / 1e6
    print(f"完成：ok={done['ok']} fail={done['fail']} rows={done['rows']:,} "
          f"用时 {time.time()-t0:.0f}s 体积 {size:.0f}MB -> {OUTDIR}", flush=True)


if __name__ == "__main__":
    main()
