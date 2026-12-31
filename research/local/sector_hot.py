"""每交易日 10:00 最热板块：东财行业/概念 ranking + 实时涨停家数 → 微信推送。"""
from __future__ import annotations
import json, os, statistics, subprocess, sys, time, urllib.request
from datetime import date

import sector_src
import tradeday

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
HERE = os.path.dirname(os.path.abspath(__file__))
BASE = ("https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz={pz}&po={po}&np=1"
        "&fltt=2&invt=2&fid=f3&fs={fs}&fields=f3,f12,f14,f62,f104,f105,f128")


def rank(fs: str, po: int, pz: int = 12) -> tuple[list[dict], int]:
    url = BASE.format(pz=pz, po=po, fs=fs)
    d = None
    for i in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace"))["data"]
            break
        except Exception:
            time.sleep(1.2 * (i + 1))
    if d is None:
        raise RuntimeError("东财板块接口连续失败")
    rows = [x for x in (d.get("diff") or []) if isinstance(x.get("f3"), (int, float))]
    return rows, d.get("total") or 0


def breadth() -> str:
    try:
        import fetch_snap as F
        pool = F.load_pool()
        if isinstance(pool, dict):
            codes = list(pool.keys())
        else:
            codes = [x["code"] if isinstance(x, dict) else x for x in pool]
        rows = F.grab(codes)
        lu = ld = 0
        chg = []
        for _c, r in rows.items():
            c, pc = r.get("close") or 0, r.get("preclose") or 0
            if not c or not pc:
                continue
            ul, dl = r.get("up_limit") or 0, r.get("down_limit") or 0
            if ul and c >= ul - 0.005:
                lu += 1
            elif dl and c <= dl + 0.005:
                ld += 1
            chg.append((c / pc - 1) * 100)
        if not chg:
            return "广度：无数据"
        return f"涨停 {lu} · 跌停 {ld} · 中位 {statistics.median(chg):+.2f}% · 涨 {sum(1 for x in chg if x > 0)}/跌 {sum(1 for x in chg if x < 0)}"
    except Exception as e:
        return f"广度拉取失败（{e}）"


def main() -> int:
    ok, info = tradeday.is_trading()
    if not ok:
        print(f"今日非交易日（最新行情 {info}），跳过推送")
        return 0
    today = date.today().isoformat()
    lines = [f"▍最热板块 · {today} {time.strftime('%H:%M')}", ""]
    for kind, label in (("hy", "行业"), ("gn", "概念")):
        try:
            top, bot, src = sector_src.ranking(kind)
        except Exception as e:
            lines.append(f"{label}：拉取失败（{e}）")
            continue
        lines.append(f"【{label}·强】（{src}）")
        for x in top[:8]:
            mf = f"  主力{x['mf']:+.2f}亿" if x.get("mf") is not None else ""
            lines.append(f"  {x['name']} {x['pct']:+.2f}%{mf}  领涨 {x.get('lead') or '-'}")
        lines.append(f"【{label}·弱】")
        for x in bot[:4]:
            lines.append(f"  {x['name']} {x['pct']:+.2f}%")
        lines.append("")
    lines.append(breadth())
    text = "\n".join(lines)
    print(text)
    tmp = os.path.join(HERE, "out", f"sector_hot_{today}.txt")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    open(tmp, "w", encoding="utf-8").write(text)
    if "--dry" in sys.argv:
        print("[dry] 跳过推送")
        return 0
    log = os.path.join(HERE, "out", "sector_hot.log")
    ok = False
    try:
        r = subprocess.run([sys.executable, "im_push.py", "--file", tmp], cwd=HERE,
                             timeout=120, capture_output=True)
        out = (r.stdout or b"").decode("utf-8", "replace").strip()
        last = out.splitlines()[-1] if out else f"[push] rc={r.returncode}"
        print(last)
        ok = r.returncode == 0
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')} rc={r.returncode} {last}\n")
    except Exception as e:
        print(f"[sector_hot] 推送失败：{e}")
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%F %T')} EXC {e}\n")
    if not ok:
        qdir = os.path.join(HERE, "out", "pending")
        os.makedirs(qdir, exist_ok=True)
        with open(os.path.join(qdir, f"{today}-sector_hot.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        print(f"[queued] 已存 out/pending/{today}-sector_hot.txt；微信要求先有一条入站消息才允许主动发送")
        # 挂一个后台守望：用户只要在微信回一句话，自动把队列补发掉
        try:
            flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
            logf = open(os.path.join(HERE, "out", "watch_push.log"), "a", encoding="utf-8")
            subprocess.Popen([sys.executable, "watch_push.py", "--hours", "8", "--interval", "20"],
                             cwd=HERE, stdout=logf, stderr=subprocess.STDOUT, creationflags=flags)
            print("[watch] 已挂后台守望：微信收到新消息后自动补发")
        except Exception as e:
            print(f"[watch] 启动守望失败：{e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
