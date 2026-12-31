#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""开盘后 10 分钟按「卖一价」卖出某只手动持仓（用户 2026-11-19 定的冰山规则）。

规则：
  1) 等开盘 10 分钟（默认 09:40）
  2) 取当时行情：今开 vs 昨收
     - 高开（今开 > 昨收）→ 按卖一价（ask1）卖出整笔
     - 没高开          → 不卖，继续持有（由 paper.py 的持满 N 日兜底）
  3) 打印 [text] / [result]，并推微信

用法:
    python sell_0940.py sz000530
    python sell_0940.py sz000530 --at 09:40 --dry   # 只看不下单
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = r"D:\新建文件夹\wx"
sys.path.insert(0, HERE)
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}


def quote(code8: str) -> dict:
    url = "https://qt.gtimg.cn/q=" + code8.replace(".", "")
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10).read()
    f = raw.decode("gbk", "replace").split("=")[1].strip('";\n').split("~")
    g = lambda i, d=0.0: float(f[i]) if len(f) > i and f[i] not in ("", "-") else d  # noqa: E731
    return dict(name=f[1], price=g(3), preclose=g(4), open=g(5),
                ask1=g(19), ask1_qty=g(20), bid1=g(9),
                high=g(33), low=g(34), chg=f[32], turnover=f[38] if len(f) > 38 else "")


def push(text: str) -> bool:
    for i in range(1, 4):
        r = subprocess.run([sys.executable, "im_push.py", "--text", text],
                           cwd=HERE, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        out = ((r.stdout or "") + (r.stderr or "")).strip().replace("\n", " ")
        print(f"[push] attempt {i} exit={r.returncode} {out}")
        if r.returncode == 0:
            return True
        time.sleep(15)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--at", default="09:40")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()

    hh, mm = (int(x) for x in a.at.split(":"))
    target = datetime.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
    wait = (target - datetime.now()).total_seconds()
    if wait > 0:
        print(f"[wait] 等到 {a.at}（{wait/60:.1f} 分钟后）", flush=True)
        time.sleep(wait)

    import paper

    code8 = a.code.replace(".", "")
    code = code8[:2] + "." + code8[2:] if code8[:2] in ("sh", "sz") else a.code
    q = quote(code8)
    high_open = q["open"] > q["preclose"] + 1e-9
    print(f"[{datetime.now():%H:%M:%S}] {q['name']} 现价 {q['price']:.2f}({q['chg']}%) "
          f"开 {q['open']:.2f} 昨收 {q['preclose']:.2f} 卖一 {q['ask1']:.2f} → "
          f"{'高开' if high_open else '没高开'}", flush=True)

    if not high_open:
        text = (f"【{code8[2:]} {q['name']}】{a.at} 检查：**没高开**，不卖\n"
                f"今开 {q['open']:.2f}｜昨收 {q['preclose']:.2f}｜现价 {q['price']:.2f}({q['chg']}%)\n"
                f"规则是「高开才卖」，所以继续持有，按最长持有日兜底。")
        print("[text]\n" + text)
        print("[result] 持有")
        if not a.dry:
            push(text)
        return 0

    px = q["ask1"] if q["ask1"] > 0 else q["price"]
    if a.dry:
        print(f"[dry] 会按 {px:.2f} 卖出 {code}")
        return 0

    info, err = paper.sell_manual(code, px=px, why=f"高开 10 分钟后按卖一价卖出（{a.at}）")
    if not info:
        text = f"【{code8[2:]}】{a.at} 卖出失败：{err}"
        print("[text]\n" + text)
        print("[result] 失败")
        push(text)
        return 1

    text = (f"【{code8[2:]} {q['name']}】{a.at} 高开，按卖一价卖出\n"
            f"卖出 {info['qty']} 股 @{info['px']:.2f}｜盈亏 {info['pnl']:+.2f} 元\n"
            f"今开 {q['open']:.2f}（昨收 {q['preclose']:.2f}，高开 {(q['open']/q['preclose']-1)*100:+.2f}%）"
            f"｜现价 {q['price']:.2f}｜卖一 {q['ask1']:.2f}")
    print("[text]\n" + text)
    print(f"[result] 已卖出，盈亏 {info['pnl']:+.2f}")
    push(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
