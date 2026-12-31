# -*- coding: utf-8 -*-
"""按同花顺「涨停原因」标签，生成当日主线题材（细分概念，如光模块/CPO、人形机器人、网络安全）。

数据来源：同花顺 fuyao limit-up-pool（含 limit_up_reason / continue_day_cnt），按页拉全。
输出：out/theme_pools/<date>.json（原始池缓存）+ 合并进 out/webdata.json 的 themes 字段。

用法：
    python tools/build_themes.py --dest-webdata /opt/wx/out/webdata.json
    python tools/build_themes.py --refresh --dest-webdata ...   # 强制重拉全部日期
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, re, subprocess, sys, time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "out")
TOP_N = 10            # 每题保留前 N 个题材（按涨停家数）
MIN_COUNT = 2         # 少于 2 只的题材不算主线

# ---------------- 同花顺涨停池抓取 ----------------
def api_key() -> str:
    for name in ("HITHINK_FINANCE_API_KEY", "FUYAO_API_KEY"):
        v = os.environ.get(name, "").strip()
        if v:
            return v
    for p in (os.path.expanduser("~/.fuyao_key"), "/root/.fuyao_key"):
        try:
            if os.path.exists(p):
                v = open(p, encoding="utf-8").read().strip()
                if v:
                    return v
        except OSError:
            pass
    envp = "/etc/wx.env"
    if os.path.exists(envp):
        try:
            for line in open(envp, encoding="utf-8", errors="ignore"):
                line = line.strip()
                if line.startswith(("HITHINK_FINANCE_API_KEY=", "FUYAO_API_KEY=")):
                    v = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if v:
                        return v
        except OSError:
            pass
    raise SystemExit("no fuyao api key (env HITHINK_FINANCE_API_KEY / ~/.fuyao_key / /etc/wx.env)")


def date_ms(date: str) -> str:
    d = dt.datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))
    return str(int(d.timestamp() * 1000))


def fetch_pool(date: str, fuyao: str, cache_dir: str, refresh: bool = False) -> dict | None:
    path = os.path.join(cache_dir, date + ".json")
    if os.path.exists(path) and not refresh:
        try:
            d = json.load(open(path, encoding="utf-8"))
            if d.get("items") and len(d["items"]) >= int(d.get("total") or 0):
                return d
        except (OSError, ValueError):
            pass
    key = api_key()
    env = dict(os.environ, HITHINK_FINANCE_API_KEY=key, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    ms = date_ms(date)
    items, total, page = [], 0, 1
    while page <= 10:
        cmd = [sys.executable, fuyao, "--compact", "limit-up-pool", "--date-ms", ms,
               "--page", str(page), "--size", "200", "--sort-field", "last_price", "--sort-dir", "desc"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=90)
        except Exception as exc:
            print("[themes] %s page %d failed: %s" % (date, page, exc)); break
        if p.returncode != 0 or not (p.stdout or "").strip():
            print("[themes] %s page %d empty: %s" % (date, page, (p.stderr or "").strip()[-200:])); break
        try:
            j = json.loads(p.stdout)
        except ValueError:
            print("[themes] %s page %d bad json" % (date, page)); break
        got = j.get("item") or []
        total = int((j.get("pagination") or {}).get("total") or total or 0)
        items += got
        if not got or (total and len(items) >= total) or (not total and len(got) < 200):
            break
        page += 1
    # 去重（按 thscode）
    seen, uniq = set(), []
    for it in items:
        code = str(it.get("thscode") or it.get("code") or "")
        if not code or code in seen:
            continue
        seen.add(code)
        uniq.append({
            "code": code, "name": it.get("name") or "",
            "reason": (it.get("limit_up_reason") or "").strip(),
            "board": int(it.get("continue_day_cnt") or 1),
            "seal_money": it.get("seal_money"),
            "first_time": it.get("first_limit_time") or it.get("first_seal_time") or it.get("limit_up_time"),
        })
    if not uniq:
        return None
    d = {"date": date, "total": total or len(uniq), "items": uniq}
    os.makedirs(cache_dir, exist_ok=True)
    json.dump(d, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print("[themes] fetched %s total=%s items=%d" % (date, d["total"], len(uniq)))
    return d


# ---------------- 题材归并规则（有序，先命中先用） ----------------
RULES = [
 ("光模块/CPO", r"光模块|CPO|光通信|光芯片|光器件|光引擎|光互连|无源光|高速光|硅光|1\.6T|光纤|光缆|激光通信|高功率激光芯片|磷化铟|薄膜铌酸锂"),
 ("人形机器人", r"机器人|灵巧手|关节模组|关节电机|减速器|滚珠丝杠|行星滚柱丝杠|丝杠|电子皮肤|六维力传感器|空心杯电机|微型传动|精密传动|精密减速器|伺服系统|运动控制|无框电机|线性驱动|电机轴|轴承保持架|小模数齿轮|宇树|优必选|智元|尼得科"),
 ("网络安全", r"网络安全|数据安全|AI安全|信息安全|商用密码|抗量子密码|后量子密码|量子密码|量子安全|量子数据专线|安全芯片|数字身份安全|安全网关|金融安全|金融支付安全|低空安全|卫星互联网安全|安防|AI视频监控"),
 ("华为昇腾", r"华为|昇腾|鸿蒙|欧拉"),
 ("算力租赁", r"算力租赁|算力出租"),
 ("液冷", r"液冷"),
 ("PCB", r"PCB|覆铜板|HDI|电子布"),
 ("AI服务器", r"AI服务器|服务器电源"),
 ("数据中心", r"数据中心|IDC|东数西算"),
 ("半导体设备", r"半导体设备|半导体装备|半导体附属装备|半导体设备零部件|半导体封装装备|半导体检测|测试分选机|薄膜沉积|HBM设备|离子注入机"),
 ("光刻机", r"光刻机"),
 ("光刻胶", r"光刻胶"),
 ("存储芯片", r"存储|HBM|SSD|闪存|DRAM"),
 ("先进封装", r"先进封装|封装基板|混合键合|半导体封测"),
 ("固态电池", r"固态电池|电解质|硫化物"),
 ("商业航天", r"商业航天|卫星|航天|珠海航展"),
 ("可控核聚变", r"可控核聚变|核聚变"),
 ("量子科技", r"量子科技|量子通信|量子计算"),
 ("稀土永磁", r"稀土|永磁|磁材"),
 ("DeepSeek概念", r"DeepSeek"),
 ("AI应用", r"^AI应用$|^AIGC$|^AI智能体$|^智能体$|^AI营销$|^AI医疗$|^AI教育$|^AI金融$|^AI影视$|^AI制药$|^AI短剧$|^AI漫剧$|^微短剧$|^短剧营销$|^AI玩具$|^AI视频|^AI专网$|^AI智能硬件$|^AI服务"),
 ("AI眼镜", r"AI眼镜|智能眼镜"),
 ("脑机接口", r"脑机接口"),
 ("低空经济", r"低空经济|无人机|eVTOL|飞行汽车"),
 ("氢能", r"氢能|氢燃料|风光储氢|核氢储"),
 ("储能", r"储能"),
 ("光伏", r"光伏"),
 ("电力", r"水电|热电联产|集中供热|电力|智能电网|电网设备|智能输配电|清洁能源|绿电|风电|核电|燃气轮机"),
 ("汽车零部件", r"汽车零部件|汽车轴承|汽车电子|汽车饰件|汽车内饰|汽车外饰件|汽车轻量化|曲轴|座椅业务"),
 ("消费电子", r"消费电子|折叠屏|铰链|声学模组|苹果供应链|智能硬件"),
 ("零售", r"零售|百货|连锁超市|生鲜食品"),
 ("小家电", r"小家电|厨房小家电|家电"),
 ("冰雪经济", r"冰雪"),
 ("水产养殖", r"水产|海洋养殖|海参|海洋牧场|鱼粉"),
 ("数字人民币", r"数字人民币|数字货币"),
 ("金融科技", r"金融科技|银行核心系统|金融控股"),
 ("创新药", r"创新药|化学制药|阿尔茨海默病新药"),
 ("海南自贸港", r"海南自贸"),
 ("算力", r"算力|智算云|自主智算|绿色算力|边缘AI算力"),
 ("物理AI", r"物理AI"),
]
KEEP_ALWAYS = {"太空算力", "重组胶原蛋白", "重组蛋白"}
STOP_EXACT = {"AI", "芯片", "半导体", "化工", "机器人执行器"}
STOP_RE = re.compile(r"回购|增持|减持|股权激励|员工持股|期权|注销|定增|可转债|配股|分红|派息|送转|股权转让|协议转让|股份转让|股权受让|控制权变更|实控人变更|控股股东|董事会|董事长|高管|举牌|要约收购|并购重组|资产重组|重大资产重组|资产注入|资产出售|收购|股权收购|投资基金|产业基金|战略投资|战略合作|增资|扩产|投产|基地|海外|订单|中标|签订|合同|供货|供应|客户|认证|注册|获批|过会|上市|IPO|分拆|重整|庭外重组|债务重组|债务豁免|资产剥离|剥离|出售|股权|基金|政府补助|税收|补助|补贴|奖励|土地收储|诉讼|仲裁|和解|立案|调查|风险警示|退市|摘帽|ST|复牌|停牌|异常波动|超跌反弹|次新股|字辈|简称|更名|换届|中央汇金|供销社|国企改革|央企|国企|国资|中航系|外销|出口|季报|中报|年报|业绩|净利|营收|扭亏|减亏|预增|预盈|盈利|毛利率|现金流|估值|破净|市净率|市盈率|股息|高股息|增长|半年报|重组推进|转让|投资|参股|持股|合作")


def canon(tag: str) -> str | None:
    t = (tag or "").strip()
    if not t:
        return None
    if t in KEEP_ALWAYS:
        return t
    for name, pat in RULES:
        if re.search(pat, t):
            return name
    if STOP_RE.search(t) or t in STOP_EXACT:
        return None
    return t


def split_tags(reason: str) -> list[str]:
    return [x.strip() for x in re.split(r"[+＋、,，]", str(reason or "")) if x.strip()]


def build_day(pool: dict) -> dict:
    items = pool.get("items") or []
    groups = defaultdict(list)
    first_seen = {}
    for idx, it in enumerate(items):
        cans, seen = [], set()
        for raw in split_tags(it.get("reason") or ""):
            c = canon(raw)
            if c and c not in seen:
                seen.add(c); cans.append(c)
        for c in cans:
            if c not in first_seen:
                first_seen[c] = idx
            groups[c].append(it)
    all_themes = []
    for name, arr in groups.items():
        if len(arr) < MIN_COUNT:
            continue
        stocks = sorted(arr, key=lambda x: (-int(x.get("board") or 1), str(x.get("code") or "").split(".")[0]))
        all_themes.append({
            "name": name, "count": len(arr),
            "maxBoard": max(int(x.get("board") or 1) for x in arr),
            "boards": sum(int(x.get("board") or 1) for x in arr),
            "first": first_seen.get(name, 0),
            "stocks": [[str(x.get("code") or "").split(".")[0], x.get("name") or "", int(x.get("board") or 1)] for x in stocks],
        })
    all_themes.sort(key=lambda x: (-x["count"], -x["maxBoard"], -x["boards"], x["first"]))
    top = all_themes[:TOP_N]
    for t in top:
        t.pop("boards", None); t.pop("first", None)
    return {"total": int(pool.get("total") or len(items)), "themeCount": len(all_themes), "themes": top}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--webdata", default=os.path.join(OUT, "webdata.json"))
    ap.add_argument("--dest-webdata", default=None, help="合并 themes 的目标 webdata（默认同 --webdata）")
    _fy = os.path.join(HERE, "theme_fetch", "fuyao.py")
    if not os.path.exists(_fy):
        _fy = os.path.join(ROOT, "vendor", "fuyao", "scripts", "fuyao.py")
    ap.add_argument("--fuyao", default=_fy)
    ap.add_argument("--cache", default=os.path.join(OUT, "theme_pools"))
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--dates", default="", help="逗号分隔；默认 webdata.dates")
    args = ap.parse_args()
    wd = json.load(open(args.webdata, encoding="utf-8"))
    dates = [d.strip() for d in args.dates.split(",") if d.strip()] or list(wd.get("dates") or [])
    by_date, missing = {}, []
    for d in dates:
        pool = fetch_pool(d, args.fuyao, args.cache, refresh=args.refresh)
        if not pool:
            missing.append(d); continue
        by_date[d] = build_day(pool)
    wd["themes"] = by_date
    dest = args.dest_webdata or args.webdata
    json.dump(wd, open(dest, "w", encoding="utf-8"), ensure_ascii=False)
    size = os.path.getsize(dest)
    sample = by_date.get(wd.get("asof") or "") or (by_date[next(iter(by_date))] if by_date else {})
    print("[ok] themes dates=%d missing=%s merged=%s %.1fKB asof=%s themes=%s" % (
        len(by_date), ",".join(missing) or "-", dest, size / 1024, wd.get("asof"),
        " / ".join("%s %d" % (t["name"], t["count"]) for t in (sample.get("themes") or [])[:5])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
