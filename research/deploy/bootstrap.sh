#!/usr/bin/env bash
# 阿里云 / 任意 systemd Linux 一次性部署：bash bootstrap.sh
# 前置：把 wx-deploy.tar.gz 放到 /root/ 下；以 root 运行。
set -euo pipefail

APP=/opt/wx
PKG=/root/wx-deploy.tar.gz
PY=$APP/.venv/bin/python

echo "[1/6] 系统包与时区"
if command -v dnf >/dev/null 2>&1; then
  dnf install -y python3.11 python3.11-pip tar gzip >/dev/null 2>&1 || dnf install -y python3 python3-pip tar gzip
else
  apt-get update -qq && apt-get install -y -qq python3 python3-venv python3-pip tar gzip
fi
timedatectl set-timezone Asia/Shanghai || true

echo "[2/6] 2G swap（2G 内存跑 pandas 有点紧）"
if ! swapon --show | grep -q swapfile; then
  fallocate -l 2G /swapfile || dd if=/dev/zero of=/swapfile bs=1M count=2048
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "[3/6] 解包到 $APP"
mkdir -p "$APP"
tar -xzf "$PKG" -C "$APP"

echo "[4/6] Python 依赖（阿里云 PyPI 镜像）"
if [ ! -x "$PY" ]; then
  command -v python3.11 >/dev/null 2>&1 && python3.11 -m venv "$APP/.venv" || python3 -m venv "$APP/.venv"
fi
"$APP/.venv/bin/pip" install -q --upgrade pip -i https://mirrors.aliyun.com/pypi/simple/
"$APP/.venv/bin/pip" install -q -r "$APP/deploy/requirements.txt" -i https://mirrors.aliyun.com/pypi/simple/

echo "[5/6] 密钥文件 /etc/wx.env"
if [ ! -f /etc/wx.env ]; then
  if [ -f "$APP/deploy/secrets.env" ]; then
    cp "$APP/deploy/secrets.env" /etc/wx.env
  else
    sed 's/=$/=请填写/' "$APP/deploy/secrets.env.example" > /etc/wx.env
  fi
  chmod 600 /etc/wx.env
  echo "  → 已生成 /etc/wx.env，记得填 FUYAO_API_KEY"
fi

mkdir -p /var/log/wx

echo "[6/6] systemd + cron"
install -m 644 "$APP/deploy/wx-dash.service" /etc/systemd/system/wx-dash.service
systemctl daemon-reload
systemctl enable --now wx-dash.service
install -m 644 "$APP/deploy/crontab.txt" /etc/cron.d/wx
systemctl enable --now crond 2>/dev/null || systemctl enable --now cron 2>/dev/null || true

IP=$(curl -s --max-time 5 http://100.100.100.200/latest/meta-data/eipv4 2>/dev/null || hostname -I | awk '{print $1}')
echo
echo "部署完成："
echo "  看板   http://${IP}:8899/"
echo "  日卡   /var/log/wx/daily.log"
echo "  密钥   /etc/wx.env（改完 systemctl restart wx-dash）"
echo "  提醒   阿里云安全组要放行 8899/TCP，否则只能内网访问"
