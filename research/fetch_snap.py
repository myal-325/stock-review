"""全市场当日快照抓取（腾讯 qt.gtimg.cn），一次拿齐收盘价/昨收/开高低/换手/涨停价/跌停价。

用法：
  python fetch_snap.py            # 抓一次并保存到 data/snap/YYYY-MM-DD.json
  python fetch_snap.py --show 5   # 顺便打印前 N 条

字段索引（2026-11 实测，88 个字段）：
  1 名称 2 代码 3 收盘 4 昨收 5 今开 30 时间 32 涨跌幅% 33 最高 34 最低
  36 成交量(手) 37 成交额(万) 38 换手% 44 流通市值(亿) 47 涨停价 48 跌停价
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
HERE = os.path.dirname(os.path.abspath(__file__))
SNAPDIR = os.path.join(HERE, "data", "snap")
BATCH = 60
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
      "Referer": "https://gu.qq.com/"}


def load_pool():
    # 优先用仓库内的 _pool.json（云上没原始项目目录），回退到原项目路径
    local = os.path.join(HERE, "_pool.json")
    path = local if os.path.exists(local) else os.path.join(PROJ, "_pool.json")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _fetch_batch(codes, tries=3):
    # 腾讯接口要 sh600000 这种形式，不带点
    q = ",".join(c.replace(".", "") for c in codes)
    url = "https://qt.gtimg.cn/q=" + q
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.read().decode("gbk", "replace")
        except Exception as exc:          # 网络抖动就重试
            last = exc
            time.sleep(0.4 * (i + 1))
    print(f"[warn] batch failed after {tries} tries: {codes[0]}.. ({last})", file=sys.stderr)
    return ""


def parse_block(text, out):
    for line in text.split(";"):
        line = line.strip()
        if not line.startswith("v_") or '="' not in line:
            continue
        body = line.split('="', 1)[1].rstrip('"')
        f = body.split("~")
        if len(f) < 49:
            continue
        def num(i):
            try:
                return float(f[i])
            except (ValueError, IndexError):
                return None
        close, pre = num(3), num(4)
        if not close or not pre or close <= 0 or pre <= 0:
            continue
        code = ("sh." if line[2:4].lower() == "sh" else "sz." if line[2:4].lower() == "sz" else "bj.") + f[2]
        out[code] = dict(
            name=f[1], close=close, preclose=pre, open=num(5), high=num(33), low=num(34),
            volume=num(36), amount_wan=num(37), turnover=num(38) or 0.0,
            up_limit=num(47), down_limit=num(48),
            chg_pct=round((close / pre - 1) * 100, 2), ts=f[30],
        )
    return out


def grab(codes, workers=8):
    out = {}
    batches = [codes[i:i + BATCH] for i in range(0, len(codes), BATCH)]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for text in ex.map(_fetch_batch, batches):
            parse_block(text, out)
    return out


def main():
    args = sys.argv[1:]
    show = 0
    if "--show" in args:
        show = int(args[args.index("--show") + 1])

    pool = load_pool()
    codes = [p["code"] for p in pool]
    t0 = time.time()
    snap = grab(codes)
    dt = time.time() - t0
    print(f"pool={len(codes)} got={len(snap)} in {dt:.1f}s")

    ts = next(iter(snap.values()))["ts"]
    date = f"{ts[0:4]}-{ts[4:6]}-{ts[6:8]}"
    os.makedirs(SNAPDIR, exist_ok=True)
    path = os.path.join(SNAPDIR, f"{date}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(date=date, fetched_at=time.strftime("%Y-%m-%d %H:%M:%S"), rows=snap),
                  f, ensure_ascii=False)
    print(f"saved {path} ({os.path.getsize(path)/1e6:.2f} MB, date={date})")

    if show:
        for i, (c, v) in enumerate(list(snap.items())[:show]):
            print(f'  {c} {v["name"]} close={v["close"]} pre={v["preclose"]} '
                  f'chg={v["chg_pct"]}% zt={v["up_limit"]} dt={v["down_limit"]} to={v["turnover"]}')
    return 0


if __name__ == "__main__":
    sys.exit(main())
