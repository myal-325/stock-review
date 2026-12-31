#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""dy_fetch.py — 抓抖音单条视频（不依赖 yt-dlp 的 a_bogus 签名）。

路子：iesdouyin 的分享页是服务端渲染的，`window._ROUTER_DATA` 里直接带
`videoInfoRes.item_list[0]`，含 desc / duration / play_addr.url_list。

用法：
    python tools/dy_fetch.py <链接或视频ID> [--out tmp_video/douyin.mp4] [--cookies tools/cookies.txt]
"""
import argparse
import http.cookiejar as cj
import json
import os
import re
import sys
import urllib.request as ur

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

UA_MOBILE = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
             "Mobile/15E148 Safari/604.1")
UA_PC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def opener(cookies, ua):
    handlers = []
    if cookies and os.path.exists(cookies):
        jar = cj.MozillaCookieJar(cookies)
        try:
            jar.load(ignore_discard=True, ignore_expires=True)
        except Exception as e:
            print(f"[warn] 读 cookies 失败：{e}")
        handlers.append(ur.HTTPCookieProcessor(jar))
    op = ur.build_opener(*handlers)
    op.addheaders = [("User-Agent", ua), ("Referer", "https://www.douyin.com/")]
    return op


def video_id(src, cookies):
    m = re.search(r"(?<!\d)(\d{15,25})(?!\d)", src)
    if m:
        return m.group(1)
    # 短链（v.douyin.com/xxxx）里没有数字，先跟一次跳转
    op = opener(cookies, UA_PC)
    try:
        with op.open(src, timeout=30) as r:
            final = r.geturl()
    except Exception as e:
        raise SystemExit(f"短链跳转失败：{e}")
    print(f"[redirect] {final}")
    m = re.search(r"(?<!\d)(\d{15,25})(?!\d)", final)
    if not m:
        raise SystemExit(f"跳转后仍没有视频 ID：{final}")
    return m.group(1)


def router_data(html):
    m = re.search(r"_ROUTER_DATA\s*=\s*(\{.+?\});?\s*</script>", html, re.S)
    if not m:
        raise SystemExit("页面里没有 _ROUTER_DATA（分享页结构变了）")
    return json.loads(m.group(1))


def find_item(d):
    page = d.get("loaderData", {}).get("video_(id)/page")
    if not page:
        page = next((v for k, v in d.get("loaderData", {}).items() if "video" in k), None)
    if not page:
        raise SystemExit("loaderData 里没有 video page")
    items = (page.get("videoInfoRes") or {}).get("item_list") or []
    if not items:
        raise SystemExit("item_list 为空（可能要登录 cookie）")
    return items[0]


def download(urls, out, cookies):
    if not out.lower().endswith(".mp4"):
        out += ".mp4"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    last = None
    for i, u in enumerate(urls[:3], 1):
        try:
            op = opener(cookies, UA_MOBILE)
            with op.open(u, timeout=60) as r, open(out, "wb") as f:
                n = 0
                while True:
                    b = r.read(1 << 16)
                    if not b:
                        break
                    f.write(b)
                    n += len(b)
            print(f"[dl] 第 {i} 条地址成功，{n/1048576:.2f} MB -> {out}")
            return out
        except Exception as e:
            last = e
            print(f"[dl] 第 {i} 条失败：{e}")
    raise SystemExit(f"三条地址都失败：{last}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("--out", default=os.path.join("tmp_video", "douyin.mp4"))
    ap.add_argument("--cookies", default=os.path.join("tools", "cookies.txt"))
    a = ap.parse_args()

    vid = video_id(a.src, a.cookies)
    page = f"https://www.iesdouyin.com/share/video/{vid}/"
    html = opener(a.cookies, UA_MOBILE).open(page, timeout=30).read().decode("utf-8", "replace")
    item = find_item(router_data(html))
    desc = (item.get("desc") or "").strip()
    dur = (item.get("video") or {}).get("duration") or 0
    print(f"[meta] {vendor(item)} | {dur/1000:.1f}s")
    print(f"[desc] {desc[:200]}")
    urls = ((item.get("video") or {}).get("play_addr") or {}).get("url_list") or []
    if not urls:
        raise SystemExit("没有 play_addr")
    out = download(urls, a.out, a.cookies)
    with open(os.path.join("tmp_video", "douyin_meta.json"), "w", encoding="utf-8") as f:
        json.dump({"id": vid, "desc": desc, "duration_ms": dur, "file": out},
                  f, ensure_ascii=False, indent=1)
    print(f"[out] {out}")


def vendor(item):
    a = item.get("author") or {}
    return a.get("nickname") or "?"


if __name__ == "__main__":
    main()
