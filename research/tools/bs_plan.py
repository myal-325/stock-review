"""冰山冷热 000530 手动仓执行计划（用户 2026-11-24 口述，仅提醒不自动下单）。

计划原文：「明天冰山底开的话买5手，收盘高走就第二天涨停直接卖，或11点整全抛，低开的话不动」
落地口径：
  D0 = 2026-11-25（明天）
  - 低开（开盘价 < 13.42 昨收）→ 买 5 手 = 500 股（约 6,700 元）
  - 非低开 → 不买，不动
  - D0 收盘 > 开盘（高走）→ 标记 strong
  - D0 收盘 <= 开盘 → 标记 weak
  D1 = 2026-11-26
  - 若 strong：开盘价 >= 14.76（涨停）→ 直接卖；否则 11:00 全抛
  - D1 低开（开盘 < D0 收盘 - 0.5%？）→ 不动（持有）

用法：
  python tools/bs_plan.py --phase open      # D0 09:32
  python tools/bs_plan.py --phase close     # D0 15:02
  python tools/bs_plan.py --phase d1open    # D1 09:32
  python tools/bs_plan.py --phase d1eleven  # D1 11:00
  python tools/bs_plan.py --phase show
加 --push 推微信。状态存 out/bs_plan.json。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CODE = "sz000530"
D0 = "2026-11-25"
D1 = "2026-11-26"
PREV_CLOSE = 13.42      # 11-24 收盘
LIMIT_UP = 14.76        # 13.42 * 1.1
LOTS = 5
STATE = ROOT / "out" / "bs_plan.json"


def quote() -> dict:
    u = f"https://qt.gtimg.cn/q={CODE}"
    raw = urllib.request.urlopen(u, timeout=8).read().decode("gbk", errors="replace")
    f = raw.split('="')[1].split("~")
    return {
        "name": f[1], "price": float(f[3]), "prev": float(f[4]), "open": float(f[5]),
        "high": float(f[33]), "low": float(f[34]), "pct": float(f[32]),
        "turnover": f[38], "time": f[30],
    }


def load() -> dict:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save(s: dict) -> None:
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")


def money(v: float) -> str:
    return f"{v:.2f}"


def phase_open(q: dict, s: dict) -> tuple[str, list[str]]:
    low_open = q["open"] < PREV_CLOSE
    lines = [f"【冰山 000530 · {D0} 开盘】",
             f"昨收 {money(PREV_CLOSE)}｜今开 {money(q['open'])}｜现价 {money(q['price'])}（{q['pct']:+.2f}%）"]
    if low_open:
        cost = q["open"] * LOTS * 100
        lines.append(f"判断：**低开**（开盘 < 昨收）。按计划买 {LOTS} 手 = {LOTS*100} 股，约 {cost:,.0f} 元。")
        s["bought"] = True
        s["buy_price"] = q["open"]
        s["d0_open"] = q["open"]
    else:
        lines.append("判断：**不是低开**（开盘 ≥ 昨收）。按计划不动，今天不买。")
        s["bought"] = False
    s["d0_date"] = D0
    return "\n".join(lines), lines


def phase_close(q: dict, s: dict) -> tuple[str, list[str]]:
    if s.get("d0_date") != D0:
        return f"【冰山 · {D0} 收盘】没有开盘记录，先跑 --phase open。", []
    o = s.get("d0_open") or q["open"]
    strong = q["price"] > o
    s["d0_close"] = q["price"]
    s["strong"] = strong
    lines = [f"【冰山 000530 · {D0} 收盘】",
             f"开盘 {money(o)}｜收盘 {money(q['price'])}（{q['pct']:+.2f}%）｜高 {money(q['high'])} 低 {money(q['low'])}"]
    if not s.get("bought"):
        lines.append("今天没有买入（开盘不是低开），明天不用操作。")
    elif strong:
        lim = round(q["price"] * 1.1, 2)
        s["d1_limit"] = lim
        lines.append(f"判断：**高走**（收盘 > 开盘）。按计划明天（{D1}）开盘涨停价 {money(lim)} 直接卖，"
                     f"否则 11:00 全抛 {LOTS*100} 股。")
    else:
        lines.append("判断：**未高走**（收盘 ≤ 开盘）。原话没说这种情况怎么处理，先向我确认，别自己动。")
    return "\n".join(lines), lines


def phase_d1open(q: dict, s: dict) -> tuple[str, list[str]]:
    lines = [f"【冰山 000530 · {D1} 开盘】",
             f"昨收 {money(s.get('d0_close') or q['prev'])}｜今开 {money(q['open'])}｜现价 {money(q['price'])}（{q['pct']:+.2f}%）"]
    if not s.get("bought"):
        return "\n".join(lines + ["没有持仓，无需操作。"]), []
    if not s.get("strong"):
        return "\n".join(lines + ["D0 不是高走，计划未定义，待确认。"]), []
    lim = s.get("d1_limit") or round((s.get("d0_close") or q["prev"]) * 1.1, 2)
    at_limit = q["open"] >= lim - 0.005 or q["price"] >= lim - 0.005
    if at_limit:
        lines.append(f"判断：**涨停**（≥ {money(lim)}）。按计划直接全卖 {LOTS*100} 股。")
        s["sold"] = True
        s["sell_price"] = max(q["open"], q["price"])
    elif q["open"] < (s.get("d0_close") or q["prev"]):
        lines.append("判断：**低开**。按计划不动——今天不卖，11:00 也不动，持有观察。")
        s["hold"] = True
    else:
        lines.append(f"判断：既没涨停也没低开。计划里这种情况只说了 11:00 全抛，等 11:00 执行。")
    return "\n".join(lines), lines


def phase_d1eleven(q: dict, s: dict) -> tuple[str, list[str]]:
    lines = [f"【冰山 000530 · {D1} 11:00】", f"现价 {money(q['price'])}（{q['pct']:+.2f}%）"]
    if s.get("sold"):
        return "\n".join(lines + ["开盘已按涨停卖出，无需再动。"]), []
    if s.get("hold"):
        return "\n".join(lines + ["今天低开，按计划不动（不抛），继续持有。"]), []
    if not s.get("bought"):
        return "\n".join(lines + ["没有持仓，无需操作。"]), []
    if not s.get("strong"):
        return "\n".join(lines + ["D0 不是高走，计划未定义，待确认。"]), []
    lines.append(f"按计划**全抛 {LOTS*100} 股**（11:00 到，不涨停就走）。")
    s["sold"] = True
    s["sell_price"] = q["price"]
    return "\n".join(lines), lines


def push(text: str) -> int:
    PROMPT = ["python", str(ROOT / "im_push.py"), "--text", text]
    return subprocess.run(PROMPT, cwd=str(ROOT)).returncode


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", required=True,
                    choices=["open", "close", "d1open", "d1eleven", "show"])
    ap.add_argument("--push", action="store_true")
    a = ap.parse_args()
    s = load()
    if a.phase == "show":
        print(json.dumps(s, ensure_ascii=False, indent=1))
        return 0
    q = quote()
    fn = {"open": phase_open, "close": phase_close,
          "d1open": phase_d1open, "d1eleven": phase_d1eleven}[a.phase]
    text, _ = fn(q, s)
    save(s)
    print(text)
    if a.push:
        rc = push(text)
        print(f"[push] exit={rc}")
        return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
