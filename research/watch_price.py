#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""盯盘：某只票价格首次触及目标价时，推一条微信并退出。

用法:
    python watch_price.py sh600522 22.40
    python watch_price.py sh600522 22.40 --interval 10 --deadline 15:00

退出码:
    0 = 触发了，已推送
    4 = 到收盘时间仍未触发
    1 = 推送失败（已重试）
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = r"D:\新建文件夹\wx"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}


def quote(code: str):
    url = "https://qt.gtimg.cn/q=" + code.replace(".", "")
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10).read()
    parts = raw.decode("gbk", "replace").split("=")[1].strip('";\n').split("~")
    if len(parts) < 50 or not parts[3]:
        raise ValueError("行情为空: " + str(parts[:5]))
    return {
        "name": parts[1],
        "price": float(parts[3]),
        "preclose": float(parts[4]),
        "open": float(parts[5]),
        "high": float(parts[33]),
        "low": float(parts[34]),
        "amount_wan": float(parts[37] or 0),
        "turnover": parts[38],
        "chg": parts[32],
        "ts": parts[30],
    }


def push(text: str) -> bool:
    for i in range(1, 4):
        r = subprocess.run([sys.executable, "im_push.py", "--text", text],
                           cwd=HERE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        out = (r.stdout or "") + (r.stderr or "")
        print(f"[push] attempt {i} exit={r.returncode} " + out.strip().replace("\n", " "))
        if r.returncode == 0:
            return True
        time.sleep(15)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("target", type=float)
    ap.add_argument("--interval", type=float, default=15)
    ap.add_argument("--deadline", default="15:00", help="HH:MM，到点仍未触发就退出")
    a = ap.parse_args()

    now = datetime.now()
    hh, mm = (int(x) for x in a.deadline.split(":"))
    end = now.replace(hour=hh, minute=mm, second=30, microsecond=0)
    if end < now:
        end = now + timedelta(minutes=5)

    seen_high = 0.0
    last_err = ""
    n = 0
    while True:
        n += 1
        try:
            q = quote(a.code)
            seen_high = max(seen_high, q["high"])
            print(f"[{datetime.now():%H:%M:%S}] {q['name']} {q['price']:.2f} ({q['chg']}%) "
                  f"高 {q['high']:.2f} → 目标 {a.target:.2f}", flush=True)
            if q["price"] >= a.target - 1e-9:
                text = (
                    f"【{a.code[-6:]} {q['name']}】触价提醒 {datetime.now():%H:%M}\n"
                    f"现价 {q['price']:.2f}（{q['chg']}%）｜已到 {a.target:.2f}\n"
                    f"今开 {q['open']:.2f}｜最高 {q['high']:.2f}｜最低 {q['low']:.2f}\n"
                    f"昨收 {q['preclose']:.2f}｜成交额 {q['amount_wan']/1e4:.2f} 亿｜换手 {q['turnover']}%"
                )
                print("[text]\n" + text, flush=True)
                ok = push(text)
                print("[result] " + ("已推送" if ok else "推送失败"), flush=True)
                return 0 if ok else 1
        except Exception as e:  # 网络抖动，继续盯
            last_err = f"{type(e).__name__}: {e}"
            print(f"[{datetime.now():%H:%M:%S}] 取价失败（{n}）{last_err}", flush=True)

        if datetime.now() >= end:
            text = (
                f"【{a.code[-6:]}】{a.target:.2f} 未触及\n"
                f"今日最高 {seen_high:.2f}，收盘前没到 {a.target:.2f}。"
            )
            print("[text]\n" + text, flush=True)
            print("[result] 到点未触发", flush=True)
            return 4
        time.sleep(a.interval)


if __name__ == "__main__":
    sys.exit(main())
