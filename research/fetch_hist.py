# -*- coding: utf-8 -*-
"""抓全市场 2024-01-01 ~ 2026-11-14 未复权日线，存 data/hist/shard_*.jsonl

行格式（紧凑 7 列）：[date, open, high, low, close, preclose, amount_yuan]
腾讯接口 day 行：[date, open, close, high, low, volume(手)]
"""
import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
OUTDIR = os.path.join(HERE, "data", "hist")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
      "Referer": "https://gu.qq.com/"}
URL = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
       "?param={code},day,2024-01-01,2026-11-14,900,")
lock = threading.Lock()
done = {"ok": 0, "fail": 0, "rows": 0}


def fetch(code):
    for attempt in range(3):
        try:
            req = urllib.request.Request(URL.format(code=code), headers=UA)
            raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", "ignore")
            d = json.loads(raw)
            data = (d.get("data") or {}).get(code) or {}
            rows = data.get("day") or []
            out = []
            prev_close = None
            for r in rows:
                if len(r) < 6:
                    continue
                date, o, c, h, l, v = r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])
                if c <= 0 or h <= 0 or l <= 0:
                    continue
                pc = prev_close if prev_close else o
                pc = round(pc, 3)
                amt = round(v * 100 * c, 2)          # 手→股，再乘价
                out.append([date, round(o, 3), round(h, 3), round(l, 3), round(c, 3), pc, amt])
                prev_close = c
            with lock:
                if out:
                    done["ok"] += 1
                    done["rows"] += len(out)
                else:
                    done["fail"] += 1
            return code, out
        except Exception as e:
            if attempt == 2:
                with lock:
                    done["fail"] += 1
                return code, []
            time.sleep(0.5 + attempt)
    return code, []


def main():
    os.makedirs(OUTDIR, exist_ok=True)
    pool = json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))
    codes = [p["code"].replace(".", "") for p in pool]  # 腾讯要 sh600000，不能带点
    print(f"待抓 {len(codes)} 只", flush=True)
    t0 = time.time()
    files = [open(os.path.join(OUTDIR, f"shard_{i}.jsonl"), "w", encoding="utf-8") for i in range(8)]
    n = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        for code, rows in ex.map(fetch, codes):
            if rows:
                files[n % 8].write(json.dumps({"code": code, "rows": rows}, ensure_ascii=False) + "\n")
            n += 1
            if n % 500 == 0:
                print(f"  {n}/{len(codes)} ok={done['ok']} fail={done['fail']} "
                      f"rows={done['rows']} {time.time()-t0:.0f}s", flush=True)
    for f in files:
        f.close()
    print(f"完成：ok={done['ok']} fail={done['fail']} rows={done['rows']} 用时 {time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
