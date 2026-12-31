#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""vsheet.py — 把视频切成"一格一个镜头"的宫格图，外加时间码清单。

用法：
    python tools/vsheet.py <本地文件 | http链接> [--out 目录] [--cols 6] [--rows 4]
                           [--scene 0.30] [--height 320] [--cookies cookies.txt]

输出：
    <out>/<name>_sheet.png    宫格图（读这一张就够）
    <out>/<name>_sheet.txt    每个格子的时间码（第N格 = 起-止 秒）

依赖：ffmpeg / ffprobe 在 tools/ffmpeg/bin（本仓库自带）；
      链接下载用 yt-dlp（pip --user 装在 %APPDATA%\\Python\\...\\Scripts）。
"""
import argparse
import os
import re
import shutil
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FF = os.path.join(ROOT, "tools", "ffmpeg", "bin", "ffmpeg.exe")
FP = os.path.join(ROOT, "tools", "ffmpeg", "bin", "ffprobe.exe")
YTDLP = os.path.expandvars(r"%APPDATA%\Python\Python313\Scripts\yt-dlp.exe")


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", **kw)


def fetch(url, outdir, cookies=None):
    """链接 → 本地 mp4。返回文件路径。"""
    os.makedirs(outdir, exist_ok=True)
    tmpl = os.path.join(outdir, "%(id)s.%(ext)s")
    cmd = [YTDLP, "--no-playlist", "--ffmpeg-location", FF,
           "-f", "bv*[height<=720]+ba/b[height<=720]",
           "--merge-output-format", "mp4", "-o", tmpl]
    if cookies:
        cmd += ["--cookies", cookies]
    cmd.append(url)
    p = run(cmd, timeout=900)
    if p.returncode != 0:
        tail = (p.stderr or "").strip().splitlines()[-6:]
        raise SystemExit("yt-dlp 失败：\n  " + "\n  ".join(tail))
    # 找最新生成的 mp4
    mp4s = [os.path.join(outdir, f) for f in os.listdir(outdir) if f.endswith(".mp4")]
    if not mp4s:
        raise SystemExit("yt-dlp 没产出 mp4")
    return max(mp4s, key=os.path.getmtime)


def probe(path):
    p = run([FP, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", path])
    if p.returncode != 0:
        raise SystemExit("ffprobe 失败：" + (p.stderr or "")[:300])
    import json
    d = json.loads(p.stdout)
    v = next((s for s in d.get("streams", []) if s.get("codec_type") == "video"), None)
    if not v:
        raise SystemExit("这个文件没有视频轨")
    dur = float(d.get("format", {}).get("duration") or v.get("duration") or 0)
    return dur, v.get("width"), v.get("height")


def scenes(path, threshold):
    """用 ffmpeg 的 scene 分数找切点，返回时间点列表（秒）。

    showinfo 在 -v info 下才输出；metadata=print 要写文件，
    沙箱里会报 Permission denied，所以这里只解析 showinfo 的 stderr。
    """
    p = run([FF, "-v", "info", "-i", path, "-vf",
             f"select='gt(scene,{threshold})',showinfo", "-an", "-f", "null", "-"])
    ts = []
    for line in (p.stderr or "").splitlines():
        if "showinfo" not in line:
            continue
        m = re.search(r"pts_time:([0-9.]+)", line)
        if m:
            ts.append(float(m.group(1)))
    return sorted(set(ts))


def sheet(path, outdir, name, cols, rows, threshold, cell_h, ts):
    os.makedirs(outdir, exist_ok=True)
    limit = cols * rows
    keep = ts[:limit] if ts else []
    png = os.path.join(outdir, f"{name}_sheet.png")
    # 只取切点帧；切点不足时按均匀间隔补
    if keep:
        expr = "+".join(f"eq(n,0)" for _ in []) or None
        # 用 select 表达式精确命中这些时刻附近的第一帧
        times = ",".join(str(round(t, 3)) for t in keep)
        vf = (f"select='gt(scene,{threshold})',scale=-2:{cell_h},"
              f"tile={cols}x{rows}")
        p = run([FF, "-y", "-v", "error", "-i", path,
                 "-vf", vf, "-frames:v", "1", "-q:v", "3", png])
    else:
        dur = probe(path)[0] or 1
        step = max(dur / limit, 0.2)
        vf = f"fps=1/{step:.4f},scale=-2:{cell_h},tile={cols}x{rows}"
        p = run([FF, "-y", "-v", "error", "-i", path,
                 "-vf", vf, "-frames:v", "1", "-q:v", "3", png])
    if p.returncode != 0 or not os.path.exists(png):
        raise SystemExit("拼图失败：" + (p.stderr or "")[:300])
    txt = os.path.join(outdir, f"{name}_sheet.txt")
    with open(txt, "w", encoding="utf-8") as f:
        f.write(f"# {name} 每格一个镜头（阈值 {threshold}），共 {len(keep) or limit} 格\n")
        for i, t in enumerate(keep or [], 1):
            r, c = divmod(i - 1, cols)
            f.write(f"第{i}格（第{r+1}行第{c+1}列）= {t:7.2f}s\n")
    return png, txt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--out", default=os.path.join(ROOT, "tmp_video"))
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--rows", type=int, default=4)
    ap.add_argument("--scene", type=float, default=0.30)
    ap.add_argument("--height", type=int, default=320)
    ap.add_argument("--cookies", default="")
    a = ap.parse_args()

    src = a.input
    if src.startswith("http"):
        print(f"[fetch] {src}")
        src = fetch(src, a.out, a.cookies or None)
        print(f"[fetch] -> {src}")
    name = os.path.splitext(os.path.basename(src))[0]
    dur, w, h = probe(src)
    print(f"[probe] {dur:.2f}s {w}x{h}")
    ts = scenes(src, a.scene)
    print(f"[scene] 切点 {len(ts)} 个（阈值 {a.scene}）")
    png, txt = sheet(src, a.out, name, a.cols, a.rows, a.scene, a.height, ts)
    print(f"[out]   {png}")
    print(f"[out]   {txt}")


if __name__ == "__main__":
    main()
