"""去掉口播音频中间的停顿（空口），并把 SRT 时间轴一起平移。

用法：
  python tools/audio_trim.py --audio 文案.mp3 --srt 文案.srt \
      --out-audio out/audio/clean.mp3 --out-srt out/audio/clean.srt

原理：ffmpeg silencedetect 找出静音区间 → 计算要保留的片段（每句前后各留 80ms 余量）
→ 用 filter_complex 拼接 → 同时把 SRT 每一行的时间戳按"已删掉的总时长"平移。
"""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

FFMPEG = os.environ.get("FFMPEG", r"C:\Users\EDY\.dsh\tools\ffmpeg\bin\ffmpeg.exe")
FFPROBE = os.environ.get("FFPROBE", r"C:\Users\EDY\.dsh\tools\ffmpeg\bin\ffprobe.exe")


def dur_of(path: str) -> float:
    out = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(out.stdout.strip().splitlines()[0])


def detect_silence(path: str, noise_db: int = -30, min_s: float = 0.25):
    out = subprocess.run([FFMPEG, "-hide_banner", "-i", path,
                          "-af", f"silencedetect=noise={noise_db}dB:d={min_s}",
                          "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    text = out.stderr or ""
    if not text:
        print("[error] ffmpeg 没有输出信息，无法检测静音", file=sys.stderr)
        return []
    starts = [float(m) for m in re.findall(r"silence_start: ([\d.]+)", text)]
    ends = [float(m) for m in re.findall(r"silence_end: ([\d.]+)", text)]
    return list(zip(starts, ends))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio", required=True)
    ap.add_argument("--srt", required=True)
    ap.add_argument("--out-audio", required=True)
    ap.add_argument("--out-srt", required=True)
    ap.add_argument("--noise-db", type=int, default=-30)
    ap.add_argument("--min-sil", type=float, default=0.25)
    ap.add_argument("--keep-pad", type=float, default=0.10, help="每句前后保留的呼吸声（秒）")
    a = ap.parse_args()

    total = dur_of(a.audio)
    sil = detect_silence(a.audio, a.noise_db, a.min_sil)
    print(f"[info] 音频 {total:.2f}s，静音 {len(sil)} 段，合计 {sum(e - s for s, e in sil):.2f}s")

    # 要保留的区间 = 整段减去静音（两侧各留 keep_pad）
    keep: list[tuple[float, float]] = []
    cur = 0.0
    for s, e in sil:
        s2, e2 = s + a.keep_pad, e - a.keep_pad
        if e2 > s2:
            if s2 > cur:
                keep.append((cur, s2))
            cur = max(cur, e2)
    if cur < total:
        keep.append((cur, total))
    keep = [(round(s, 3), round(e, 3)) for s, e in keep if e - s > 0.05]
    new_total = sum(e - s for s, e in keep)
    print(f"[plan] 保留 {len(keep)} 段，去空洞后 {new_total:.2f}s（砍掉 {total - new_total:.2f}s）")

    # 渲染拼接后的音频
    Path(a.out_audio).parent.mkdir(parents=True, exist_ok=True)
    parts, labels = [], []
    for i, (s, e) in enumerate(keep):
        parts.append(f"[0:a]atrim=start={s}:end={e},asetpts=PTS-STARTPTS[p{i}]")
        labels.append(f"[p{i}]")
    graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(keep)}:v=0:a=1[out]"
    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error", "-i", a.audio,
           "-filter_complex", graph, "-map", "[out]", "-c:a", "libmp3lame", "-q:a", "2", a.out_audio]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-800:], file=sys.stderr)
        return 1

    # SRT 平移：t_new = t_old - 之前删掉的累计时长
    def map_t(t: float) -> float:
        removed = 0.0
        for s, e in sil:
            cut_start, cut_end = s + a.keep_pad, e - a.keep_pad
            if cut_end <= cut_start:
                continue
            if t <= cut_start:
                break
            removed += (min(t, cut_end) - cut_start)
            if t < cut_end:
                break
        return max(0.0, t - removed)

    def fmt(t: float) -> str:
        ms = int(round(t * 1000))
        h, ms = divmod(ms, 3600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    src = Path(a.srt).read_text(encoding="utf-8", errors="replace")
    out_blocks, idx = [], 0
    for block in re.split(r"\n\s*\n", src.strip()):
        lines = [l for l in block.splitlines() if l.strip()]
        ti = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if ti is None:
            continue
        t0s, t1s = lines[ti].split("-->")

        def parse(x: str) -> float:
            x = x.strip().replace(",", ".")
            h, m, rest = x.split(":")
            return int(h) * 3600 + int(m) * 60 + float(rest)

        n0, n1 = map_t(parse(t0s)), map_t(parse(t1s))
        if n1 - n0 < 0.25:      # 被切得只剩一个点，补到 0.6s
            n1 = n0 + 0.6
        idx += 1
        out_blocks.append(f"{idx}\n{fmt(n0)} --> {fmt(n1)}\n" + "\n".join(lines[ti + 1:]))
    Path(a.out_srt).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out_srt).write_text("\n\n".join(out_blocks) + "\n", encoding="utf-8")
    print(f"[out] {a.out_audio}  {new_total:.2f}s")
    print(f"[out] {a.out_srt}  {idx} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
