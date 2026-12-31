# -*- coding: utf-8 -*-
"""从 jsDelivr 拉取 handraw-style 的 skill 目录（GitHub 直连被墙时的替代通道）。

用法：python tools/fetch_handraw.py [版本号]
默认 1.9.1。下载 skills/handdraw-style-prompter/** 全部文件 + images/** 到
C:\\Users\\EDY\\.dsh\\skills\\handdraw-style-prompter\\images\\
"""
import json
import os
import ssl
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

VER = sys.argv[1] if len(sys.argv) > 1 else "1.9.1"
REPO = "yang0/handraw-style"
CDN = f"https://cdn.jsdelivr.net/gh/{REPO}@{VER}/"
TREE = f"https://data.jsdelivr.com/v1/packages/gh/{REPO}@{VER}"
DEST = Path.home() / ".dsh" / "skills" / "handdraw-style-prompter"

CTX = ssl._create_unverified_context()
UA = {"User-Agent": "Mozilla/5.0"}


def get(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            return urllib.request.urlopen(req, timeout=60, context=CTX).read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1 + i)
    raise last


def tree():
    d = json.loads(get(TREE))

    def walk(files, pre=""):
        out = []
        for f in files:
            if f["type"] == "directory":
                out += walk(f.get("files") or [], pre + f["name"] + "/")
            else:
                out.append(pre + f["name"])
        return out

    return walk(d.get("files") or [])


def main():
    files = tree()
    want = [p for p in files if p.startswith("skills/handdraw-style-prompter/")]
    imgs = [p for p in files if p.startswith("images/")]
    print(f"[tree] skill files={len(want)} images={len(imgs)}")
    jobs = [(p, DEST / p[len("skills/handdraw-style-prompter/"):]) for p in want]
    jobs += [(p, DEST / p) for p in imgs]

    ok = fail = 0
    t0 = time.time()

    def one(item):
        rel, dst = item
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and dst.stat().st_size > 0:
            return "skip"
        data = get(CDN + rel)
        dst.write_bytes(data)
        return "ok"

    with ThreadPoolExecutor(max_workers=16) as ex:
        futs = {ex.submit(one, it): it for it in jobs}
        for i, f in enumerate(as_completed(futs), 1):
            rel, _ = futs[f]
            try:
                r = f.result()
                ok += 1 if r == "ok" else 0
            except Exception as e:  # noqa: BLE001
                fail += 1
                print(f"  [fail] {rel}: {type(e).__name__} {e}")
            if i % 100 == 0:
                print(f"  ... {i}/{len(jobs)}  ok={ok} fail={fail}  {time.time()-t0:.0f}s")

    size = sum(p.stat().st_size for p in DEST.rglob("*") if p.is_file())
    n = sum(1 for p in DEST.rglob("*") if p.is_file())
    print(f"[done] files={n} ok={ok} fail={fail} size={size/1e6:.1f}MB in {time.time()-t0:.0f}s")
    print(f"[done] skill root: {DEST}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
