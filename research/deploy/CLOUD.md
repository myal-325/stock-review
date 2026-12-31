# 云部署清单（盘后复盘看板 + 实时大盘）

## 1. 先量一下要搬什么

| 东西 | 大小 | 云端需要吗 |
|---|---|---|
| `*.py` + `tools/*.py` | 948 KB | 要 |
| `data/snap/*.json` | 每天 1.3 MB | 要（保留最近 60 天就够） |
| `data/hist10/*.jsonl` | 403 MB | 只有历史统计/回测用，可后传 |
| `out/daily_*.txt` | 每张 4–8 KB | 要（看板的历史卡） |
| `models/fw-small` | 464 MB | 不要（视频转写在本地跑） |
| `D:/exe/marketdb/market.duckdb` | 十几 GB | 不要（HMM 重训在本地） |
| `_pool.json`（5224 只股票池） | 几百 KB | 要，从 `D:\sc\...\_pool.json` 拷进仓库 |

第三方依赖：`requests pandas numpy matplotlib duckdb`，公告模块另需 `beautifulsoup4 lxml`。

## 2. 三个方案

| 方案 | 成本 | 实时行情 | 维护量 | 适合 |
|---|---|---|---|---|
| **A. 云服务器**（腾讯云轻量 2C2G，国内节点） | ¥50–90/月 | 能 | 中 | 想彻底不依赖家里电脑 |
| **B. 家里电脑 + Cloudflare Tunnel** | ¥0 | 能 | 低 | 只给自己看，电脑常开 |
| **C. GitHub Actions + Pages** | ¥0 | **不能**（最小 5 分钟延迟） | 极低 | 只要盘后复盘存档 |

我的建议：先上 **B**，今天就能通、零成本；确认天天用再考虑 A。

## 3. 方案 B（推荐先做）：家里这台 + 免费隧道

```bash
# 1) 装 cloudflared（Windows 版，一个 exe）
winget install --id Cloudflare.cloudflared

# 2) 起隧道（会给你一个 https://xxx.trycloudflare.com 的临时域名）
cloudflared tunnel --url http://127.0.0.1:8899
```

- 优点：不迁移数据、不改代码、手机 4G 也能看
- 缺点：临时域名重启会变；要固定域名得把域名 NS 托管到 Cloudflare（免费），再建 named tunnel
- 电脑关机就没了

## 4. 方案 A：买云服务器，把看板搬过去

### 4.1 选机器
- 腾讯云轻量应用服务器 / 阿里云 ECS，**2 核 2G、系统盘 40G、Ubuntu 22.04**
- 国内节点（上海/广州）：访问 `qt.gtimg.cn` 延迟 10–30 ms
- 安全组放行：22（SSH）、8899（看板）；要 HTTPS 再加 80/443

### 4.2 打包上传

```bash
# 本地打包（排除大文件和密钥）
tar czf wx-deploy.tar.gz \
  --exclude='data/hist10' --exclude='models' --exclude='tmp_video' \
  --exclude='out/*.png' --exclude='out/ticks' --exclude='.git' \
  *.py tools/ data/snap/ out/daily_*.txt out/hs300_etf.json

scp wx-deploy.tar.gz ubuntu@<公网IP>:~
```

### 4.3 服务器上装环境

```bash
sudo apt update && sudo apt install -y python3.11 python3.11-venv python3-pip
mkdir -p /opt/wx && cd /opt/wx && tar xzf ~/wx-deploy.tar.gz
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

`requirements.txt`：
```
requests
pandas
numpy
matplotlib
duckdb
beautifulsoup4
lxml
```

### 4.4 systemd 常驻看板

`/etc/systemd/system/wx-dash.service`：
```ini
[Unit]
Description=wx dashboard
After=network.target

[Service]
WorkingDirectory=/opt/wx
ExecStart=/opt/wx/.venv/bin/python tools/web_dash.py --host 0.0.0.0 --port 8899
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```
```bash
sudo systemctl enable --now wx-dash
```

### 4.5 定时任务（cron）

```cron
# 每个交易日 15:30 抓快照 + 生成日卡（UTC+8 需设 TZ=Asia/Shanghai）
30 15 * * 1-5 cd /opt/wx && TZ=Asia/Shanghai .venv/bin/python fetch_snap.py && TZ=Asia/Shanghai .venv/bin/python daily.py
# 每个交易日 18:00 龙虎榜跟踪
0 18 * * 1-5 cd /opt/wx && TZ=Asia/Shanghai .venv/bin/python tools/lhb_track.py --push
# 周日 12:00 周卡
0 12 * * 0 cd /opt/wx && TZ=Asia/Shanghai .venv/bin/python weekly.py
```

### 4.6 推送要换

云上没有 Windows 微信，`im_push.py` 那条路走不通（它依赖本机 DSH-IM 的 `state.json` 和 context token）。

替代方案（都是 HTTP POST，改十几行就能接）：
- **Server 酱 Turbo**：`https://sctapi.ftqq.com/<SENDKEY>.send`，免费额度够每天几张卡
- **Bark（iOS）**：`https://api.day.app/<KEY>/标题/正文`
- **企业微信群机器人**：`https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=<KEY>`，支持 markdown

### 4.7 域名 / HTTPS
- **不备案**：只能用 `http://<公网IP>:8899`，或者套 Cloudflare（域名在境外 NS，走灰云不备案）
- **要备案**：域名解析到国内机器 + 阿里云/腾讯云备案（7–20 天），之后 nginx + certbot 上 HTTPS

## 5. 上云前要知道的坑

1. **接口可能限流**：`qt.gtimg.cn` 对云机房 IP 的容忍度比家宽低，5224 只/0.7 秒的节奏要降到 2–3 秒一档，先压测
2. **同花顺 key**：`~/.fuyao_key` 要放到云端环境变量，别写进代码；这 key 有调用配额
3. **别把 A 股数据公开**：看板默认无鉴权，公网暴露等于谁都能看，建议加 HTTP Basic Auth 或只走隧道
4. **云上没有 `marketdb` 和 `hist10`**：日卡里依赖历史统计的段落（晋级率历史、相似形态）会退化，要么上传 403 MB 的 `hist10`，要么接受降级
5. **时区**：服务器默认 UTC，cron 里务必 `TZ=Asia/Shanghai`
