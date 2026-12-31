#!/bin/bash
# 云端数据管道：每交易日 15:30 由 cron 调用；也可手动执行
set -u
set -a; . /etc/wx.env; set +a
cd /opt/wx || exit 1
export TZ=Asia/Shanghai
PY=/opt/wx/.venv/bin/python
echo "=== $(date '+%F %T') pipeline start ==="
$PY fetch_snap.py            || { echo "[fail] fetch_snap"; exit 1; }
$PY tools/append_hist.py     || echo "[warn] append_hist"
$PY tools/build_charts.py    || echo "[warn] build_charts"
$PY daily.py                 || echo "[warn] daily"
$PY tools/build_webdata.py --dest /opt/wx/out/webdata.json || { echo "[fail] build_webdata"; exit 1; }
$PY tools/build_webhist.py --dest-webdata /opt/wx/out/webdata.json || echo "[warn] build_webhist"
$PY tools/build_themes.py --dest-webdata /opt/wx/out/webdata.json || echo "[warn] build_themes"
$PY tools/build_sectors.py --out /opt/wx/webapp/web/data/sectors.json || echo "[warn] build_sectors"
echo "=== $(date '+%F %T') pipeline done ==="