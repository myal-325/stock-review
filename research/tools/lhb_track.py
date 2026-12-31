"""每交易日盘后：冰山 000530 / 九阳 002242 / 紫阳东路 当日龙虎榜 + 本周累计，可推微信。

用法：
  python tools/lhb_track.py                      # 今天
  python tools/lhb_track.py --date 2026-11-24    # 指定日
  python tools/lhb_track.py --push               # 生成 out/lhb_track_<date>.txt 并推微信

口径与 lhb_week.py 一致：按（股票, 席位）去重、剔除“连续三个交易日”多日累计行、金额单位元。
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date as D
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import lhb  # noqa: E402
import lhb_week as W  # noqa: E402

WD = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def money(v: float) -> str:
    return W.money(v)


def mag(v: float) -> str:
    txt = W.money(abs(v))
    return txt.lstrip("+-")


def day_block(day: D) -> list[str]:
    per = W.scan([day])[day]
    if per.get("missing"):
        return []
    out = ["【今日】"]
    stocks = per.get("stocks") or {}
    for code, name in W.STOCKS.items():
        s = stocks.get(code)
        if not s:
            out.append(f"{name} {code}：未上榜")
            continue
        b, v = s["buy"], s["sell"]
        out.append(f"{name} {code}：买 {mag(b)} 卖 {mag(v)} 净 {money(b - v)}")
        for it in sorted(s["seats"], key=lambda x: -(x["buy"] - x["sell"]))[:6]:
            if abs(it["buy"] - it["sell"]) < 1e5:
                continue
            tag = " ←紫阳" if W.SEAT in it["seat"] else ""
            out.append(f"  {it['seat'][:16]:<16} 净 {money(it['buy'] - it['sell'])}{tag}")
    rows = per.get("seat") or []
    if rows:
        parts = [f"{r['code']} {r.get('name','')[:5]} {money(r['buy'] - r['sell'])}" for r in rows]
        out.append("紫阳东路：" + "、".join(parts))
    else:
        out.append("紫阳东路：未上榜")
    return out


def week_block(day: D) -> list[str]:
    cur = W.week_range(day)
    A = W.scan(cur)
    got = [d for d, v in A.items() if not v.get("missing")]
    if not got:
        return ["【本周累计】暂无数据"]
    out = [f"【本周累计 {cur[0][5:]}~{cur[-1][5:]}，{len(got)} 个交易日】"]
    for code, name in W.STOCKS.items():
        a = W.agg(A, code)
        if not a["seats"]:
            out.append(f"{name} {code}：未上榜")
            continue
        out.append(f"{name} {code}：买 {mag(a['buy'])} 卖 {mag(a['sell'])} 净 {money(a['buy'] - a['sell'])}")
        for seat, (bu, se) in sorted(a["seats"].items(), key=lambda kv: -(kv[1][0] - kv[1][1]))[:5]:
            if abs(bu - se) < 1e5:
                continue
            tag = " ←紫阳" if W.SEAT in seat else ""
            out.append(f"  {seat[:16]:<16} 净 {money(bu - se)}{tag}")
    sa = W.agg_seat(A)
    if sa:
        tb = sum(v[0] for v in sa.values())
        ts = sum(v[1] for v in sa.values())
        out.append(f"紫阳东路：{len(sa)} 只，买 {mag(tb)} 卖 {mag(ts)} 净 {money(tb - ts)}")
    else:
        out.append("紫阳东路：本周未上榜")
    return out


def render(day: D) -> tuple[str, bool]:
    head = f"龙虎榜跟踪 · {day.strftime('%m-%d')}（{WD[day.weekday()]}）"
    today = day_block(day)
    if not today:
        return f"{head}\n\n数据还没出（通常 17:00~18:30 陆续发布），稍后重试。", False
    lines = [head, ""] + today + [""] + week_block(day)
    return "\n".join(lines), True


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--push", action="store_true", help="写文件并推微信")
    a = ap.parse_args()
    day = D.fromisoformat(a.date) if a.date else D.today()
    text, ok = render(day)
    print(text)
    if a.push:
        if not ok:
            print("[push] 跳过：当日数据未出")
            return 2
        p = ROOT / "out" / f"lhb_track_{day}.txt"
        p.parent.mkdir(exist_ok=True)
        p.write_text(text + "\n", encoding="utf-8")
        r = subprocess.run([sys.executable, str(ROOT / "im_push.py"), "--file", str(p)],
                           cwd=str(ROOT))
        return r.returncode
    return 0 if ok else 2


if __name__ == "__main__":
    raise SystemExit(main())
