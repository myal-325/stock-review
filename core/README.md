# core · 复盘服务端内核（服务器快照）

本目录是服务器 `/opt/wx` 中与复盘站点直接相关的源码/数据快照，更新于 **2026-12-31**。

## 文件映射

| 仓库 | 服务器 | 说明 |
| --- | --- | --- |
| `backend/src/DashServer.java` | `/opt/wx/webapp/server/src/DashServer.java` | Java 21 HTTP 服务（JDK 自带 httpserver，零第三方依赖）：静态文件、`/api/data`、`/api/content`、登录/上传、图片删除 |
| `scripts/build_webdata.py` | `/opt/wx/tools/build_webdata.py` | 生成 `out/webdata.json`（磁贴/宽度/图表/卡片/日期） |
| `scripts/build_charts.py` | `/opt/wx/tools/build_charts.py` | 生成 `out/charts.json`（护盘裂口、ETF 持仓规模） |
| `scripts/build_webhist.py` | `/opt/wx/tools/build_webhist.py` | 按日历史快照 `hist` 写入 `webdata.json`（顶部日期切换） |
| `scripts/build_themes.py` | `/opt/wx/tools/build_themes.py` | 当日主线题材（同花顺涨停原因）写入 `webdata.json` |
| `scripts/build_sectors.py` | `/opt/wx/tools/build_sectors.py` | 生成 `webapp/web/data/sectors.json`（行业板块） |
| `scripts/append_hist.py` | `/opt/wx/tools/append_hist.py` | 追加 `data/hist_recent/` 日频数据 |
| `scripts/fetch_snap.py` | `/opt/wx/fetch_snap.py` | 收盘快照抓取（腾讯行情） |
| `scripts/metrics.py` | `/opt/wx/metrics.py` | 市场宽度/封板/连板/晋级率等指标 |
| `scripts/exact.py` | `/opt/wx/exact.py` | 按交易所涨跌停价精确判定封板 |
| `data/charts.json` | `/opt/wx/out/charts.json` | 当前图表数据 |
| `data/etf_names.json`、`etf_quarter.json` | `/opt/wx/out/` | ETF 名称与季报净资产 |
| `data/gap_hist.json` | `/opt/wx/data/gap_hist.json` | 护盘裂口历史 |
| `data/webdata.json` | `/opt/wx/out/webdata.json` | 当前完整数据包（含 `hist`、`themes`、`sectorStocks`，约 500 KB；`/api/data` 使用它） |
| `data/index_daily.json` | 本地构建缓存 | 指数日线缓存（构建图表时使用） |

> 旧版本仓库根部的 `frontend/`、`scripts/`、`data/` 是 12-06 版临时结构，已在 2026-12-31 同步时移除；旧看板归档 `web/legacy-site/` 也已移除，可在 git 历史中查看。

## 线上运行方式

服务器目录 `/opt/wx`，Python 虚拟环境 `/opt/wx/.venv`，JDK 在 `/opt/jdk21`。

```bash
# 定时任务 /opt/cron.d/wx 触发
bash /opt/wx/tools/run_pipeline.sh      # 每交易日 15:30：抓快照 → 指标/图表 → 日卡 → webdata → 历史/题材/板块
```

`run_pipeline.sh` 当前顺序：`fetch_snap.py` → `tools/append_hist.py` → `tools/build_charts.py` → `daily.py` → `tools/build_webdata.py --dest out/webdata.json` → `tools/build_webhist.py` → `tools/build_themes.py` → `tools/build_sectors.py --out webapp/web/data/sectors.json`。

`scripts/` 只放复盘数据构建相关脚本（保留服务器原路径风格，`ROOT = 父目录`，不在仓库根直接运行）；`daily.py`、`weekly.py`、`engine_run.py`、`judge_log.py`、`picks.py`、`paper.py`、`im_push.py` 等全部日卡/策略/推送/研究脚本已备份到仓库根目录 `research/`（见 `research/README.md`）。

## 服务与安全

- 服务单元：`wx-web.service`（`ExecStart=/opt/jdk21/jdk-21.0.13.1+2/bin/java -Xmx256m -cp webapp/server/classes DashServer --port 8899 --web webapp/web --data out/webdata.json`）。
- 管理后台口令：服务器 `/opt/wx/out/admin.pin`（600；首次启动自动生成，`admin.pin` + `admin.salt` 一起删除并重启即重置）；内容数据 `/opt/wx/out/content.json`。
- 密钥在 `/etc/wx.env`、`/opt/wx/cf_*`，均未入库。

旧版完整说明（架构/数据口径/已知限制）见 git 历史中 2026-12-06 版 `core/README.md`。
