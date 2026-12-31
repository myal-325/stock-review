#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""下午开盘「没起量就全卖，起量就在高点卖」（用户 2026-11-20 12:08 定的冰山规则）。

判定：
  1) 13:02 取行情：量比（腾讯 f49）与「午后 2 分钟成交量 / 上午最后 2 分钟成交量」
  2) 两个指标都不足 → 没起量 → 立刻按卖一价全卖
  3) 任一起量 → 进入高点跟踪：13:00 之后的最高价回撤 --trail（默认 1.5%）就卖；
     触及涨停价直接按涨停价卖；到 14:55 仍未触发则按卖一价清掉（当天必须走）
全程推微信，每次只推一条。

用法:
    python sell_1300.py sz000530            # 正常执行（会等到 13:00）
    python sell_1300.py sz000530 --probe    # 现在只看行情/量能，不等待不卖
    python sell_1300.py sz000530 --dry      # 判定后只打印，不真的卖
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = r"D:\新建文件夹\wx"
sys.path.insert(0, HERE)
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}

import paper  # noqa: E402


def _get(url: str) -> str:
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10).read()
    return raw.decode("gbk", "replace")


def quote(code8: str) -> dict:
    f = _get("https://qt.gtimg.cn/q=" + code8.replace(".", "")).split("=")[1].strip('";\n').split("~")
    g = lambda i, d=0.0: float(f[i]) if len(f) > i and f[i] not in ("", "-") else d  # noqa: E731
    return dict(
        name=f[1], price=g(3), preclose=g(4), open=g(5), high=g(33), low=g(34),
        ask1=g(19), bid1=g(9), vol_hand=g(36), amt_wan=g(37), turnover=f[38] if len(f) > 38 else "",
        up_limit=g(47), down_limit=g(48), liangbi=g(49), ts=f[30] if len(f) > 30 else "",
    )


def minutes(code8: str) -> list[tuple[str, float]]:
    """当天 1 分钟 K：[(HH:MM, 成交量手), ...]，取不到就返回空。"""
    url = ("https://ifzq.gtimg.cn/appstock/app/kline/mkline?param="
           + code8.replace(".", "") + ",m1,,320")
    try:
        d = json.loads(_get(url))
        node = d["data"][code8.replace(".", "")]
        rows = node.get("m1") or node.get("data") or []
    except Exception as e:  # noqa: BLE001
        print(f"[m1] 取分钟数据失败：{e}")
        return []
    today = f"{datetime.now():%Y%m%d}"
    out = []
    for r in rows:
        if len(r) < 6:
            continue
        ts = str(r[0])            # 形如 202611201302
        if not ts.startswith(today):   # 只取当天，避免混进前一日的分钟线
            continue
        try:
            hh, mm = int(ts[8:10]), int(ts[10:12])
            vol = float(r[5])
        except (ValueError, IndexError):
            continue
        out.append((f"{hh:02d}:{mm:02d}", vol))
    return out


def vol_ratio(rows: list[tuple[str, float]], minutes_n: int = 2) -> tuple[float, float, float]:
    """午后前 N 分钟量 / 上午最后 N 分钟量。"""
    pm = [v for t, v in rows if "13:00" <= t <= f"13:{minutes_n + 1:02d}"]
    am = [v for t, v in rows if f"11:{30 - minutes_n:02d}" <= t < "11:30"]
    a, b = sum(pm), sum(am)
    r = (a / b) if b > 0 else (float("inf") if a > 0 else 0.0)
    return a, b, r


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


def sell_now(code8: str, px: float, why: str, dry: bool) -> None:
    if dry:
        print(f"[dry] 会按 {px:.2f} 卖出（{why}）")
        return
    p = paper.sell_manual(code8, px=px, why=why)
    print(f"[sell] {p}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--at", default="13:02", help="判定时刻，默认 13:02")
    ap.add_argument("--probe", action="store_true", help="只看行情，不等待不卖")
    ap.add_argument("--dry", action="store_true", help="判定后不真的卖")
    ap.add_argument("--trail", type=float, default=0.015, help="高点回撤比例，默认 1.5%%")
    ap.add_argument("--vol-min", type=float, default=1.0, help="量比/量能比阈值，默认 1.0")
    ap.add_argument("--interval", type=int, default=15, help="跟踪轮询秒数，默认 15")
    ap.add_argument("--until", default="14:55", help="最晚清仓时刻，默认 14:55")
    a = ap.parse_args()
    code8 = a.code.replace(".", "")

    q = quote(code8)
    rows = minutes(code8)
    a_pm, a_am, ratio = vol_ratio(rows)
    print(f"[{'probe' if a.probe else 'quote'}] {q['name']} 现价 {q['price']:.2f}({q['price'] / q['preclose'] - 1:+.2%}) "
          f"开 {q['open']:.2f} 高 {q['high']:.2f} 昨收 {q['preclose']:.2f} 卖一 {q['ask1']:.2f} "
          f"量比 {q['liangbi']:.2f}｜午后量 {a_pm:.0f} 手/上午末 {a_am:.0f} 手 = {ratio:.2f}")
    if a.probe:
        return 0

    # 等判定时刻
    now = datetime.now()
    target = datetime.strptime(f"{now:%Y-%m-%d} {a.at}", "%Y-%m-%d %H:%M") + timedelta(seconds=5)
    if now < target:
        wait = (target - now).total_seconds()
        print(f"[wait] 等到 {target:%H:%M:%S}（{wait / 60:.1f} 分钟）")
        time.sleep(max(0.0, wait))

    q = quote(code8)
    rows = minutes(code8)
    a_pm, a_am, ratio = vol_ratio(rows)
    hot = (q["liangbi"] >= a.vol_min) or (ratio >= a.vol_min)
    up = q["up_limit"] or round(q["preclose"] * 1.1, 2)
    head = (f"【{code8[2:]} {q['name']}】下午开盘量能检查 {datetime.now():%H:%M}\n"
            f"现价 {q['price']:.2f}（{q['price'] / q['preclose'] - 1:+.2%}）｜量比 {q['liangbi']:.2f}｜"
            f"午后/上午末量能 {ratio:.2f}\n")

    if not hot:
        px = q["ask1"] or q["price"]
        text = head + f"→ **没起量**，按卖一价 {px:.2f} 全部卖出。"
        print("[decide] 没起量，直接卖")
        sell_now(code8, px, "下午开盘没起量，卖一价清仓", a.dry)
        push(text + ("（dry run）" if a.dry else ""))
        return 0

    # 起量：跟踪高点
    print(f"[monitor] 起量，开始跟踪高点（回撤 {a.trail:.1%}，涨停 {up:.2f}）")
    top = max(q["price"], q["high"] if q["high"] else q["price"])
    deadline = datetime.strptime(f"{datetime.now():%Y-%m-%d} {a.until}", "%Y-%m-%d %H:%M")
    while datetime.now() < deadline:
        time.sleep(a.interval)
        try:
            q = quote(code8)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] 取价失败 {e}")
            continue
        price = q["price"] or q["ask1"]
        top = max(top, price)
        if price >= up - 0.001:
            text = head + f"→ 起量后**触及涨停 {up:.2f}**，按涨停价全部卖出。"
            sell_now(code8, up, "起量后触及涨停，涨停价清仓", a.dry)
            push(text + ("（dry run）" if a.dry else ""))
            return 0
        if price <= top * (1 - a.trail):
            px = q["ask1"] or price
            text = (head + f"→ 起量，但已从高点 {top:.2f} 回撤到 {price:.2f}，"
                    f"按卖一价 {px:.2f} 全部卖出（高点卖出）。")
            sell_now(code8, px, "起量后高点回撤，卖一价清仓", a.dry)
            push(text + ("（dry run）" if a.dry else ""))
            return 0

    q = quote(code8)
    px = q["ask1"] or q["price"]
    text = head + f"→ 起量但一直没跌破高点回撤线，{a.until} 按卖一价 {px:.2f} 清仓。"
    sell_now(code8, px, f"起量未触发回撤，{a.until} 清仓", a.dry)
    push(text + ("（dry run）" if a.dry else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
