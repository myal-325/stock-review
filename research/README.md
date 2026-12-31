# research · 研究 / 数据 / 推送脚本备份（服务器 + 本地）

本目录是 2026-12-31 从服务器 `/opt/wx` 与本地工作目录 `D:\新建文件夹\wx` 备份的**研究、数据、推送与实验脚本**，只备份源码，不含数据、密钥、Cookie 与可执行文件。

## 目录

| 目录 | 来源 | 说明 |
| --- | --- | --- |
| `*.py`（49 个） | `/opt/wx/*.py` | 服务器根目录脚本：`daily.py` 日卡、`weekly.py` 周卡、`engine_run.py` 情绪引擎、`picks.py` 选股、`paper.py` 模拟盘、`judge_log.py` 判定、`gnc.py` / `ascend.py` 等研究脚本，以及 `im_push.py` / `resend.py` / `watch_push.py` 推送、`fetch_snap.py` / `fetch_hist*.py` / `backfill_snap.py` 取数、`lhb*.py` 龙虎榜、`oos*.py` / `backtest.py` / `sweep.py` 等回测实验 |
| `tools/` | `/opt/wx/tools/` | 工具脚本：同花顺/龙虎榜/ETF/公告/新闻/情绪面板/HMM、视频转写与字幕、图表、`build_*` 数据构建、`run_pipeline.sh` 等；含 `theme_fetch/` 同花顺客户端与 `vendor/fuyao` 相关代码 |
| `src/` | `/opt/wx/src/` | 情绪引擎核心模块：`indicators.py`、`scanner.py`、`sentiment.py` |
| `vendor/fuyao/` | `/opt/wx/vendor/fuyao/` | 同花顺 fuyao 客户端代码与 README（不含凭据） |
| `deploy/` | `/opt/wx/deploy/` | 云部署清单、bootstrap、打包/推送脚本、systemd 单元与 `secrets.env.example` 模板（不含真实密钥） |
| `local/`（21 个） | `D:\新建文件夹\wx\*.py` | **本地比服务器更新的 3 个**（`paper.py`、`picks.py`、`resend.py`）与**仅本地有的 18 个**研究/运维脚本（`watchdog.py`、`tradeday.py`、`hot_news.py`、`intraday.py`、`sector_hot.py`、`sector_src.py`、`auction_test.py`、`fetch_auction.py`、`stress_s20.py`、`st_test.py`、`gap_next_test.py`、`gh_watch.py`、`deploy_gnc.py`、`tmp_*.py` 等）；这些未部署到服务器 |

## 说明 / 边界

- 本目录是**源码备份**：脚本按服务器 `/opt/wx` 的目录结构摆放，运行时依赖 `/opt/wx/data`、`/opt/wx/out`、`/etc/wx.env`、`~/.dsh` 等；克隆到本地后不能直接整体运行。
- `local/paper.py`、`local/picks.py`、`local/resend.py` 为本地较新版本（2026-12-01 / 12-21），比服务器上的旧版本新；其余 46 个服务器根目录脚本与本地一致。
- **未备份**：`tools/cookies.txt`、`tools/ck_ff.txt`（站点 Cookie）、`yt-dlp.exe`、`__pycache__`、`*.bak*`、`tools/` 中的 bridge 启动批处理、运行时数据 `data/`、`out/`、`backup/`、`.venv/`、`webapp/`（另有 `web/` 与 `core/`）。
- `local/deploy_gnc.py` 原文件含硬编码服务器密码，已改为读取环境变量 `WX_SSH_PASS`，其余未改；`deploy/push_deploy.py` 本身即走环境变量 / 命令行参数。
- 未发现其他硬编码 token / API Key / 密码；`tools/gh_device_login.py`、`tools/dump_session.py` 等只含 GitHub OAuth 设备登录逻辑与本地会话读取逻辑，凭据不在脚本内。

## 常用入口

- 日卡：`daily.py`（每交易日 15:30，推微信）；周卡：`weekly.py`（周日 12:00）。
- 数据管道：`tools/run_pipeline.sh`（调用 `fetch_snap.py` → `tools/append_hist.py` → `tools/build_charts.py` → `daily.py` → `tools/build_webdata.py` → `tools/build_webhist.py` → `tools/build_themes.py` → `tools/build_sectors.py`）。
- 模拟盘：`paper.py --init 20000` / `--status` / `--buy` / `--sell`；观察名单/选股：`picks.py`；龙虎榜：`lhb_watch.py` / `tools/lhb_track.py`。
