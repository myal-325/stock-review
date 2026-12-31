"""把本地看板导出成静态站点（yal-site/），供 GitHub Pages 使用。

用法：python tools/build_site.py
产物：
  yal-site/index.html                 看板页面（无后端，读 data/*.json）
  yal-site/data/live.json             指数 + 宽度快照
  yal-site/data/cards.json            可选的复盘日期列表
  yal-site/data/card-YYYY-MM-DD.txt   每天的日卡正文
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import web_dash as wd  # noqa: E402

SITE = os.path.join(ROOT, "yal-site")
DATA = os.path.join(SITE, "data")


def card_dates():
    out = []
    for p in sorted(glob.glob(os.path.join(ROOT, "out", "daily_*.txt")), reverse=True):
        out.append(os.path.basename(p)[6:-4])
    return out


def build_page() -> str:
    page = wd.PAGE
    page = page.replace("'https://'", "'https://'")  # no-op guard
    page = page.replace("fetch('/api/live')", "fetch('data/live.json')")
    page = page.replace("fetch('/api/cards')", "fetch('data/cards.json')")
    page = page.replace(
        "fetch('/api/card?date='+encodeURIComponent(date))",
        "fetch('data/card-'+date+'.txt')",
    )
    page = page.replace("<title>盘后看板</title>", "<title>dsh-yal · 大A整理与复盘</title>")
    page = page.replace(
        '<title>dsh-yal · 大A整理与复盘</title>\n',
        '<title>dsh-yal · 大A整理与复盘</title>\n'
        '<meta name="description" content="大a整理与复盘">\n'
        '<link rel="stylesheet" href="assets/fonts/jbmm/jbmm.css" />\n',
    )
    page = page.replace("<h1>盘后看板</h1>", "<h1>大A整理与复盘</h1>")
    page = page.replace(
        '<div class="hint" id="hint">腾讯行情快照 · 5 秒刷新</div>',
        '<div class="hint" id="hint">静态快照 · 数据生成于 ' + time.strftime("%Y-%m-%d %H:%M") + "</div>",
    )
    page = page.replace(
        'setInterval(tick,5000); setInterval(clock,1000);',
        "setInterval(clock,1000);",
    )
    page = page.replace(
        "</style></head>",
        ".hd h1{font-family:\"JetBrains Maple Mono\",-apple-system,\"PingFang SC\",sans-serif}"
        ".foot{max-width:1120px;margin:26px auto 0;padding:0 24px 40px;color:var(--dim);font-size:11.5px}"
        "</style></head>",
    )
    page = page.replace(
        "</article>\n</div>",
        '</article>\n<p class="foot">dsh-yal · 大A整理与复盘 · 静态页面，数据来自本地日卡导出</p>\n</div>',
    )
    return page


def main() -> int:
    os.makedirs(DATA, exist_ok=True)
    live = {"updated": wd.now(), "breadth_at": wd.now(), "indices": [], "breadth": {}, "err": ""}
    try:
        live["indices"] = wd.fetch_indices()
    except Exception as exc:  # 无网络时保留空数组，页面仍可打开
        live["err"] = f"indices: {exc}"
    try:
        live["breadth"] = wd.market_breadth()
    except Exception as exc:
        live["err"] = (live["err"] + f" breadth: {exc}").strip()

    with open(os.path.join(DATA, "live.json"), "w", encoding="utf-8") as fh:
        json.dump(live, fh, ensure_ascii=False, indent=1)

    dates = card_dates()
    with open(os.path.join(DATA, "cards.json"), "w", encoding="utf-8") as fh:
        json.dump(dates, fh, ensure_ascii=False, indent=1)

    kept = 0
    for d in dates[:60]:
        src = os.path.join(ROOT, "out", f"daily_{d}.txt")
        dst = os.path.join(DATA, f"card-{d}.txt")
        if os.path.exists(src):
            with open(src, encoding="utf-8") as a, open(dst, "w", encoding="utf-8") as b:
                b.write(a.read())
            kept += 1

    with open(os.path.join(SITE, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(build_page())

    print(f"[site] index.html 已生成；快照 {live['updated']}；卡片 {kept} 天；日期 {dates[:1]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
