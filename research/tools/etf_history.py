"""国家队持仓（四宽基 ETF）季度历史：从东财「规模变动」拉长周期。

口径：
  - 每只 ETF 取「期末净资产（亿元）」，按报告期（2023-03-31 等季末）对齐；
  - 合计 = 39 只 ETF 相加（同一季度内缺失的按 0 计，趋势仍可比）；
  - 只给规模，不算占比（历史流通市值没有同口径源）。

用法：
  python tools/etf_history.py            # 拉全量并缓存 out/etf_quarter.json
  python tools/etf_history.py --force    # 忽略缓存重拉
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from hs300_etf import GROUPS  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out" / "etf_quarter.json"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"}
ROW = re.compile(r"<tr><td>(\d{4}-\d{2}-\d{2})</td>.*?<td class='tor'>([-\d.,]+)</td></tr>", re.S)


def fetch_one(code: str) -> dict[str, float]:
    """返回 {季末日期: 期末净资产(亿元)}"""
    url = ("https://fundf10.eastmoney.com/FundArchivesDatas.aspx"
           f"?type=gmbd&code={code}&rt=0.1")
    try:
        html = requests.get(url, timeout=12, headers=UA).text
    except Exception:
        return {}
    out = {}
    for block in re.findall(r"<tr>(.*?)</tr>", html, re.S):
        cells = [re.sub(r"<[^>]+>", "", c).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", block, re.S)]
        if len(cells) < 5:
            continue
        day = cells[0]
        # 只要季报口径；早期按日披露的行（申购/赎回是 ---）剔除
        if not day.endswith(("-03-31", "-06-30", "-09-30", "-12-31")):
            continue
        if "---" in (cells[1], cells[3]):
            continue
        try:
            nav = float(cells[4].replace(",", ""))
        except Exception:
            continue
        out[day] = nav
    return out


def build(force: bool = False) -> dict:
    if OUT.exists() and not force:
        try:
            return json.load(open(OUT, encoding="utf-8"))
        except Exception:
            pass
    per = {}
    for _, _, codes in GROUPS:
        for c in codes:
            per[c] = fetch_one(c)
    dates = sorted({d for m in per.values() for d in m})
    dates = [d for d in dates if d >= "2015-01-01"]
    names = {}
    try:
        import hs300_etf
        names = hs300_etf._load_names() if hasattr(hs300_etf, "_load_names") else {}
    except Exception:
        names = {}
    data = {"dates": dates, "per": per, "names": names}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    json.dump(data, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    return data


def series() -> dict:
    """给前端：合计 / 分组 / 单只，按季度升序。"""
    data = build()
    dates = data["dates"]
    per = data["per"]
    groups, total = {}, []
    for gname, _, codes in GROUPS:
        groups[gname] = [round(sum(per.get(c, {}).get(d, 0) for c in codes), 1) for d in dates]
    total = [round(sum(g, 0), 1) for g in zip(*groups.values())] if groups else []
    # 只看有数据的季度（早期只有少数 ETF，合计会失真，从 2018 起）
    keep = [i for i, t in enumerate(total) if t > 0]
    if not keep:
        return {"dates": [], "total": [], "groups": {}, "order": [], "etfs": {}}
    start = max(0, keep[0])
    dates = dates[start:]
    total = total[start:]
    groups = {k: v[start:] for k, v in groups.items()}
    codes = [c for _, _, cs in GROUPS for c in cs]
    etfs = {c: [round(per.get(c, {}).get(d, 0), 1) for d in dates] for c in codes}
    order = sorted(codes, key=lambda c: -(etfs[c][-1] if etfs[c] else 0))
    return {"dates": dates, "total": total, "groups": groups,
            "etfs": {c: etfs[c] for c in order}, "order": order, "names": data.get("names") or {}}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    d = build(force=a.force)
    s = series()
    print(f"季度数 {len(s['dates'])}：{s['dates'][0] if s['dates'] else '-'} → {s['dates'][-1] if s['dates'] else '-'}")
    print("合计(亿)：", s["total"][-4:])
    for k, v in s["groups"].items():
        print(f"  {k}: {v[-1]}")
