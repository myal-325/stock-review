#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""caption_strips.py — 把竖屏视频里的"烧录字幕带"按时间顺序裁出来拼成一张长图。

用途：视频没有音轨/没有字幕轨（或没配 ASR）时，靠画面上的大字字幕读内容。
一条字幕带 = 一个时刻；从上到下按时间排。

用法：
    python tools/caption_strips.py <视频> [--top 0.50] [--bottom 0.78]
                                  [--step 3] [--per 10] [--width 700]
                                  [--from 0] [--to 126] [--out tmp_video/cap]

输出：<out>/strip_01.jpg ...（每张 per 条）
"""
import argparse
import os
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FF = os.path.join(ROOT, "tools", "ffmpeg", "bin", "ffmpeg.exe")


def strip(src, outdir, tag, start, end, top, bottom, step, width, height_pct, per):
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, f"strip_{tag}.jpg")
    # 先按秒抽帧并裁剪字幕带，再用 tile 竖着叠
    vf = (f"fps=1/{step},crop=iw:ih*{height_pct:.3f}:0:ih*{top:.3f},"
          f"scale={width}:-2,tile=1x{per}:padding=0:margin=0")
    p = subprocess.run([FF, "-y", "-v", "error", "-ss", str(start), "-to", str(end),
                        "-i", src, "-vf", vf, "-frames:v", "1",
                        "-q:v", "3", out],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise SystemExit("裁条失败：" + (p.stderr or "")[:300])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--top", type=float, default=0.50)
    ap.add_argument("--bottom", type=float, default=0.78)
    ap.add_argument("--step", type=float, default=3.0)
    ap.add_argument("--per", type=int, default=10)
    ap.add_argument("--width", type=int, default=700)
    ap.add_argument("--from", dest="f", type=float, default=0.0)
    ap.add_argument("--to", dest="t", type=float, default=0.0)
    ap.add_argument("--out", default=os.path.join("tmp_video", "cap"))
    a = ap.parse_args()

    dur = a.t or probe_duration(a.video)
    h = a.bottom - a.top
    n = 0
    t0 = a.f
    files = []
    while t0 < dur:
        t1 = min(t0 + a.step * a.per, dur)
        n += 1
        f = strip(a.video, a.out, f"{n:02d}", t0, t1, a.top, a.bottom,
                  a.step, a.width, h, a.per)
        files.append((f, t0, t1))
        print(f"[strip] {f}  {t0:.0f}s-{t1:.0f}s")
        t0 = t1
    print(f"[done] {len(files)} 张")
    for f, t0, t1 in files:
        print(f"  {os.path.basename(f)} = {t0:.0f}s..{t1:.0f}s")


def probe_duration(path):
    p = subprocess.run([os.path.join(ROOT, "tools", "ffmpeg", "bin", "ffprobe.exe"),
                        "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", path],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return float((p.stdout or "0").strip())
    except ValueError:
        raise SystemExit("读时长失败")


if __name__ == "__main__":
    main()
