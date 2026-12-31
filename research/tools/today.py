#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""今天几号、星期几、是不是交易日、下一张卡什么时候发。

存在的理由：2026-11-21（周六）我张口就说"今天 15:30 有日卡"，因为凭记忆算星期。
日期不能靠感觉，所以把这个判断固化成一条命令——说"今天"之前先跑它。

用法：
    python tools/today.py
    python tools/today.py 2026-11-23   # 指定日期
"""
from __future__ import annotations

import datetime as dt
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOLIDAYS = os.path.join(HERE, "data", "holidays.txt")   # 可选：每行 YYYY-MM-DD，节假日
WD = "一二三四五六日"


def is_trading_day(d: dt.date) -> bool:
    if d.weekday() >= 5:
        return False
    if os.path.exists(HOLIDAYS):
        with open(HOLIDAYS, encoding="utf-8") as f:
            if str(d) in {ln.strip() for ln in f if ln.strip()}:
                return False
    return True


def next_trading_day(d: dt.date) -> dt.date:
    x = d + dt.timedelta(days=1)
    for _ in range(30):
        if is_trading_day(x):
            return x
        x += dt.timedelta(days=1)
    return x


def describe(d: dt.date) -> list[str]:
    out = [f"{d}  周{WD[d.weekday()]}"]
    if is_trading_day(d):
        out.append("交易日 → 15:30 日卡会出（若 fetch_snap 拿到当日快照）")
    else:
        out.append("非交易日 → 今天没有日卡，也没有盘中推送")
    # 周卡：每周日 12:00
    days_to_sun = (6 - d.weekday()) % 7
    sun = d + dt.timedelta(days=days_to_sun)
    if d.weekday() == 6:
        out.append("今天是周日 → 12:00 周卡（若已过点，是本周已发过）")
    else:
        out.append(f"下一张周卡：{sun}（周日）12:00")
    nt = d if is_trading_day(d) else next_trading_day(d)
    if nt != d:
        out.append(f"下一张日卡：{nt} 周{WD[nt.weekday()]} 15:30")
    return out


def main() -> int:
    if len(sys.argv) > 1:
        d = dt.date.fromisoformat(sys.argv[1])
    else:
        d = dt.date.today()
    for line in describe(d):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
