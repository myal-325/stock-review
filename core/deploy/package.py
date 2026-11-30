"""打包云端部署包（排除大文件与密钥），跨平台可靠。

用法：python deploy/package.py
产物：wx-deploy.tar.gz
"""
from __future__ import annotations

import fnmatch
import os
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "wx-deploy.tar.gz"

# 需要打包的内容（相对路径）
INCLUDE_FILES = ["*.py", "_pool.json", "hs300.json", "out/hs300_etf.json", "data/gap_hist.json", "out/charts.json", "out/etf_quarter.json", "out/etf_names.json","out/etf_quarter.json","out/etf_names.json","out/charts.json"]
INCLUDE_DIRS = ["tools", "data/snap", "data/hist_recent", "deploy", "src", "_data", "vendor"]
INCLUDE_GLOBS = []

# 排除规则
EXCLUDE_DIRS = {"__pycache__", ".git", "tmp_video", "models", "hist10", "ffmpeg"}
EXCLUDE_EXT = {".pyc", ".bak", ".log", ".png", ".mp4", ".wav", ".zip"}


def skip(p: Path) -> bool:
    if any(part in EXCLUDE_DIRS for part in p.parts):
        return True
    if p.suffix in EXCLUDE_EXT:
        return True
    if ".bak" in p.name:
        return True
    return False


def walk():
    for pat in INCLUDE_FILES:
        for p in ROOT.glob(pat):
            if p.is_file() and not skip(p):
                yield p
    for d in INCLUDE_DIRS:
        base = ROOT / d
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if p.is_file() and not skip(p):
                yield p
    for pat in INCLUDE_GLOBS:
        for p in ROOT.glob(pat):
            if p.is_file() and not skip(p):
                yield p


def main() -> int:
    files = sorted(set(walk()))
    with tarfile.open(OUT, "w:gz") as tf:
        for p in files:
            tf.add(p, arcname=str(p.relative_to(ROOT)).replace(os.sep, "/"))
    size = OUT.stat().st_size
    print(f"打包 {len(files)} 个文件 -> {OUT} ({size/1e6:.2f} MB)")
    big = sorted(files, key=lambda x: x.stat().st_size, reverse=True)[:3]
    for p in big:
        print(f"  {p.relative_to(ROOT)} {p.stat().st_size/1e6:.2f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
