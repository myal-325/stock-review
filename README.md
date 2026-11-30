# A 股复盘看板

盘后复盘：今日大盘 6 个指数磁贴、市场宽度、国家队持仓、护盘裂口，以及一份完整的文字复盘。
**不含实时行情**——每个交易日 16:00 生成一次数据，页面只读静态 JSON。

拆分自 `stock-dashboard`，本仓库只负责复盘项目；个人首页在 <https://github.com/myal-325/stock-dashboard>。

## 分类

```
core/                     内核（数据、计算、服务、部署）
├── backend/src/          Java 21 HTTP 服务（com.sun.net.httpserver，零第三方依赖）
├── scripts/              Python 取数与聚合（fetch_snap / metrics / daily / build_webdata …）
├── data/                 静态数据（gap_hist、etf_quarter、etf_names、webdata.json）
├── deploy/               打包与推送脚本
├── archive/              早期 Python 单文件版，仅备查
├── run.cmd               Windows 本地编译 + 启动
└── README.md             内核细节（架构图、目录、本地运行）

web/                      前端（纯静态，无构建）
├── dashboard/            复盘页面：dashboard.html + app.js/app.css/style.css/terminal.css
│   ├── vendor/           vue.global.prod.js
│   ├── assets/fonts/jbmm/  JetBrains Maple Mono 分片 183 个
│   └── icons/
└── legacy-site/          旧版静态站（每交易日一份 cards.json / card-*.txt）
```

## 仓库路径 → 服务器路径

部署时前端直接对应到 Web 根，内核不进 Web 根：

| 仓库 | 服务器 |
| --- | --- |
| `web/dashboard/*` | `/opt/wx/webapp/web/*`（含 `assets/`、`vendor/`、`icons/`） |
| `web/legacy-site/*` | 旧站目录（现网未启用） |
| `core/*` | 不在 Web 根，取数/服务端使用 |

线上：<http://8.138.195.52:8899/dashboard.html>

## 数据流

```
core/scripts/fetch_snap.py → data/snap/YYYY-MM-DD.json
core/scripts/metrics.py   → 宽度 / 封板 / 炸板 / 连板梯队
core/scripts/daily.py     → 文字复盘 + 微信推送
core/scripts/build_webdata.py → data/webdata.json（约 250 KB）
core/backend/src/DashServer.java → 静态文件 + /api/data + /api/health
```

## 本地运行

需要 JDK 21 与 Python 3.11+：

```bat
cd core
javac -encoding UTF-8 -d backend/classes backend/src/DashServer.java
java -Xmx256m -cp backend/classes DashServer --port 8901 --web ../web/dashboard --data data/webdata.json
```

打开 <http://127.0.0.1:8901/dashboard.html>。

## 定时任务（服务器）

| 时间 | 任务 |
| --- | --- |
| 每交易日 15:30 | 生成日卡并推送微信 |
| 每交易日 16:00 | 更新数据并重建 webdata.json |
| 每交易日 16:10 | 行情库增量更新 |
| 周日 12:00 | 周卡 |
| 每交易日 15:45 | 情绪退潮信号盯盘（AMBER/RED 才推） |
