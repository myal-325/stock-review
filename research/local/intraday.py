"""每交易日 12:00 盘中复盘：指数 + 半日成交 + 情绪广度 + 连板 + 板块 → 微信推送。"""
from __future__ import annotations
import json, os, statistics, subprocess, sys, time, urllib.request
from datetime import date

import sector_src
import tradeday

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools"))
IDX = "sh000001,sz399001,sz399006,sh000688,sh000300,bj899050,sh000905,sh000852"
SECTOR = ("https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz={pz}&po={po}&np=1"
          "&fltt=2&invt=2&fid=f3&fs={fs}&fields=f3,f14,f62")


def get(url: str, gbk: bool = False) -> str:
    req = urllib.request.Request(url, headers=UA)
    raw = urllib.request.urlopen(req, timeout=25).read()
    return raw.decode("gbk", "replace") if gbk else raw.decode("utf-8", "replace")


def js(url: str, tries: int = 3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
            time.sleep(1.2 * (i + 1))
    raise last


def indices() -> tuple[list[str], float]:
    q = get(f"https://qt.gtimg.cn/q={IDX}", gbk=True)
    lines, amount = [], 0.0
    for seg in q.strip().split(";"):
        if "=" not in seg:
            continue
        f = seg.split("=", 1)[1].strip('"').split("~")
        if len(f) < 40:
            continue
        try:
            lines.append(f"{f[1]} {float(f[3]):.2f} {float(f[32]):+.2f}%")
            if f[2] in ("000001", "399001"):
                amount += float(f[37]) / 1e4
        except Exception:
            continue
    return lines, amount


def breadth() -> dict:
    out = {"lu": 0, "ld": 0, "up": 0, "dn": 0, "flat": 0, "med": 0.0, "n": 0}
    try:
        import fetch_snap as F
        pool = F.load_pool()
        codes = list(pool.keys()) if isinstance(pool, dict) else [x["code"] if isinstance(x, dict) else x for x in pool]
        rows = F.grab(codes)
        chg = []
        for _c, r in rows.items():
            c, pc = r.get("close") or 0, r.get("preclose") or 0
            if not c or not pc:
                continue
            ul, dl = r.get("up_limit") or 0, r.get("down_limit") or 0
            if ul and c >= ul - 0.005:
                out["lu"] += 1
            elif dl and c <= dl + 0.005:
                out["ld"] += 1
            p = (c / pc - 1) * 100
            chg.append(p)
            if p > 0.01:
                out["up"] += 1
            elif p < -0.01:
                out["dn"] += 1
            else:
                out["flat"] += 1
        out["n"] = len(chg)
        out["med"] = statistics.median(chg) if chg else 0.0
    except Exception as e:
        out["err"] = str(e)
    return out


def ladder(today: str) -> str:
    try:
        import ths
        d = ths.cached(today)
        items = ((d.get("ladder") or {}).get("item") or [])
        today_items = [x for x in items if x.get("date") == today]
        if not today_items:
            return ""
        best, names = 0, []
        for group in (today_items[0].get("boards") or {}).values():
            for it in group or []:
                b = it.get("board_num") or 0
                if b > best:
                    best, names = b, [it.get("name") or ""]
                elif b == best and b:
                    names.append(it.get("name") or "")
        if not best:
            return ""
        return f"最高 {best} 板：{'、'.join(names[:3])}"
    except Exception:
        return ""


def sectors() -> tuple[list[tuple], list[tuple], str]:
    try:
        top, bot, src = sector_src.ranking("hy")
        return ([(x["name"], x["pct"], x.get("mf") or 0.0) for x in top[:6]],
                [(x["name"], x["pct"], x.get("mf") or 0.0) for x in bot[:4]], src)
    except Exception:
        return [], [], ""


def main() -> int:
    ok, info = tradeday.is_trading()
    if not ok:
        print(f"今日非交易日（最新行情 {info}），跳过推送")
        return 0
    today = date.today().isoformat()
    idx, amount = indices()
    b = breadth()
    top, bot, ssrc = sectors()
    lines = [f"▍盘中复盘 · {today} {time.strftime('%H:%M')}", ""]
    lines.append("｜".join(x.replace(" ", " ") for x in idx[:4]))
    lines.append("｜".join(x for x in idx[4:]))
    if amount:
        lines.append(f"半日成交 {amount:.0f} 亿（沪+深）")
    lines.append("")
    if b.get("n"):
        lines.append(f"涨停 {b['lu']} · 跌停 {b['ld']} · 中位 {b['med']:+.2f}% · 涨 {b['up']}/跌 {b['dn']}/平 {b['flat']}")
    else:
        lines.append(f"广度拉取失败：{b.get('err', '未知')}")
    lad = ladder(today)
    if lad:
        lines.append(lad)
    if top:
        lines.append("")
        tag = f"（{ssrc}口径）" if ssrc else ""
        lines.append("板块强" + tag + "：" + "、".join(f"{n}{v:+.1f}%" for n, v, _m in top[:6]))
        lines.append("板块弱：" + "、".join(f"{n}{v:+.1f}%" for n, v, _m in bot[:4]))
    # 一句话
    med = b.get("med", 0.0)
    lu = b.get("lu", 0)
    if lu >= 80 and med > 0.5:
        verdict = "情绪偏强，午后看封板率能否维持、炸板是否放大"
    elif lu >= 50 and med >= 0:
        verdict = "修复中带分化，午后重点看高位股能否止跌"
    elif med < -0.5:
        verdict = "弱势整理，午后看权重是否护盘、跌停是否增多"
    else:
        verdict = "震荡分化，午后看主线能否二次扩散"
    if top and bot and top[0][1] - bot[0][1] > 6:
        verdict += f"；主线集中在{top[0][0]}"
    lines += ["", verdict]
    text = "\n".join(lines)
    print(text)
    tmp = os.path.join(HERE, "out", f"intraday_{today}.txt")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    open(tmp, "w", encoding="utf-8").write(text)
    if "--dry" in sys.argv:
        print("[dry] 跳过推送")
        return 0
    try:
        r = subprocess.run([sys.executable, "im_push.py", "--file", tmp], cwd=HERE,
                             timeout=120, capture_output=True)
        out = (r.stdout or b"").decode("utf-8", "replace").strip()
        print(out.splitlines()[-1] if out else f"[push] rc={r.returncode}")
    except Exception as e:
        print(f"[intraday] 推送失败：{e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
