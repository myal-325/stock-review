"""一周龙虎榜追踪：冰山 000530 / 九阳 002242 / 紫阳东路席位。

用法：
  python tools/lhb_week.py                     # 本周（周一~今天）＋上周对比
  python tools/lhb_week.py --date 2026-11-21   # 以某天为“本周”最后一天
  python tools/lhb_week.py --json

口径：
  - 同一只票有多条上榜原因会重复出现，按（股票, 席位）去重；
  - “连续三个交易日”这类多日口径行（EXPLANATION 含“连续三个交易日”）剔除；
  - 金额单位：元。
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date as D, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import lhb  # noqa: E402

SEAT = "武汉紫阳东路"
STOCKS = {"000530": "冰山冷热", "002242": "九阳股份"}


def week_range(d: D) -> list[str]:
    mon = d - timedelta(days=d.weekday())
    out, cur = [], mon
    while cur <= d:
        if cur.weekday() < 5:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def prev_week(d: D) -> list[str]:
    mon = d - timedelta(days=d.weekday() + 7)
    return [(mon + timedelta(days=i)).isoformat() for i in range(5)]


def rows_of(rep: str, day: str) -> list[dict]:
    return lhb.rows(rep, f"(TRADE_DATE='{day}')", 2000)


def dedup(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """(代码, 席位) -> 该行；剔除多日累计口径与重复，取金额最大的一条。"""
    best: dict[tuple[str, str], dict] = {}
    for r in rows:
        exp = (r.get("EXPLANATION") or "")
        if "连续三个交易日" in exp or "连续3个交易日" in exp:
            continue
        code = r.get("SECURITY_CODE") or ""
        seat = r.get("OPERATEDEPT_NAME") or ""
        if not code or not seat:
            continue
        amt = (r.get("BUY") or 0) + (r.get("SELL") or 0)
        k = (code, seat)
        if k not in best or amt > (best[k].get("_amt") or 0):
            r["_amt"] = amt
            best[k] = r
    return best


def scan(days: list[str]) -> dict:
    per_day: dict[str, dict] = {}
    for day in days:
        buys = dedup(rows_of("RPT_BILLBOARD_DAILYDETAILSBUY", day))
        sells = dedup(rows_of("RPT_BILLBOARD_DAILYDETAILSSELL", day))
        if not buys and not sells:
            per_day[day] = {"missing": True}
            continue
        stocks: dict[str, dict] = {}
        for k, r in {**buys, **sells}.items():
            code, seat = k
            if code in STOCKS:
                s = stocks.setdefault(code, {"buy": 0.0, "sell": 0.0, "seats": []})
                b = (buys.get(k) or {}).get("BUY") or 0
                v = (sells.get(k) or {}).get("SELL") or 0
                s["buy"] += b
                s["sell"] += v
                if b or v:
                    s["seats"].append({"seat": seat, "buy": b, "sell": v, "name": r.get("SECURITY_NAME_ABBR") or ""})
        seat_rows = []
        for k, r in {**buys, **sells}.items():
            code, nm = k
            if SEAT not in nm:
                continue
            b = (buys.get(k) or {}).get("BUY") or 0
            v = (sells.get(k) or {}).get("SELL") or 0
            seat_rows.append({"code": code, "name": r.get("SECURITY_NAME_ABBR") or "", "buy": b, "sell": v})
        per_day[day] = {"stocks": stocks, "seat": seat_rows}
    return per_day


def agg(per_day: dict, code: str) -> dict:
    buy = sell = 0.0
    seats: dict[str, list[float]] = {}
    for day, d in sorted(per_day.items()):
        s = (d.get("stocks") or {}).get(code)
        if not s:
            continue
        buy += s["buy"]
        sell += s["sell"]
        for it in s["seats"]:
            acc = seats.setdefault(it["seat"], [0.0, 0.0])
            acc[0] += it["buy"]
            acc[1] += it["sell"]
    return {"buy": buy, "sell": sell, "seats": seats}


def agg_seat(per_day: dict) -> dict[str, list[float]]:
    out: dict[str, list[float]] = {}
    for day, d in sorted(per_day.items()):
        for it in d.get("seat") or []:
            acc = out.setdefault(it["code"], [0.0, 0.0, [it["name"]]])
            acc[0] += it["buy"]
            acc[1] += it["sell"]
    return out


def money(v: float) -> str:
    if abs(v) >= 1e8:
        return f"{v / 1e8:+.2f}亿"
    return f"{v / 1e4:+.0f}万"


def render(today: D) -> str:
    cur = week_range(today)
    pre = prev_week(today)
    A = scan(cur)
    B = scan(pre)
    lines = [f"龙虎榜周跟踪 · 本周 {cur[0][5:]}~{cur[-1][5:]}（对比上周 {pre[0][5:]}~{pre[-1][5:]}）", ""]

    got = [d for d, v in A.items() if not v.get("missing")]
    miss = [d for d, v in A.items() if v.get("missing")]
    if not got:
        return "\n".join(lines + ["本周还没有可用的龙虎榜数据（通常 17:00 后才发布）。"])
    if miss:
        lines.append(f"（{', '.join(x[5:] for x in miss)} 数据未出，暂不计入）")
        lines.append("")

    for code, name in STOCKS.items():
        a, b = agg(A, code), agg(B, code)
        lines.append(f"【{name} {code}】")
        if not a["seats"] and not b["seats"]:
            lines.append("  本周与上周均未上榜。")
        else:
            lines.append(f"  本周 龙虎榜买 {money(a['buy'])} / 卖 {money(a['sell'])} / 净 {money(a['buy'] - a['sell'])}")
            lines.append(f"  上周 龙虎榜买 {money(b['buy'])} / 卖 {money(b['sell'])} / 净 {money(b['buy'] - b['sell'])}")
            if a["seats"]:
                lines.append("  本周席位：")
                for seat, (bu, se) in sorted(a["seats"].items(), key=lambda kv: -(kv[1][0] - kv[1][1])):
                    tag = " ←紫阳" if SEAT in seat else ""
                    lines.append(f"    {seat[:18]:<18} 买 {money(bu)} 卖 {money(se)} 净 {money(bu - se)}{tag}")
        lines.append("")

    sa, sb = agg_seat(A), agg_seat(B)
    try:
        pool_names = lhb.load_pool_names()
    except Exception:
        pool_names = {}
    lines.append("【紫阳东路 · 本周个股】")
    if not sa:
        lines.append("  本周未出现在任何龙虎榜。")
    else:
        for code, (bu, se, nm) in sorted(sa.items(), key=lambda kv: -(kv[1][0] - kv[1][1])):
            label = (nm[0] or pool_names.get(code) or "")[:6]
            lines.append(f"  {code} {label:<6} 买 {money(bu)} 卖 {money(se)} 净 {money(bu - se)}")
        tb = sum(v[0] for v in sa.values())
        ts = sum(v[1] for v in sa.values())
        lines.append(f"  合计 买 {money(tb)} 卖 {money(ts)} 净 {money(tb - ts)}")
    pb = sum(v[0] for v in sb.values())
    ps = sum(v[1] for v in sb.values())
    lines.append(f"  上周合计 买 {money(pb)} 卖 {money(ps)} 净 {money(pb - ps)}（{len(sb)} 只）")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None, help="本周最后一天，默认今天")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    today = D.fromisoformat(a.date) if a.date else D.today()
    text = render(today)
    print(text)
    if a.json:
        (Path("out") / f"lhb_week_{today}.json").write_text(
            json.dumps({"date": today.isoformat(), "text": text}, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
