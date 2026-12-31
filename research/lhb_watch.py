#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""17:30 专用卡：冰山冷热 / 九阳股份 龙虎榜 + 国泰海通武汉紫阳东路当日动向。

用法:
    python lhb_watch.py                      # 今天，仅打印
    python lhb_watch.py --date 2026-11-19    # 指定日期
    python lhb_watch.py --push --wait 20     # 数据没出就等 20 分钟

退出码: 0 正常；1 数据没出 / 推送失败
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import date as _date, datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(r"D:\新建文件夹\wx")
sys.path.insert(0, str(HERE))

import lhb  # noqa: E402

FOCUS = [("000530", "冰山冷热"), ("002242", "九阳股份")]
ZIYANG = "武汉紫阳东路"
MULTI_DAY = ("连续三个交易日", "连续三日")


def is_multi_day(exp: str) -> bool:
    return any(k in (exp or "") for k in MULTI_DAY)


def load_snap(date: str) -> dict:
    p = HERE / "data" / "snap" / f"{date}.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("rows") or {}
    except Exception:
        return {}


def pct_txt(chg) -> str:
    try:
        return f"{float(chg):+.2f}%"
    except (TypeError, ValueError):
        return ""


def money(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def side_rows(buy: list[dict], sell: list[dict], code: str):
    """(buy_rows, sell_rows) 去重：同席位多条只留金额最大的一条；剔除多日口径。"""
    out = []
    for lst in (buy, sell):
        best: dict[str, dict] = {}
        for x in lst:
            if x.get("SECURITY_CODE") != code or is_multi_day(x.get("EXPLANATION")):
                continue
            k = x.get("OPERATEDEPT_NAME") or ""
            v = money(x.get("BUY")) + money(x.get("SELL"))
            if k not in best or v > money(best[k].get("BUY")) + money(best[k].get("SELL")):
                best[k] = x
        out.append(list(best.values()))
    return out[0], out[1]


def stock_block(code: str, name: str, summ_map: dict, buy: list[dict], sell: list[dict], snap: dict) -> list[str]:
    L: list[str] = []
    s = snap.get(f"sh.{code}") or snap.get(f"sz.{code}") or {}
    close, chg = s.get("close"), s.get("chg_pct")
    head = f"▍{code} {name}"
    if close is not None:
        head += f"　收 {close}（{pct_txt(chg)}）"
    L.append(head)
    sm = summ_map.get(code)
    if not sm:
        L.append("　今天没上龙虎榜。")
        return L
    reasons = sm.get("reasons") or []
    if reasons:
        L.append("　上榜：" + "／".join(reasons))
    tot_b, tot_s = sm.get("buy") or 0, sm.get("sell") or 0
    L.append(f"　龙虎榜合计　买 {lhb.yi(tot_b)}　卖 {lhb.yi(tot_s)}　净 {lhb.yi(tot_b - tot_s)}")
    b_rows, s_rows = side_rows(buy, sell, code)
    b_rows.sort(key=lambda x: money(x.get("BUY")), reverse=True)
    s_rows.sort(key=lambda x: money(x.get("SELL")), reverse=True)
    for r in b_rows[:5]:
        dept = (r.get("OPERATEDEPT_NAME") or "")[:18]
        mark = "　←紫阳东路" if ZIYANG in (r.get("OPERATEDEPT_NAME") or "") else ""
        L.append(f"　买　{dept} {lhb.yi(r.get('BUY'))}{mark}")
    for r in s_rows[:5]:
        dept = (r.get("OPERATEDEPT_NAME") or "")[:18]
        mark = "　←紫阳东路" if ZIYANG in (r.get("OPERATEDEPT_NAME") or "") else ""
        L.append(f"　卖　{dept} {lhb.yi(r.get('SELL'))}{mark}")
    zy = {}
    for x in b_rows + s_rows:
        if ZIYANG in (x.get("OPERATEDEPT_NAME") or ""):
            k = x.get("OPERATEDEPT_NAME")
            cur = zy.setdefault(k, {"buy": 0.0, "sell": 0.0})
            cur["buy"] = max(cur["buy"], money(x.get("BUY")))
            cur["sell"] = max(cur["sell"], money(x.get("SELL")))
    if zy:
        zb = sum(v["buy"] for v in zy.values())
        zs = sum(v["sell"] for v in zy.values())
        L.append(f"　紫阳东路在这只：买 {lhb.yi(zb)}　卖 {lhb.yi(zs)}　净 {lhb.yi(zb - zs)}")
    return L


def ziyang_block(summ_map: dict, buy: list[dict], sell: list[dict], snap: dict) -> list[str]:
    L = ["▍紫阳东路（国泰海通武汉紫阳东路）当日动向"]
    agg: dict[str, dict] = {}
    for side, lst in (("buy", buy), ("sell", sell)):
        for x in lst:
            if ZIYANG not in (x.get("OPERATEDEPT_NAME") or "") or is_multi_day(x.get("EXPLANATION")):
                continue
            c = x.get("SECURITY_CODE")
            a = agg.setdefault(c, {"buy": 0.0, "sell": 0.0, "exp": "", "chg": None, "close": None})
            key = "BUY" if side == "buy" else "SELL"
            a[side] = max(a[side], money(x.get(key)))
            if x.get("CHANGE_RATE") is not None:
                a["chg"] = x.get("CHANGE_RATE")
            if x.get("CLOSE_PRICE") is not None:
                a["close"] = x.get("CLOSE_PRICE")
            if not a["exp"]:
                a["exp"] = x.get("EXPLANATION") or ""
    if not agg:
        L.append("　今天没有出现在任何龙虎榜席位里。")
        return L
    tot_b = sum(v["buy"] for v in agg.values())
    tot_s = sum(v["sell"] for v in agg.values())
    L.append(f"　涉及 {len(agg)} 只　买 {lhb.yi(tot_b)}　卖 {lhb.yi(tot_s)}　净 {lhb.yi(tot_b - tot_s)}")
    for c, v in sorted(agg.items(), key=lambda kv: kv[1]["buy"] + kv[1]["sell"], reverse=True):
        nm = (summ_map.get(c) or {}).get("name") or c
        net = v["buy"] - v["sell"]
        tagtxt = "净买" if net > 0 else "净卖"
        line = (f"　· {c} {nm}　买 {lhb.yi(v['buy'])}　卖 {lhb.yi(v['sell'])}　"
                f"{tagtxt} {lhb.yi(abs(net))}　{pct_txt(v['chg'])}")
        if net > 0:
            line += "　（席位习性：打板，只赚隔夜段）"
        elif v["sell"] > 0 and v["buy"] == 0:
            line += "　（砸盘信号：只卖不买）"
        L.append(line)
    return L


def ths_block(date: str, snap: dict) -> list[str]:
    """同花顺龙虎榜分解：个股净额 + 游资净额 + 机构净额（比自算的买卖差更直接）。"""
    try:
        import sys as _s
        sys.path.insert(0, os.path.join(HERE, "tools"))
        import ths as ths_mod
        d = ths_mod.cached(date, "lhb")
    except Exception as e:
        return [f"（同花顺分解不可用：{e}）"]
    allb = (d.get("all") or {})
    items = allb.get("stock_items") or []
    if not items:
        return ["（同花顺龙虎榜无数据）"]
    org = {(i.get("thscode") or ""): i for i in ((d.get("org") or {}).get("stock_items") or [])}
    hm = {(i.get("thscode") or ""): i for i in ((d.get("hot_money") or {}).get("stock_items") or [])}
    seats = (d.get("hot_money") or {}).get("hot_money_items") or []
    L = ["▍同花顺分解（游资 / 机构）",
         f"上榜 {allb.get('stock_count')} 只｜机构榜 {len(org)} 只｜游资席位 {len(seats)} 家"]
    # 游资净额前 3 / 后 3
    ranked = [x for x in items if x.get("hot_money_net_value") is not None]
    ranked.sort(key=lambda x: -(x.get("hot_money_net_value") or 0))
    for tag, group in (("游资净买", ranked[:3]), ("游资净卖", ranked[-3:][::-1])):
        seg = []
        for x in group:
            if (x.get("hot_money_net_value") or 0) == 0:
                continue
            nm = (x.get("name") or "")[:5]
            seg.append(f"{nm} {x.get('hot_money_net_value', 0)/1e8:+.2f}亿")
        if seg:
            L.append(f"{tag}：" + "｜".join(seg))
    # 游资席位买入额前 3（每家带一只主买标的）
    if seats:
        srt = sorted(seats, key=lambda x: -(x.get("buying") or 0))[:3]
        seg = []
        for x in srt:
            rows0 = (x.get("rows") or [])
            pick = max(rows0, key=lambda r: abs(r.get("amount") or 0)) if rows0 else {}
            seg.append(f"{(x.get('name') or '')[:6]} {x.get('buying', 0)/1e8:.2f}亿"
                       + (f"→{(pick.get('name') or '')[:5]}" if pick else ""))
        if seg:
            L.append("游资席位买入：" + "｜".join(seg))
    # 机构净额前 3 / 后 3
    ranked2 = [x for x in items if x.get("net_value") is not None and (x.get("thscode") or "") in org]
    ranked2.sort(key=lambda x: -(x.get("net_value") or 0))
    for tag, group in (("机构净买", ranked2[:3]), ("机构净卖", ranked2[-3:][::-1])):
        seg = []
        for x in group:
            if (x.get("net_value") or 0) == 0:
                continue
            seg.append(f"{(x.get('name') or '')[:5]} {x.get('net_value', 0)/1e8:+.2f}亿")
        if seg:
            L.append(f"{tag}：" + "｜".join(seg))
    return L


def build(date: str, wait_min: int = 0, interval: int = 120) -> str | None:
    deadline = time.time() + wait_min * 60
    while True:
        summ, buy, sell = lhb.fetch(date)
        if summ or time.time() >= deadline:
            break
        print(f"[wait] {date} 龙虎榜还没出，{interval}s 后重试（剩余 {int((deadline - time.time()) / 60)} 分钟）", flush=True)
        time.sleep(interval)
    if not summ:
        return None
    summ_map: dict[str, dict] = {}
    for x in summ:
        c = x.get("SECURITY_CODE")
        a = summ_map.setdefault(c, {"name": x.get("SECURITY_NAME_ABBR") or c, "reasons": [],
                                    "buy": 0.0, "sell": 0.0})
        exp = x.get("EXPLANATION")
        if exp and exp not in a["reasons"]:
            a["reasons"].append(exp)
        a["buy"] = max(a["buy"], money(x.get("BILLBOARD_BUY_AMT")))
        a["sell"] = max(a["sell"], money(x.get("BILLBOARD_SELL_AMT")))
    snap = load_snap(date)
    L = [f"【龙虎榜 · {date}】上榜 {len(summ_map)} 只"]
    # 紫阳东路放最前面：用户要的是"动静"
    zy = ziyang_block(summ_map, buy, sell, snap)
    L += zy
    L.append("")
    for code, name in FOCUS:
        L += stock_block(code, name, summ_map, buy, sell, snap)
        L.append("")
    L.append("")
    L += ths_block(date, snap)
    L.append("")
    L.append("口径：同一席位因多上榜原因重复只计一次；「连续三个交易日」类多日口径行已剔除（其金额是累计值）。")
    return "\n".join(L).strip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=_date.today().isoformat())
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--wait", type=int, default=0, help="数据没出最多等几分钟")
    ap.add_argument("--interval", type=int, default=120)
    args = ap.parse_args()

    text = build(args.date, args.wait, args.interval)
    if not text:
        print(f"[error] {args.date} 的龙虎榜数据还没出来", flush=True)
        return 1
    out = HERE / "out" / f"lhb_watch_{args.date}.txt"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(text, flush=True)
    print(f"[file] {out}  {len(text)} 字", flush=True)
    if not args.push:
        return 0
    for i in range(3):
        r = subprocess.run([sys.executable, str(HERE / "im_push.py"), "--file", str(out)],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        print(f"[push] attempt {i + 1} exit={r.returncode} {(r.stdout or '').strip()[:200]}", flush=True)
        if r.returncode == 0:
            return 0
        time.sleep(15)
    print("[push] failed", flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
