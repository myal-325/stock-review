#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""个股公告抓取：深市走深交所 JSON 接口，沪市走新浪 HTML（Scrapling 解析）。

用法：
    python tools/ann.py 002242            # 最近 30 天
    python tools/ann.py 600000 --days 60  # 新浪只给一页 30 条，超过就以 30 条为准
    python tools/ann.py 002242 --json     # 输出 JSON

为什么不全部用 Scrapling：
    深交所有官方 JSON 接口（www.szse.cn/api/disc/announcement/annList），稳定、带 PDF 直链；
    沪交所的老接口（query.sse.com.cn）已经拿不到数据，所以沪市退回新浪静态页，
    用 Scrapling 的 Selector 解析——这正是"没有接口只有网页"时的兜底姿势。
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"


def _get(url: str, referer: str, data: bytes | None = None, ctype: str | None = None) -> bytes:
    headers = {"User-Agent": UA, "Referer": referer}
    if ctype:
        headers["Content-Type"] = ctype
    req = urllib.request.Request(url, data=data, headers=headers)
    return urllib.request.urlopen(req, timeout=20).read()


def from_szse(code: str, days: int) -> list[dict]:
    """深交所公告接口。返回 [{date,title,url}]"""
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    body = json.dumps({
        "seDate": [str(start), str(end)],
        "stock": [code],
        "channelCode": ["listedNotice_disc"],
        "pageSize": 100,
        "pageNum": 1,
    }).encode()
    raw = _get("http://www.szse.cn/api/disc/announcement/annList",
               "http://www.szse.cn/disclosure/listed/fixed/index.html",
               body, "application/json")
    r = json.loads(raw.decode("utf-8"))
    out = []
    for a in r.get("data") or []:
        title = (a.get("title") or "").replace("<em>", "").replace("</em>", "").strip()
        path = a.get("attachPath") or ""
        out.append({
            "date": (a.get("publishTime") or "")[:10],
            "title": title,
            "url": "http://disc.static.szse.cn/download" + path if path else "",
        })
    return out


def from_sina(code: str, days: int) -> list[dict]:
    """新浪公告列表（静态 HTML、GBK），用 Scrapling 解析。只给最近 30 条，无分页。"""
    from scrapling.parser import Selector

    url = f"http://vip.stock.finance.sina.com.cn/corp/go.php/vCB_AllBulletin/stockid/{code}.phtml"
    raw = _get(url, "https://finance.sina.com.cn/")
    page = Selector(raw.decode("gbk", "ignore"))
    cutoff = dt.date.today() - dt.timedelta(days=days)
    out = []
    for a in page.css(".datelist a"):
        href = a.attrib.get("href") or ""
        title = (a.text or "").strip()
        # 日期在 <a> 前面的文本节点里："2026-11-18&#160;"
        prev = a.xpath("./preceding-sibling::text()[1]")
        d = (prev[0].text.strip() if prev else "")[:10]
        try:
            if d and dt.date.fromisoformat(d) < cutoff:
                continue
        except ValueError:
            pass
        out.append({
            "date": d,
            "title": title,
            "url": ("http://vip.stock.finance.sina.com.cn" + href) if href.startswith("/") else href,
        })
    return out


def pdf_text(url: str, max_pages: int = 12) -> str:
    """下载并抽出公告 PDF 的正文（深交所/新浪都给 PDF 直链）。扫描件会返回空串。"""
    import io as _io

    raw = _get(url, "http://www.szse.cn/")
    if not raw.startswith(b"%PDF"):
        return ""
    try:
        from pypdf import PdfReader

        rd = PdfReader(_io.BytesIO(raw))
        parts = [(pg.extract_text() or "") for pg in rd.pages[:max_pages]]
        txt = "\n".join(parts)
        if txt.strip():
            return txt
    except Exception:
        pass
    try:
        import pdfplumber

        with pdfplumber.open(_io.BytesIO(raw)) as pdf:
            return "\n".join((p.extract_text() or "") for p in pdf.pages[:max_pages])
    except Exception:
        return ""


# 正文里真正改变判断的句子：数量、金额、时间、有没有未披露事项
SENT_KEYS = ("减持", "增持", "回购", "中标", "签订", "合同", "金额", "万股", "亿元", "万元",
             "不存在应披露而未披露", "未披露", "生产经营", "风险提示", "严重异常",
             "累计涨跌幅", "换手率", "市盈率", "经营业绩", "商誉", "诉讼", "立案")


def keylines(text: str, limit: int = 6) -> list[str]:
    """从公告正文里挑出带数字或结论的句子。"""
    norm = " ".join(text.split())
    out = []
    for s in norm.replace("\u3000", " ").split("。"):
        s = s.strip()
        if len(s) < 8:
            continue
        if any(k in s for k in ("公告编号", "本公司及董事会全体成员保证", "证券代码：", "股票交易异常波动公告 本公司")):
            continue
        if any(k in s for k in SENT_KEYS):
            if not any(c.isdigit() for c in s) and not any(k in s for k in ("不存在应披露而未披露", "风险提示")):
                continue
            out.append(s[:160])
    seen, uniq = set(), []
    for s in out:
        k = s[:24]
        if k not in seen:
            seen.add(k)
            uniq.append(s)
    return uniq[:limit]


FACT_KEYS = ("减持", "增持", "回购", "中标", "签订", "重大合同", "持股变动", "权益变动")


def fact_line(title: str, url: str) -> str:
    """给日卡用的一行硬事实：减持多少股/几个点、回购多少钱、中标多少钱。抓不到就返回空串。"""
    if not url or not any(k in title for k in FACT_KEYS):
        return ""
    t = pdf_text(url, max_pages=4)
    if not t:
        return ""
    flat = " ".join(t.split())
    import re

    if any(k in title for k in ("减持", "增持", "持股变动", "权益变动")):
        m = (re.search(r"(减持|增持)[^。]{0,30}?([\d,]{4,})\s*股", flat)
             or re.search(r"([\d,]{4,})\s*股", flat))
        r = re.search(r"占(?:公司)?总股本的?\s*([\d\.]+)\s*%", flat)
        if m:
            verb = m.group(1) if m.lastindex and m.lastindex >= 2 else ("减持" if "减持" in flat else "增持")
            shares = m.group(m.lastindex)
            pct = f"（{r.group(1)}%）" if r else ""
            return f"{verb} {shares} 股{pct}"
    if "回购" in title:
        m = re.search(r"([\d,\.]+)\s*亿?元", flat)
        if m:
            return f"回购相关金额 {m.group(0)}"
    if any(k in title for k in ("中标", "签订", "重大合同")):
        m = re.search(r"([\d,\.]+)\s*(亿元|万元)", flat)
        if m:
            return f"合同/中标金额 {m.group(0)}"
    return ""


def fetch(code: str, days: int = 30) -> list[dict]:
    code = code.strip().split(".")[-1]
    if code[:2] in ("00", "30", "20"):
        rows = from_szse(code, days)
        if rows:
            return rows
    return from_sina(code, days)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code")
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--grep", default="", help="只显示标题含该关键词的")
    ap.add_argument("--text", type=int, default=0, metavar="N",
                    help="抓最近 N 条公告的 PDF 正文并挑关键句")
    ap.add_argument("--pdf", default="", help="直接解析一个 PDF 链接")
    args = ap.parse_args()

    if args.pdf:
        t = pdf_text(args.pdf)
        if not t:
            print("[no text] 可能是扫描件，或链接不是 PDF")
            return 2
        for s in keylines(t, 12):
            print("·", s)
        return 0

    rows = fetch(args.code, args.days)
    if args.grep:
        rows = [r for r in rows if args.grep in r["title"]]
    if args.text:
        n = 0
        for r in rows:
            if not r.get("url"):
                continue
            t = pdf_text(r["url"])
            print(f"\n## {r['date']}  {r['title']}")
            if not t:
                print("   （PDF 没抽出文字：可能是扫描件）")
                continue
            ks = keylines(t)
            if not ks:
                continue
            for s in ks:
                print("  ·", s)
            n += 1
            if n >= args.text:
                break
        return 0 if n else 2
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0 if rows else 2
    print(f"{args.code} 近 {args.days} 天公告 {len(rows)} 条")
    for r in rows:
        print(f"{r['date']}  {r['title']}")
    return 0 if rows else 2


if __name__ == "__main__":
    raise SystemExit(main())
