#!/usr/bin/env python3
"""紫阳东路（武汉紫阳东路）在冰山冷热 000530 上的持仓推算。

思路：龙虎榜只给金额，不给股数。用当日 VWAP（快照 amount/volume）把
每天的买/卖金额折成股数，累计得到「净持股数」，再乘最新收盘价估值。

用法：
  python tools/zy_bing.py                 # 默认最近 30 个交易日
  python tools/zy_bing.py --days 60

口径提醒：
  - 只有上榜日才有数据；没上榜的日子可能仍在买卖，看不到；
  - 同一席位同日可能因多个上榜原因重复，同报告内按金额取最大（与 lhb_week 一致）；
  - 「连续三个交易日」等多日累计行需要剔除，否则会重复计算。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import lhb  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
CODE = "000530"
SEAT_KEY = "紫阳东路"


def snap_days(n: int) -> list[str]:
    """最近 n 个交易日：以 hist_recent 的日期序列为准（覆盖比快照长）。"""
    p = HERE / "data" / "hist_recent" / "shard_0.jsonl"
    days: set[str] = set()
    with p.open(encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            if o["code"] != f"sz{CODE}":
                continue
            days = {r[0] for r in o["rows"]}
            break
    if not days:
        files = sorted((HERE / "data" / "snap").glob("*.json"))
        return [q.stem for q in files][-n:]
    return sorted(days)[-n:]


def hist_close(day: str) -> float:
    p = HERE / "data" / "hist_recent" / "shard_0.jsonl"
    if not p.exists():
        return 0.0
    with p.open(encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            if o["code"] != f"sz{CODE}":
                continue
            for r in o["rows"]:
                if r[0] == day:
                    vol = float(r[7] or 0)
                    amt = float(r[8] or 0)
                    return (amt / vol) if vol else float(r[5] or 0)
    return 0.0


def vwap(day: str) -> float:
    p = HERE / "data" / "snap" / f"{day}.json"
    if p.exists():
        snap = json.loads(p.read_text(encoding="utf-8"))
        r = snap["rows"].get(f"sz.{CODE}")
        if r:
            vol = float(r.get("volume") or 0) * 100.0
            amt = float(r.get("amount_wan") or 0) * 1e4
            return amt / vol if vol else float(r.get("close") or 0)
    return hist_close(day)


def seat_rows(day: str, report: str, field: str) -> list[dict]:
    rows = lhb.rows(report, f"(TRADE_DATE='{day}')", 2000)
    out, best = [], {}
    for x in rows:
        if str(x.get("SECURITY_CODE")) != CODE:
            continue
        name = x.get("OPERATEDEPT_NAME") or ""
        if SEAT_KEY not in name:
            continue
        if "连续三个交易日" in (x.get("EXPLANATION") or ""):
            continue
        k = name
        if k not in best or (x.get(field) or 0) > (best[k].get(field) or 0):
            best[k] = x
    for x in best.values():
        out.append({"seat": x["OPERATEDEPT_NAME"], "amt": float(x.get(field) or 0)})
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    days = snap_days(a.days)
    close = None
    snap27 = json.loads((HERE / "data" / "snap" / f"{days[-1]}.json").read_text(encoding="utf-8"))
    if f"sz.{CODE}" in snap27["rows"]:
        close = float(snap27["rows"][f"sz.{CODE}"]["close"])

    tot_buy = tot_sell = 0.0
    net_shares = 0.0
    print(f"紫阳东路在 冰山冷热 {CODE} 的上榜记录（{days[0]} ~ {days[-1]}）\n")
    print(f"{'日期':<12}{'买入':>10}{'卖出':>10}{'净额':>10}{'VWAP':>8}{'净股数(万)':>12}")
    for d in days:
        buys = seat_rows(d, "RPT_BILLBOARD_DAILYDETAILSBUY", "BUY")
        sells = seat_rows(d, "RPT_BILLBOARD_DAILYDETAILSSELL", "SELL")
        if not buys and not sells:
            continue
        b = sum(x["amt"] for x in buys)
        s = sum(x["amt"] for x in sells)
        px = vwap(d) or (close or 0)
        sh = (b - s) / px if px else 0
        tot_buy += b
        tot_sell += s
        net_shares += sh
        print(f"{d:<12}{b/1e4:>9.0f}万{s/1e4:>9.0f}万{(b-s)/1e4:>9.0f}万{px:>8.2f}{sh/1e4:>11.2f}")
        for x in buys + sells:
            pass

    print("\n" + "=" * 56)
    print(f"累计买入 {tot_buy/1e8:.2f} 亿｜累计卖出 {tot_sell/1e8:.2f} 亿｜净额 {(tot_buy-tot_sell)/1e8:+.2f} 亿")
    print(f"按当日 VWAP 折算净持股：{net_shares/1e4:,.1f} 万股 ≈ {net_shares/100:,.0f} 手")
    if close:
        print(f"按 {days[-1]} 收盘 {close:.2f} 元计，市值 ≈ {net_shares*close/1e8:.2f} 亿")
        print(f"（若全部按最新价卖出，回笼现金约 {net_shares*close/1e4:,.0f} 万元）")


if __name__ == "__main__":
    main()
