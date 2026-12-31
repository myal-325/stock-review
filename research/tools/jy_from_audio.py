"""按一段口播音频（含 SRT 台词）把素材拼成剪映工程。

思路：音频是主线（长度决定成片），SRT 的每一句决定换镜节奏，
素材按文件名顺序循环使用，每段从素材开头截取需要的长度，
素材不够长就接着下一段素材补，直到覆盖整条音频。

用法：
  python tools/jy_from_audio.py --audio 文案.mp3 --clips "D:/素材/冬季保暖手袖套" \
      --name "冬季保暖袖套_1121" --size 1080x1920 --title "冬季保暖袖套 二合一"
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from jy_build import build, natural_dur  # noqa: E402

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}


def ffprobe_dur(path: str) -> float:
    import subprocess
    ff = os.environ.get("FFPROBE", r"C:\Users\EDY\.dsh\tools\ffmpeg\bin\ffprobe.exe")
    out = subprocess.run([ff, "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(out.stdout.strip().splitlines()[0])
    except Exception:
        return natural_dur(path, 3.0)


def parse_srt(path: str) -> list[tuple[float, float, str]]:
    txt = Path(path).read_text(encoding="utf-8", errors="replace")
    rows = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        lines = [l.strip() for l in block.splitlines() if l.strip()]
        if not lines:
            continue
        ti = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if ti is None:
            continue
        a, b = lines[ti].split("-->")
        def to_sec(s: str) -> float:
            s = s.strip().replace(",", ".")
            h, m, rest = s.split(":")
            return int(h) * 3600 + int(m) * 60 + float(rest)
        text = " ".join(lines[ti + 1:])
        rows.append((to_sec(a), to_sec(b), text))
    return rows


def collect_clips(src: str) -> list[str]:
    p = Path(src)
    if p.is_file():
        return [str(p)]
    files = [x for x in p.iterdir()
             if x.suffix.lower() in {".mp4", ".mov", ".m4v", ".png", ".jpg", ".jpeg"}]
    files.sort(key=lambda x: (len(x.stem), x.stem))
    return [str(x) for x in files]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--srt", help="默认取音频同名 .srt")
    ap.add_argument("--clips", required=True, help="素材目录或单个文件")
    ap.add_argument("--name", default="DSH_FROM_AUDIO")
    ap.add_argument("--size", default="1080x1920")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--title")
    ap.add_argument("--root", default=os.environ.get("JY_ROOT", r"D:\jianyin\JianyingPro Drafts"))
    ap.add_argument("--no-register", action="store_true")
    ap.add_argument("--min-dur", type=float, default=0.0, help="成片最短时长（秒），不足则继续铺素材")
    a = ap.parse_args()

    audio = Path(a.audio)
    srt = Path(a.srt) if a.srt else audio.with_suffix(".srt")
    if not srt.exists():
        print(f"[error] 找不到字幕 {srt}", file=sys.stderr)
        return 2

    total = ffprobe_dur(str(audio))
    segs = parse_srt(str(srt))
    clips = collect_clips(a.clips)
    if not clips:
        print("[error] 素材目录为空", file=sys.stderr)
        return 2
    print(f"[info] 音频 {total:.1f}s，台词 {len(segs)} 句，素材 {len(clips)} 个")

    # 素材时长表 + 每段游标
    info = [{"path": c, "dur": natural_dur(c, 3.0), "cur": 0.0} for c in clips]
    ci = 0
    plan: list[dict] = []

    def take(need: float) -> None:
        nonlocal ci
        guard = 0
        while need > 1e-3 and guard < 500:
            guard += 1
            if ci >= len(info):
                ci = 0
                for x in info:
                    x["cur"] = 0.0
            c = info[ci]
            avail = c["dur"] - c["cur"]
            if avail <= 1e-3:
                ci += 1
                continue
            got = min(need, avail)
            plan.append({"path": c["path"], "start": c["cur"], "dur": got, "volume": 0.0})
            c["cur"] += got
            need -= got
            if c["cur"] >= c["dur"] - 1e-3:
                ci += 1

    # 每句台词切一段（或几段素材补齐）
    prev_end = 0.0
    for (s, e, _text) in segs:
        if s > prev_end + 0.05:      # 句间空白用当前素材铺满，避免断帧
            take(s - prev_end)
        take(e - s)
        prev_end = e
    if total > prev_end:
        take(total - prev_end)

    # 成片补到最短时长：配音结束后继续用素材铺画面（默认每段 2.8 秒一个镜头）
    filled = sum(x["dur"] for x in plan)
    if a.min_dur and filled < a.min_dur:
        need = a.min_dur - filled
        print(f"[pad] 配音只到 {filled:.1f}s，补 {need:.1f}s 画面凑满 {a.min_dur:.0f}s")
        while need > 1e-3:
            step = min(2.8, need)
            take(step)
            need -= step

    spec = {
        "name": a.name,
        "width": int(a.size.split("x")[0]),
        "height": int(a.size.split("x")[1]),
        "fps": a.fps,
        "clips": plan,
        "srt": {"path": str(srt)},
        "title": a.title,
        "bgm": {"path": str(audio), "volume": 1.0},
    }
    w, h = spec["width"], spec["height"]
    print(f"[plan] {len(plan)} 段画面，画布 {w}x{h}@{a.fps}fps，音频作为主声轨 100%")
    out = build(spec, a.root, do_register=not a.no_register)
    print(f"[done] {out}")
    print("[next] 剪映里刷新工程列表即可打开；字幕已按台词自动切好，可直接改字/改样式。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
