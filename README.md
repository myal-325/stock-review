# A 股复盘看板（复盘网页 + 内核）

盘后复盘的静态看板：今日大盘 6 个指数磁贴、市场宽度、国家队持仓、护盘裂口、以及一份完整的文字复盘。**不含实时行情**——每个交易日 16:00 生成一次数据，页面只读静态 JSON。

线上：<http://8.138.195.52:8899/dashboard.html>

> 本仓库从 `stock-dashboard` 拆出，只含**复盘网页与内核**；个人首页（欢迎页 / 文章 / 项目 / 设置 / 头像）在 <https://github.com/myal-325/stock-dashboard>。

## 仓库结构

```
dashboard/     # 复盘看板本体（前端 + Java 后端 + Python 取数）
site/          # 早期静态站（每交易日一份卡片 JSON/TXT），仅存档
```


盘后复盘的静态看板：今日大盘 6 个指数磁贴、市场宽度、国家队持仓、护盘裂口、以及一份完整的文字复盘。**不含实时行情**——每个交易日 16:00 生成一次数据，页面只读静态 JSON。

线上：<http://8.138.195.52:8899/>

## 架构

```
Python 取数/计算           Java 服务                Vue 3 前端
fetch_snap.py      ──┐
metrics.py           ├─→ build_webdata.py ──→ webdata.json ──→ DashServer ──→ app.js（浏览器渲染）
daily.py             │                                              │
build_charts.py    ──┘                                              └─ 静态文件：index.html / app.css / style.css
```

- **前端**：Vue 3（`vendor/vue.global.prod.js`，浏览器端 `createApp`，**无 node、无构建步骤**）
- **后端**：Java 21，仅用 JDK 自带 `com.sun.net.httpserver`，**零第三方依赖**
- **数据**：Python 脚本产出 `data/webdata.json`（约 250 KB），Java 按文件 mtime 自动热加载

## 目录

```
dashboard/
├── frontend/            # 前端（原生静态文件）
│   ├── index.html
│   ├── app.js           # Vue 应用：磁贴、图表组件、复盘文本渲染、观察两栏
│   ├── app.css          # 卡片式布局与组件样式
│   ├── style.css        # 基础视觉（颜色/字体/通用类）
│   └── vendor/vue.global.prod.js
├── backend/
│   ├── src/DashServer.java   # HTTP 服务：/api/data、/api/health、静态文件
│   └── classes/              # 编译产物（.gitignore 掉）
├── scripts/
│   └── build_webdata.py      # 生成 webdata.json（唯一数据入口）
├── data/                     # 数据（多数为生成物）
│   ├── gap_hist.json         # 护盘裂口历史
│   ├── etf_quarter.json      # ETF 季度净资产
│   ├── etf_names.json        # ETF 名称表
│   └── webdata.json          # 生成物，不入库
├── deploy/
│   ├── package.py            # 打部署包 wx-deploy.tar.gz
│   └── push_deploy.py        # 推到服务器（密码走命令行参数，不落盘）
├── archive/web_dash.py       # 早期 Python 单文件版，仅备查
└── run.cmd                   # Windows 本地一键编译 + 启动
```

## 本地运行

需要 JDK 21（本项目用 `D:\exe\jdk21\jdk-21.0.13.1+2`）与 Python 3.11+。

```bat
:: Windows
run.cmd
:: 等价于
javac -encoding UTF-8 -d backend\classes backend\src\DashServer.java
java -Xmx256m -cp backend\classes DashServer --port 8901 --web frontend --data data\webdata.json
```

打开 <http://127.0.0.1:8901/>。

服务参数：

| 参数 | 说明 |
| --- | --- |
| `--port` | 端口，默认 8899 |
| `--web` | 前端静态目录，默认 `webapp/web` |
| `--data` | 数据文件，默认 `out/webdata.json` |

## 数据

`scripts/build_webdata.py` 是唯一入口，产出 `data/webdata.json`：

| 字段 | 来源 |
| --- | --- |
| `tiles` | 指数日线：上证/深证/创业板/科创50/沪深300 走腾讯 `web.ifzq.gtimg.cn`，**北证50 走东财** `push2his.eastmoney.com`（腾讯对 `bj899050` 只返回 1 根） |
| `breadth` | 当日快照 + `metrics.compute()`：涨跌家数、中位涨幅、涨停/跌停/炸板、晋级率 |
| `charts.etf` | ETF 日/月/季持仓规模（季报净资产 + 指数推算，锚定实测值） |
| `charts.gap` | 护盘裂口（沪深300 涨跌% − 个股中位涨幅，日/月/季） |
| `card` | 当日文字复盘（`out/daily_<date>.txt`） |

更新数据：

```bash
python scripts/build_webdata.py --dest data/webdata.json
```

## 云端部署

服务器：阿里云 ECS `8.138.195.52`（2C2G，Alibaba Cloud Linux 4），JDK 21 在 `/opt/jdk21`，应用在 `/opt/wx`。

```bash
python deploy/package.py                     # 打包
python deploy/push_deploy.py 8.138.195.52 <密码> root
```

服务单元 `/etc/systemd/system/wx-web.service`：

```
ExecStart=/opt/jdk21/jdk-21.0.13.1+2/bin/java -Xmx256m -cp webapp/server/classes DashServer --port 8899 --web webapp/web --data out/webdata.json
Restart=always
```

## 定时任务

`/etc/cron.d/wx`：

```
# 每交易日 16:00 跑完整管道
0 16 * * 1-5 root bash /opt/wx/tools/run_pipeline.sh
0 18 * * 1-5 root bash /opt/wx/tools/run_lhb.sh
0 12 * * 0   root bash /opt/wx/tools/run_weekly.sh
```

`run_pipeline.sh` 依次执行：`fetch_snap.py` → `tools/append_hist.py` → `tools/build_charts.py` → `daily.py` → `tools/build_webdata.py`。前几步失败只告警，最后一步失败退出码非 0。

## 已知限制

1. **北证50 前值**依赖东财；两者都挂时该格显示「无数据」。
2. 指数日线没有成交额字段，所以磁贴只显示点位与涨跌幅（两市成交额在宽度卡）。
3. ETF 持仓份额没有公开的日频数据，曲线是「季报净资产 + 指数涨跌推算」，形态为阶梯 + 日频波动。
4. 「单只 ETF」视图已移除：原始数据按单只给的是累计口径，画出来是几十万的百分比，容易误读。

## 维护

```bash
# 本地改完前端 → 推服务器
scp frontend/app.js frontend/app.css root@8.138.195.52:/opt/wx/webapp/web/
# 改完后端 → 重新编译并重启
javac -d backend/classes backend/src/DashServer.java
systemctl restart wx-web
```

