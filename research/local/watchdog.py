#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""巡检：今天该有的东西，是不是都有了。

为什么不做事、只报告：
    Router -> Worker -> Watchdog 的骨架里，Watchdog 的唯一职责是"发现异常"，
    不修、不重跑、不问模型。修不修由人（或 root）决定。
    所以这里只输出两行：一行结论，一行关键数值。

检查项（只查本地产物，不联网）：
    1. 今天是不是交易日（复用 tools/today.py 口径）
    2. 快照     data/snap/<today>.json          行数 / 文件大小
    3. 竞价     data/auction/<today>.json       仅在 09:31 之后要求
    4. 日卡     out/daily_<today>.txt           仅在 15:30 之后要求有产出
    5. 待发队列 out/pending/*.txt               积压数
    6. 模拟盘   data/paper/account.json 的 last_date、data/paper/nav.csv 末行
    7. 周卡     out/weekly_<本周日>.txt         仅周日 12:00 之后要求

用法：
    python watchdog.py            # 两行汇报
    python watchdog.py --json     # 机器读
    python watchdog.py --quiet    # 只在有异常时输出（给定时任务用）
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    from tools.today import is_trading_day, next_trading_day  # type: ignore
except Exception:  # 兜底：今天脚本不能因为导入失败而静默
    def is_trading_day(d: dt.date) -> bool:
        return d.weekday() < 5

    def next_trading_day(d: dt.date) -> dt.date:
        x = d + dt.timedelta(days=1)
        while not is_trading_day(x):
            x += dt.timedelta(days=1)
        return x

WD = "一二三四五六日"
CARD_H, CARD_M = 15, 30      # 日卡时间
AUC_H, AUC_M = 9, 31         # 竞价数据最晚可用时间
WK_H, WK_M = 12, 0           # 周卡时间（周日）


def p(*parts) -> str:
    return os.path.join(HERE, *parts)


def _today() -> dt.date:
    return dt.datetime.now().date()


def _now_hm() -> tuple[int, int]:
    n = dt.datetime.now()
    return n.hour, n.minute


def _after(h: int, m: int) -> bool:
    return _now_hm() >= (h, m)


def check_snap(today: dt.date, trading: bool) -> tuple[bool, str, bool]:
    """返回 (是否必需, 状态文本, 是否异常)"""
    f = p("data", "snap", f"{today}.json")
    if not os.path.exists(f):
        need = trading and _after(15, 5)
        return need, "缺", need
    size = os.path.getsize(f) / 1e6
    try:
        d = json.load(open(f, encoding="utf-8"))
        rows = len(d.get("rows") or {})
    except Exception as e:
        return True, f"坏({e.__class__.__name__})", True
    bad = rows < 4000 or size < 0.5
    return True, f"{rows} 行 {size:.1f}MB", bad


def check_auction(today: dt.date, trading: bool) -> tuple[bool, str, bool]:
    f = p("data", "auction", f"{today}.json")
    need = trading and _after(AUC_H, AUC_M)
    if not os.path.exists(f):
        return need, "缺", need
    try:
        d = json.load(open(f, encoding="utf-8"))
        rows = len(d.get("rows") or {})
    except Exception as e:
        return True, f"坏({e.__class__.__name__})", True
    bad = need and rows < 4000
    return need, f"{rows} 行", bad


def check_daily(today: dt.date, trading: bool) -> tuple[bool, str, bool]:
    f = p("out", f"daily_{today}.txt")
    need = trading and _after(CARD_H, CARD_M + 10)
    if not os.path.exists(f):
        return need, ("待出" if trading else "今日无卡"), need
    n = len(open(f, encoding="utf-8", errors="replace").read())
    bad = need and n < 1200
    return need, f"{n} 字", bad


def check_pending() -> tuple[bool, str, bool]:
    fs = [x for x in glob.glob(p("out", "pending", "*.txt"))]
    fs = [x for x in fs if os.path.basename(x) != "sent"]
    return False, (f"{len(fs)} 条" if fs else "0"), len(fs) > 0


def check_paper(today: dt.date, trading: bool) -> tuple[bool, str, bool]:
    acc = p("data", "paper", "account.json")
    nav = p("data", "paper", "nav.csv")
    if not os.path.exists(acc):
        return False, "无账户", False
    try:
        a = json.load(open(acc, encoding="utf-8"))
        last = str(a.get("last_date") or "")
        npos = len(a.get("positions") or [])
        cash = float(a.get("cash") or 0)
    except Exception as e:
        return False, f"坏({e.__class__.__name__})", True
    nav_last = ""
    if os.path.exists(nav):
        rows = [ln.strip() for ln in open(nav, encoding="utf-8") if ln.strip()]
        if rows:
            nav_last = rows[-1].split(",")[0]
    # 交易日 16:00 之后，账户的 last_date 至少该追到上一个交易日
    want = today if (trading and _after(16, 0)) else None
    bad = False
    if want is not None and last < str(want):
        # 允许 last_date 是上一个交易日之后的最近一次结算
        bad = last < str(prev_trading(today))
    txt = f"{last or '?'} 持仓{npos} 现金{cash:.0f}"
    if nav_last and nav_last != last:
        txt += f"｜nav末行{nav_last}"
        bad = True
    return False, txt, bad


def prev_trading(d: dt.date) -> dt.date:
    x = d - dt.timedelta(days=1)
    for _ in range(15):
        if is_trading_day(x):
            return x
        x -= dt.timedelta(days=1)
    return x


def check_weekly(today: dt.date) -> tuple[bool, str, bool]:
    if today.weekday() != 6:
        return False, "", False
    # 本周日就是今天
    f = p("out", f"weekly_{today}.txt")
    need = _after(WK_H, WK_M + 10)
    if not os.path.exists(f):
        return need, "缺", need
    n = len(open(f, encoding="utf-8", errors="replace").read())
    return need, f"{n} 字", need and n < 800


def main() -> int:
    args = sys.argv[1:]
    as_json = "--json" in args
    quiet = "--quiet" in args
    today = _today()
    trading = is_trading_day(today)

    checks: list[tuple[str, bool, str, bool]] = []
    checks.append(("快照", *check_snap(today, trading)))
    checks.append(("竞价", *check_auction(today, trading)))
    checks.append(("日卡", *check_daily(today, trading)))
    checks.append(("待发", *check_pending()))
    checks.append(("模拟盘", *check_paper(today, trading)))
    wk = check_weekly(today)
    if wk[1]:
        checks.append(("周卡", *wk))

    bads = [f"{name}:{txt}" for name, need, txt, bad in checks if bad]
    # 必需项缺失才算异常；非必需但存在的坏数据也算
    detail = " · ".join(f"{name}{txt}" for name, need, txt, bad in checks if txt)
    ok = len(bads) == 0

    tag = "交易日" if trading else "非交易日"
    line1 = f"[watchdog] {today} 周{WD[today.weekday()]} {tag} " + (
        "✅ 正常" if ok else f"⚠️ {len(bads)} 项异常：" + "；".join(bads)
    )
    line2 = detail

    if as_json:
        print(json.dumps(
            {"date": str(today), "trading": trading, "ok": ok,
             "abnormal": bads,
             "checks": [{"name": n, "required": r, "text": t, "bad": b}
                        for n, r, t, b in checks]},
            ensure_ascii=False))
    else:
        if not (quiet and ok):
            print(line1)
            print(line2)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
