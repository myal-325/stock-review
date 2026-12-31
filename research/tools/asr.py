#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""asr.py — 本地听音（faster-whisper / CTranslate2），不联网、不要 key。

用法：
    python tools/asr.py <音视频文件> [--model models/fw-small] [--lang zh]
                       [--out out/asr] [--prompt "冰点 炸板 晋级 连板 ..."]

输出：
    <out>/<name>.txt   纯文本（按句）
    <out>/<name>.srt   带时间码（可以直接给插件的 transcriptFile）

首次用要模型目录（config.json + model.bin + tokenizer.json + vocabulary.txt），
本仓库里已放在 models/fw-small。
"""
import argparse
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def fmt_ts(sec):
    h = int(sec // 3600)
    m = int(sec % 3600 // 60)
    s = sec % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}".replace(".", ",")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--model", default=os.path.join("models", "fw-small"))
    ap.add_argument("--lang", default="zh")
    ap.add_argument("--out", default=os.path.join("out", "asr"))
    ap.add_argument("--prompt", default="")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--compute", default="int8")
    a = ap.parse_args()

    from faster_whisper import WhisperModel
    import numpy as np
    import subprocess
    import tempfile

    # 自己用 ffmpeg 解成 16k 单声道 f32，避开 faster-whisper 对 PyAV 版本的依赖
    tmp = os.path.join("tmp_video", "_asr")
    os.makedirs(tmp, exist_ok=True)
    raw = os.path.join(tmp, "a.f32")
    ff = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "tools", "ffmpeg", "bin", "ffmpeg.exe")
    p = subprocess.run([ff, "-y", "-v", "error", "-i", a.input, "-vn",
                        "-ac", "1", "-ar", "16000", "-f", "f32le", raw],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise SystemExit("ffmpeg 解音失败：" + (p.stderr or "")[:300])
    audio = np.fromfile(raw, dtype=np.float32)
    dur = len(audio) / 16000

    t0 = time.time()
    model = WhisperModel(a.model, device=a.device, compute_type=a.compute)
    segs, info = model.transcribe(
        audio,
        language=a.lang,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400},
        initial_prompt=a.prompt or None,
        beam_size=5,
        condition_on_previous_text=False,
    )
    os.makedirs(a.out, exist_ok=True)
    name = os.path.splitext(os.path.basename(a.input))[0]
    txt_path = os.path.join(a.out, f"{name}.txt")
    srt_path = os.path.join(a.out, f"{name}.srt")
    lines, srt = [], []
    for i, s in enumerate(segs, 1):
        text = (s.text or "").strip()
        if not text:
            continue
        lines.append(text)
        srt.append(f"{i}\n{fmt_ts(s.start)} --> {fmt_ts(s.end)}\n{text}\n")
        print(f"[{s.start:6.1f}-{s.end:6.1f}] {text}")
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(f"# {name}  语言={a.lang}  模型={a.model}  用时 {time.time()-t0:.1f}s\n")
        f.write("".join(lines))
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt))
    print(f"\n[out] {txt_path}  ({len(lines)} 句)")
    print(f"[out] {srt_path}")
    print(f"[time] {time.time()-t0:.1f}s  音频 {dur:.1f}s")


if __name__ == "__main__":
    main()
