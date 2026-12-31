#!/usr/bin/env bash
# 本地打包（排除大文件与密钥）
set -e
cd "$(dirname "$0")/.."
tar czf wx-deploy.tar.gz \
  --exclude='data/hist10' --exclude='models' --exclude='tmp_video' \
  --exclude='out/*.png' --exclude='out/ticks' --exclude='.git' \
  --exclude='__pycache__' --exclude='*.bak*' \
  *.py tools/ data/snap/ out/daily_*.txt out/hs300_etf.json 2>/dev/null || true
ls -lh wx-deploy.tar.gz
