"""国家队实际持仓指标：四宽基 ETF 合计规模 / 对应指数流通市值合计。

口径
----
分子：跟踪沪深300、上证50、中证500、中证1000 的**场内 ETF** 二级市值合计。
分母：这四个指数的**流通市值**合计。

为什么这么算
------------
ETF 的大额申购基本是机构所为，汇金/证金这类「国家队」是主要买方；
散户不会一次买几十亿 ETF。所以这个占比是**被动资金通道**的温度计，
也是国家队实际持仓的一个高频代理（真持仓要等季报披露，滞后 1~2 个季度）。

分母用流通市值而不是点位，是为了把指数涨跌从分子里扣掉：
指数涨、ETF 规模跟着涨，占比不变；只有净申购进来，占比才会抬升。

数据源
------
只用一个源：腾讯 `https://qt.gtimg.cn/q=...`，一次请求拿全部 ETF + 4 个指数，
**字段 44 = 流通市值（亿元）**。东财 push2 在部分网络下会直接掐连接
（RemoteDisconnected），且逐只请求 40 只是 40 次超时风险，故不再作为主源。

日卡里只展示一行合计；只有某只 ETF 单日变动超过阈值时，才多出一行明细。
"""
from __future__ import annotations

import json
import os
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "out")
STATE = os.path.join(OUT, "hs300_etf.json")
SNAP = os.path.join(ROOT, "data", "snap")

# 四大宽基：指数代码 + 跟踪它的场内 ETF（2026-11 逐个用名称校验过）
GROUPS = [
    ("沪深300", "sh000300", [
        "510300", "510310", "510330", "510350", "510360", "510380", "510390",
        "510320", "515330", "515350", "515360", "515380", "515390", "561930",
        "159919", "159925", "159300", "159330", "159393", "159673",
    ]),
    ("上证50", "sh000016", ["510050", "510710", "510850", "510800", "510950"]),
    ("中证500", "sh000905", [
        "510500", "159922", "510510", "512500", "510580", "159968", "515550", "159500",
    ]),
    ("中证1000", "sh000852", [
        "512100", "159845", "560010", "159633", "159629", "560110",
    ]),
]

# 名字里带这些的一律不算（红利/低波/增强 是别的产品）
EXCLUDE_WORDS = ("红利", "低波", "价值", "成长", "增强", "医药", "非周", "等权",
                 "能源", "金融", "质量", "A50", "A100", "A500", "港股", "恒生")

# 单只 ETF 变动多少才值得单独列出来（元）
DETAIL_THRESHOLD = 20e8

_FAILED: set[str] = set()


def _q(code: str) -> str:
    return ("sh" if code[0] == "5" else "sz") + code


def _ok_name(name: str, key: str) -> bool:
    """name 含 ETF + 对应指数关键词，且不含排除词。"""
    if not name or "ETF" not in name:
        return False
    if not any(k in name for k in (key, key.replace("上证", ""))):
        return False
    return not any(w in name for w in EXCLUDE_WORDS)


def _fetch_all() -> dict[str, tuple[str, float]]:
    codes = [c for _, _, lst in GROUPS for c in lst]
    idx = [ic for _, ic, _ in GROUPS]
    q = ",".join([_q(c) for c in codes] + idx)
    url = "https://qt.gtimg.cn/q=" + q
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read().decode("gbk", "replace")
    px: dict[str, tuple[str, float]] = {}
    for line in raw.split(";"):
        if "~" not in line:
            continue
        f = line.split("~")
        if len(f) < 45:
            continue
        code, name, mcap = f[2], f[1], f[44].strip()
        try:
            px[code] = (name, float(mcap) * 1e8)
        except ValueError:
            continue
    return px


def fetch() -> dict:
    """一次批量拿全，算出四宽基合计。"""
    px = _fetch_all()
    groups: dict[str, dict] = {}
    etfs: dict[str, float] = {}
    total_aum = total_mcap = 0.0
    for name, icode, codes in GROUPS:
        bare = icode[2:]
        if bare not in px or px[bare][1] <= 0:
            raise RuntimeError(f"{name} 指数流通市值拿不到（{icode}）")
        g_aum = 0.0
        n = 0
        for c in codes:
            if c not in px:
                continue
            etf_name, aum = px[c]
            if not _ok_name(etf_name, name):
                continue
            if aum <= 0:
                continue
            etfs[c] = aum
            g_aum += aum
            n += 1
        if n == 0:
            raise RuntimeError(f"{name} 一只 ETF 都没匹配到")
        mcap = px[bare][1]
        groups[name] = {"aum": g_aum, "mcap": mcap, "ratio": g_aum / mcap, "n": n}
        total_aum += g_aum
        total_mcap += mcap
    if total_aum <= 0 or total_mcap <= 0:
        raise RuntimeError("分子或分母为空")
    return {
        "aum": total_aum,
        "mcap": total_mcap,
        "ratio": total_aum / total_mcap,
        "n": len(etfs),
        "groups": groups,
        "etfs": etfs,
        "src": "tencent",
    }


# ---------- 状态 ----------
def _load() -> dict:
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(state: dict) -> None:
    os.makedirs(OUT, exist_ok=True)
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)


def _latest_snap() -> str:
    """最近一个交易日（快照文件名）；用来判断「这个日期还能不能现抓」。"""
    try:
        names = [f[:-5] for f in os.listdir(SNAP) if f.endswith(".json")]
        return max(names) if names else ""
    except Exception:
        return ""


def reading(date: str, refresh: bool = False) -> dict | None:
    """取（并缓存）某交易日读数；同一天重复运行不会重复打接口。

    只有「最近一个交易日」允许现抓并落盘：回补历史日时接口给的是当前值，
    存成历史日会把日变化的基线污染掉，所以历史日只读缓存、没有就空着。
    """
    state = _load()
    if not refresh and date in state:
        return state[date]
    if not refresh and date in _FAILED:
        return None
    if not refresh and date < _latest_snap():
        _FAILED.add(date)
        return None
    try:
        cur = fetch()
    except Exception as e:  # 抓不到就不出这一行，别把日卡拖垮
        _FAILED.add(date)
        print(f"[hs300etf] {e}")
        return None
    cur["asof"] = date
    state[date] = cur
    _save(state)
    return cur


def _prev(date: str, state: dict) -> dict | None:
    keys = sorted(k for k in state if k < date)
    return state[keys[-1]] if keys else None


def line(date: str, refresh: bool = False) -> str:
    """日卡头部：一行合计；某只 ETF 明显变动时才多一行明细。拿不到返回空串。"""
    cur = reading(date, refresh=refresh)
    if not cur:
        return ""
    state = _load()
    prev = _prev(date, state)
    aum = cur["aum"] / 1e8
    ratio = cur["ratio"] * 100
    s = (f"国家队实际持仓指标（四宽基合计）：{aum:,.0f} 亿"
         f"｜占流通市值 {ratio:.2f}%")
    if not prev:
        s += f"（{cur['n']} 只 ETF，首次记录）"
        return s
    dbp = (cur["ratio"] - prev["ratio"]) * 1e4
    daum = (cur["aum"] - prev["aum"]) / 1e8
    s += f"（较 {prev.get('asof', '上次')[5:]} {dbp:+.0f}bp｜规模 {daum:+,.0f} 亿）"
    # 明细：只在真的有 ETF 动了的时候出现
    old = prev.get("etfs") or {}
    moves = [(c, cur["etfs"][c] - old.get(c, cur["etfs"][c])) for c in cur["etfs"]]
    big = sorted((m for m in moves if abs(m[1]) >= DETAIL_THRESHOLD),
                 key=lambda x: -abs(x[1]))
    if big:
        s += "\n· ETF 变动：" + "、".join(f"{c} {d / 1e8:+,.0f} 亿" for c, d in big[:4])
    return s


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    d = sys.argv[1] if len(sys.argv) > 1 else _latest_snap()
    print(line(d))
    st = _load().get(d) or {}
    for name, g in (st.get("groups") or {}).items():
        print(f"  {name}: 规模 {g['aum'] / 1e8:,.0f} 亿 / 流通市值 {g['mcap'] / 1e12:.2f} 万亿"
              f" = {g['ratio'] * 100:.2f}%  ({g['n']} 只)")
