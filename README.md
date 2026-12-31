# yal 站点 · 复盘看板与内核

个人站点线上版：<https://myalac.xyz/>（备用 <http://8.138.195.52:8899/>）。
本仓库是 **2026-12-31 从服务器 `/opt/wx` 同步的源码与网页快照**，以服务器当前线上内容为准。

## 当前线上内容

- **个人首页** `/index.html` → `/home.html`：欢迎页、音乐播放器（`#player`）、文章、项目、关于、设置、图集；音乐页 `/music.html` 跳转到 `/home.html#player`。
- **复盘看板** `/dashboard.html`：6 大指数磁贴、市场宽度、市场结构、涨停结构、**情绪周期图**（L1 情绪分折线 + 周期位置色带）、当日主线题材/行业、资金面、国家队 ETF 持仓、文字复盘、观察名单；支持顶部日期切换（按日快照回看）、浅色/深色主题、悬停/点按/键盘读数、时间段日历选择器。
- **内容管理** `/admin.html`：文章/图集编辑、图片上传；前台通过 `/api/content` 读取，数据在服务器 `/opt/wx/out/content.json`，图片在 `/opt/wx/webapp/web/uploads/`。
- **静态数据** `web/dashboard/data/webdata.json`、`sectors.json`（页面同目录读取）；服务端 `/api/data` 由 `out/webdata.json` 提供。

## 仓库 → 服务器路径

| 仓库 | 服务器 | 说明 |
| --- | --- | --- |
| `web/dashboard/*` | `/opt/wx/webapp/web/*` | 当前线上公开静态文件（页面 + assets/fonts/icons/vendor/data） |
| `core/backend/src/DashServer.java` | `/opt/wx/webapp/server/src/DashServer.java` | Java 21 HTTP 服务：静态文件 + `/api/data`、`/api/content`、登录/上传等 |
| `core/scripts/*.py` | `/opt/wx/tools/` 与 `/opt/wx/*.py` | 复盘数据管道脚本（见 `core/README.md` 映射） |
| `core/data/*` | `/opt/wx/out/` 与 `/opt/wx/data/` | 当前数据快照（`charts.json`、`etf_*`、`gap_hist.json`、`webdata.json` 等） |
| `research/*` | `/opt/wx/*.py`、`tools/`、`src/`、`vendor/`、`deploy/` 与本地工作目录 | 研究/数据/推送/实验脚本源码备份（详见 `research/README.md`） |

## 目录

```
README.md
web/dashboard/            复盘站点 + 个人首页 + 音乐播放器 + 管理后台（纯静态，无构建）
research/                 服务器 /opt/wx 研究/数据/推送脚本 + 本地未部署脚本备份
core/
├── README.md             内核说明与文件映射
├── backend/src/          DashServer.java
├── scripts/              build_webdata / build_charts / build_webhist / build_themes /
│                         build_sectors / append_hist / fetch_snap / metrics / exact
└── data/                 当前静态数据快照
```

## 同步范围与刻意未入库内容

本次同步自服务器 `/opt/wx/webapp/web/` 与 `/opt/wx` 复盘内核，**未包含**：

- `assets/music/**`：版权音频（mp3/封面/lrc）仅服务器保留，已在 `.gitignore` 排除；播放器代码与 `music.json` 元数据在库，克隆后音乐页需服务器音频才能播放。
- 服务器 `*.bak*` 备份、`uploads/` 用户上传、`admin.pin` / `admin.salt`、`/etc/wx.env`、`cf_*` 密钥。
- 运行时数据：`data/snap/`、`data/hist_recent/`、`data/ths/`、`out/daily_*.txt`、`webdata` 历史缓存等；`core/data/` 只保留当前快照。
- 服务器研究/实验脚本已备份在 `research/`（源码，不含数据/密钥/Cookie/可执行文件）；其中 `research/local/` 收录本地比服务器更新的 3 个脚本与 18 个仅本地有的脚本，详见 `research/README.md`。

## 变更记录

- **2026-12-31**：整站同步；同日补充 `research/` 研究脚本备份（服务器 129 个文件 + 本地 21 个文件）。
- **2026-12-31**：整站同步。`web/dashboard/` 更新为 12-30 线上版（首页/音乐/管理后台/复盘新界面与情绪周期日历选择器），`core/` 更新后端、脚本与数据；移除旧 `web/legacy-site/`、根 `frontend/`、`scripts/`、`data/` 与 20261206 版旧看板文件（历史可在 git 记录中回看）。
- 2026-12-06 及更早：初始拆分与历史快照版看板。

## 线上运行（服务器）

- 服务：`wx-web.service`，`/opt/jdk21/.../java -cp /opt/wx/webapp/server/classes DashServer --port 8899 --web /opt/wx/webapp/web --data /opt/wx/out/webdata.json`。
- 数据管道：`/opt/wx/tools/run_pipeline.sh`（`fetch_snap.py` → `append_hist.py` → `build_charts.py` → `daily.py` → `build_webdata.py` → `build_webhist.py` → `build_themes.py` → `build_sectors.py`）。
- 若要在仓库内重建部分脚本，请保持 `/opt/wx` 的目录布局（`scripts/` 直接取自服务器，`ROOT` 为 `/opt/wx`，不会在仓库根直接运行）。

## 相关

- 个人首页与音乐播放器源码也已按主题整理在同账号 `stock-dashboard`（不含音频与复盘页）。
- 图床：`myal-325/pic-go`。

内容仅用于个人复盘记录与情绪观察，不构成投资建议。
