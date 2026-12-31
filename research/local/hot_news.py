"""每交易日 09:30 最热新闻：东财 7x24 快讯 → 关键词打分 → 微信推送。"""
from __future__ import annotations
import json, os, subprocess, sys, time, urllib.request
from datetime import date

import tradeday

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
HERE = os.path.dirname(os.path.abspath(__file__))
API = ("https://np-listapi.eastmoney.com/comm/web/getFastNewsList"
       "?client=web&biz=web_724&fastColumn=102&sortEnd=&pageSize=80&req_trace=1")

# 越靠前越可能是“要闻”
KEY = [
    ("降准", 9), ("降息", 9), ("央行", 7), ("证监会", 8), ("国常会", 9), ("政治局", 9),
    ("财政部", 7), ("发改委", 7), ("MLF", 6), ("LPR", 6), ("逆回购", 5),
    ("中标", 6), ("签署", 5), ("签订", 5), ("获批", 6), ("投产", 6), ("涨价", 6),
    ("涨停", 4), ("并购", 5), ("重组", 5), ("回购", 4), ("增持", 4), ("业绩预增", 6),
    ("AI", 3), ("算力", 4), ("芯片", 4), ("半导体", 4), ("机器人", 4), ("光伏", 3),
    ("新能源", 3), ("储能", 4), ("军工", 3), ("黄金", 3), ("稀土", 3), ("原油", 3),
    ("国务院", 7), ("商务部", 5), ("工信部", 5), ("美联储", 5), ("关税", 4),
]
SKIP = ("广告", "免责声明")


def fetch() -> list[dict]:
    req = urllib.request.Request(API, headers=UA)
    raw = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "replace")
    data = json.loads(raw)["data"]
    return data.get("fastNewsList") or []


def score(item: dict) -> int:
    text = (item.get("title") or "") + (item.get("summary") or "")
    s = 0
    for k, w in KEY:
        if k in text:
            s += w
    if item.get("stockList"):
        s += 3
    if any(x in text for x in SKIP):
        s -= 20
    return s


def main() -> int:
    ok, info = tradeday.is_trading()
    if not ok:
        print(f"今日非交易日（最新行情 {info}），跳过推送")
        return 0
    today = date.today().isoformat()
    try:
        items = fetch()
    except Exception as e:
        print(f"[hot_news] 拉取失败：{e}")
        return 2
    seen, picked = set(), []
    for it in items:
        st = (it.get("showTime") or "")[:10]
        if st and st != today:
            continue
        title = (it.get("title") or "").strip()
        if not title or title in seen:
            continue
        seen.add(title)
        picked.append((score(it), it))
    picked.sort(key=lambda x: (-x[0], x[1].get("showTime") or ""))
    top = [it for _, it in picked[:10]]

    lines = [f"▍最热新闻 · {today}", ""]
    if not top:
        lines.append("（今天还没有值得推送的要闻）")
    for i, it in enumerate(top, 1):
        t = (it.get("showTime") or "")[11:16]
        title = (it.get("title") or "").strip()
        lines.append(f"{i}. [{t}] {title}")
    # 今日关键词：出现次数最多的板块词
    cnt: dict[str, int] = {}
    for _, it in picked:
        text = (it.get("title") or "") + (it.get("summary") or "")
        for k, _w in KEY:
            if k in text:
                cnt[k] = cnt.get(k, 0) + 1
    hot = [k for k, v in sorted(cnt.items(), key=lambda x: -x[1])[:6] if v >= 2]
    if hot:
        lines += ["", "关键词：" + "、".join(hot)]
    text = "\n".join(lines)
    print(text)
    tmp = os.path.join(HERE, "out", f"hot_news_{today}.txt")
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
        print(f"[hot_news] 推送失败：{e}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
