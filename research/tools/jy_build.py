"""从素材清单生成一个可被剪映打开的可编辑草稿。

用法（简单版）:
  python tools/jy_build.py --name 我的工程 --video a.mp4 b.mp4 --srt out/asr/x.srt --title "标题"

用法（spec 版）:
  python tools/jy_build.py --spec spec.json
  spec 形如:
  {
    "name": "1121复盘",
    "width": 1080, "height": 1920, "fps": 30,
    "clips": [{"path": "v.mp4", "start": 0, "dur": 20, "speed": 1.0, "volume": 1.0}],
    "srt": {"path": "x.srt", "offset": 0},
    "title": "11.19 冰点何时止",
    "bgm": {"path": "bgm.mp3", "volume": 0.3, "loop": true}
  }

说明:
- 时间单位统一用「秒」，内部转成剪映的微秒。
- 图片素材没有时长，用 --img-dur（默认 3 秒）。
- 生成后会写进剪映草稿索引 root_meta_info.json（原文件自动备份一次）。
- 剪映必须重启（或刷新工程列表）才能看到新工程；导出仍需在剪映里手动点。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import pyJianYingDraft as d

DEFAULT_ROOT = r"D:\jianyin\JianyingPro Drafts"
META = Path(os.path.expandvars(
    r"%LOCALAPPDATA%\JianyingPro\User Data\Projects\com.lveditor.draft\root_meta_info.json"))
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}


def sec(x: float) -> int:
    return int(round(float(x) * 1_000_000))


def natural_dur(path: str, img_dur: float) -> float:
    if Path(path).suffix.lower() in IMG_EXT:
        return img_dur
    m = d.VideoMaterial(path)
    return (m.duration or 0) / 1_000_000 or img_dur


def register_draft(root: str, name: str, total_sec: float) -> None:
    """把新工程补进剪映的草稿索引，否则列表里看不到它。"""
    if not META.exists():
        print(f"[warn] 没找到索引文件 {META}，跳过注册")
        return
    info = json.loads(META.read_text(encoding="utf-8"))
    ents = info.setdefault("all_draft_store", [])
    fd = os.path.join(root, name).replace("\\", "/")
    if any(str(e.get("draft_fold_path", "")).replace("\\", "/") == fd for e in ents):
        print("[meta] 已注册，跳过")
        return
    bak = META.with_suffix(".json.bak-dsh")
    if not bak.exists():
        shutil.copy2(META, bak)
    tpl = sorted(ents, key=lambda x: x.get("tm_draft_modified", 0))[-1]
    e = json.loads(json.dumps(tpl))
    now = int(time.time() * 1_000_000)
    e.update({
        "draft_name": name,
        "draft_fold_path": fd,
        "draft_root_path": root.replace("\\", "/"),
        "draft_json_file": f"{fd}/draft_content.json",
        "draft_id": str(uuid.uuid4()).upper(),
        "draft_cover": f"{fd}/draft_cover.jpg",
        "draft_timeline_materials_size": 0,
        "tm_draft_create": now,
        "tm_draft_modified": now,
        "draft_duration": sec(total_sec),
        "draft_is_invisible": False,
    })
    ents.append(e)
    META.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    print(f"[meta] 已注册（草稿总数 {len(ents)}），备份 {bak.name}")


def build(spec: dict, root: str, img_dur: float = 3.0, do_register: bool = True) -> str:
    name = spec["name"]
    w = int(spec.get("width", 1920))
    h = int(spec.get("height", 1080))
    fps = int(spec.get("fps", 30))

    folder = d.DraftFolder(root)
    script = folder.create_draft(name, w, h, fps=fps, allow_replace=True)

    tr_v = script.append_track(d.TrackSpec(d.TrackType.video, "主轨"))
    t = 0.0
    for c in spec.get("clips", []):
        path = str(Path(c["path"]).resolve())
        dur = float(c.get("dur") or natural_dur(path, img_dur))
        start = float(c.get("start") or 0)
        seg = d.VideoSegment(
            path,
            d.Timerange(sec(t), sec(dur)),
            source_timerange=d.Timerange(sec(start), sec(dur)) if start else None,
            speed=float(c.get("speed") or 1.0),
            volume=float(c.get("volume", 1.0)),
        )
        script.add_segment(seg, tr_v)
        t += dur / float(c.get("speed") or 1.0)

    bgm = spec.get("bgm") or {}
    if bgm.get("path"):
        ap_ = str(Path(bgm["path"]).resolve())
        mat = d.AudioMaterial(ap_)
        adur = min(t, (mat.duration or 0) / 1_000_000)
        if adur > 0.05:
            tr_a = script.append_track(d.TrackSpec(d.TrackType.audio, "BGM"))
            script.add_segment(
                d.AudioSegment(ap_, d.Timerange(0, sec(adur)),
                               volume=float(bgm.get("volume", 0.3))),
                tr_a,
            )
            if adur < t - 0.05:
                print(f"[audio] 音频 {adur:.1f}s 短于成片 {t:.1f}s，尾段留静音（可后期补 BGM）")

    srt = spec.get("srt") or {}
    if srt.get("path"):
        tr_s = script.append_track(d.TrackSpec(d.TrackType.text, "字幕"))
        script.import_srt(str(Path(srt["path"]).resolve()), "字幕",
                          time_offset=float(srt.get("offset") or 0))
        _ = tr_s

    if spec.get("title"):
        tr_t = script.append_track(d.TrackSpec(d.TrackType.text, "标题"))
        script.add_segment(
            d.TextSegment(str(spec["title"]), d.Timerange(sec(0.3), sec(min(4.0, t)))), tr_t)

    script.save()
    out = os.path.join(root, name)
    size = os.path.getsize(os.path.join(out, "draft_content.json"))
    print(f"[draft] {out}  ({w}x{h}@{fps}fps, {len(spec.get('clips', []))} 段, 时长 {t:.1f}s, json {size/1024:.0f}KB)")
    if do_register:
        register_draft(root, name, t)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="生成剪映可编辑草稿")
    ap.add_argument("--spec", help="JSON 规格文件")
    ap.add_argument("--name", default="DSH_" + time.strftime("%m%d_%H%M"))
    ap.add_argument("--root", default=os.environ.get("JY_ROOT", DEFAULT_ROOT))
    ap.add_argument("--size", default="1920x1080", help="宽x高，例如 1080x1920")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--video", nargs="*", default=[], help="视频/图片素材，按顺序排列")
    ap.add_argument("--srt", help="字幕文件（SRT）")
    ap.add_argument("--srt-offset", type=float, default=0.0)
    ap.add_argument("--title", help="开头标题文字")
    ap.add_argument("--bgm", help="背景音乐文件")
    ap.add_argument("--img-dur", type=float, default=3.0, help="图片素材默认时长（秒）")
    ap.add_argument("--no-register", action="store_true")
    a = ap.parse_args()

    if a.spec:
        spec = json.loads(Path(a.spec).read_text(encoding="utf-8"))
    else:
        w, _, h = a.size.lower().partition("x")
        spec = {
            "name": a.name, "width": int(w), "height": int(h), "fps": a.fps,
            "clips": [{"path": p} for p in a.video],
            "srt": {"path": a.srt, "offset": a.srt_offset} if a.srt else None,
            "title": a.title,
            "bgm": {"path": a.bgm} if a.bgm else None,
        }

    if not spec.get("clips"):
        print("[error] 没有素材：用 --video 或 spec.clips 指定", file=sys.stderr)
        return 2

    build(spec, a.root, img_dur=a.img_dur, do_register=not a.no_register)
    print("[next] 打开剪映（或刷新工程列表）即可看到新工程；导出仍需在剪映里手动点。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
