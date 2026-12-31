# -*- coding: utf-8 -*-
"""昇腾链（华为昇腾生态）跟踪：盘前竞价异动 + 收盘读数。

用法：
  python ascend.py --date 2026-12-05                  # 收盘口径（日卡用，只读快照）
  python ascend.py --premarket --date 2026-12-05      # 盘前口径（读 data/auction/<date>.json）
  python ascend.py --premarket --push                 # 竞价后推送微信
  python ascend.py --premarket --json                 # 打印 JSON

口径：
  收盘：data/snap/<date>.json 的 close/up_limit/down_limit/amount_wan，涨停=close>=up_limit-0.001。
  盘前：data/auction/<date>.json 的 auction_price/chg_pct/ratio/amount_wan，竞价涨停=auction_price>=up_limit-0.005；
        ratio（竞价量比）=竞价成交额/上一交易日全天额，由 fetch_auction.py 计算。
只输出读数，不给交易建议；缺数据就说缺数据，不猜。
"""
import argparse
import io
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import date as D

ROOT = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.path.join(ROOT, "data", "snap")
AUC_DIR = os.path.join(ROOT, "data", "auction")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 昇腾链分组（按代码，避免简称误配）
GROUPS = {
    "服务器": ["000628", "000034", "002261", "000158", "600498", "000977", "603019", "000938", "000066"],
    "连接器": ["688629", "688668", "002897", "002130", "002475", "002463", "002916", "600183"],
    "散热": ["002837", "301018", "300499", "300602", "002851", "300870"],
    "封测": ["600584", "002156", "688362", "688981", "002371", "688012", "688072", "688120"],
    "软件": ["301236", "300339", "603138", "002368", "603927"],
    "算力": ["300442", "300383", "603881", "300738", "600602"],
}
FALLBACK = {
    "000628": "高新发展", "000034": "神州数码", "002261": "拓维信息", "000158": "常山北明",
    "600498": "烽火通信", "000977": "浪潮信息", "603019": "中科曙光", "000938": "紫光股份",
    "000066": "中国长城", "688629": "华丰科技", "688668": "鼎通科技", "002897": "意华股份",
    "002130": "沃尔核材", "002475": "立讯精密", "002463": "沪电股份", "002916": "深南电路",
    "600183": "生益科技", "002837": "英维克", "301018": "申菱环境", "300499": "高澜股份",
    "300602": "飞荣达", "002851": "麦格米特", "300870": "欧陆通", "600584": "长电科技",
    "002156": "通富微电", "688362": "甬矽电子", "688981": "中芯国际", "002371": "北方华创",
    "688012": "中微公司", "688072": "拓荆科技", "688120": "华海清科", "301236": "软通动力",
    "300339": "润和软件", "603138": "海量数据", "002368": "太极股份", "603927": "中科软",
    "300442": "润泽科技", "300383": "光环新网", "603881": "数据港", "300738": "奥飞数据",
    "600602": "云赛智联",
}
CORE = {"000628", "688629", "000158", "002261", "000034", "002837", "603019"}
CODES = [c for g in GROUPS.values() for c in g]


def _key(code):
    return ("sh." if code[0] == "6" else "sz.") + code


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _med(vs):
    vs = [v for v in vs if v is not None]
    return round(statistics.median(vs), 2) if vs else None


def load_snap(day):
    p = os.path.join(SNAP_DIR, f"{day}.json")
    if not os.path.exists(p):
        return None
    with io.open(p, encoding="utf-8") as f:
        d = json.load(f)
    return d.get("rows") or {}


def push_text(text, name):
    p = os.path.join(ROOT, "out", "ascend", name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with io.open(p, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    r = subprocess.run([sys.executable, os.path.join(ROOT, "im_push.py"), "--file", p],
                       cwd=ROOT)
    return r.returncode


def close_stat(day):
    rows = load_snap(day)
    if not rows:
        return None
    items, miss = [], []
    for code in CODES:
        v = rows.get(_key(code))
        if not v:
            miss.append(code)
            continue
        chg = _num(v.get("chg_pct"))
        close = _num(v.get("close"))
        up, dn = _num(v.get("up_limit")), _num(v.get("down_limit"))
        items.append(dict(code=code, name=v.get("name") or FALLBACK.get(code, code), chg=chg,
                          close=close, up=up, dn=dn,
                          amt=(_num(v.get("amount_wan")) or 0) / 1e4,
                          lu=(close is not None and up is not None and close >= up - 0.001),
                          ld=(close is not None and dn is not None and close <= dn + 0.001)))
    if not items:
        return None
    allrows = rows.values()
    mkt_amt = sum((_num(v.get("amount_wan")) or 0) for v in allrows) / 1e4
    amt = sum(i["amt"] for i in items)
    g = {}
    for gname, codes in GROUPS.items():
        sub = [i for i in items if i["code"] in codes]
        g[gname] = _med([i["chg"] for i in sub])
    s = dict(date=day, n=len(items), miss=miss, lu=sum(i["lu"] for i in items),
             ld=sum(i["ld"] for i in items),
             median=_med([i["chg"] for i in items]), amt=round(amt, 0),
             share=round(amt / mkt_amt * 100, 1) if mkt_amt else None,
             core=_med([i["chg"] for i in items if i["code"] in CORE]),
             groups=g, items=sorted(items, key=lambda i: (i["chg"] is None, -(i["chg"] or 0))))
    return s


def close_line(day):
    s = close_stat(day)
    if not s:
        return ""
    gs = sorted([(k, v) for k, v in s["groups"].items() if v is not None], key=lambda kv: -kv[1])
    strong = f"{gs[0][0]} {gs[0][1]:+.1f}%" if gs else "—"
    weak = f"{gs[-1][0]} {gs[-1][1]:+.1f}%" if len(gs) > 1 else "—"
    return (f"昇腾链：{s['n']} 家 · 涨停 {s['lu']} · 中位 {s['median']:+.2f}% · "
            f"成交 {s['amt']:.0f} 亿(占 {s['share']}%) · 核心 {s['core']:+.2f}% · 强 {strong}｜弱 {weak}")


line = close_line  # 供 daily.py 调用


def load_auction(day):
    p = os.path.join(AUC_DIR, f"{day}.json")
    if not os.path.exists(p):
        return None
    with io.open(p, encoding="utf-8") as f:
        d = json.load(f)
    out = {}
    for r in d.get("rows") or []:
        c = str(r.get("code", "")).replace(".", "")
        if len(c) >= 6:
            out[c[-6:]] = r
    return dict(quote_ts=d.get("quote_ts"), prev_date=d.get("prev_date"), rows=out)


def pre_stat(day):
    a = load_auction(day)
    if not a:
        return None
    items = []
    for code in CODES:
        r = a["rows"].get(code)
        if not r:
            continue
        px, up = _num(r.get("auction_price")), _num(r.get("up_limit"))
        items.append(dict(code=code, name=r.get("name") or FALLBACK.get(code, code),
                          chg=_num(r.get("chg_pct")), ratio=_num(r.get("ratio")),
                          amt=(_num(r.get("amount_wan")) or 0) / 1e4,
                          lu=(px is not None and up is not None and px >= up - 0.005)))
    if not items:
        return None
    prev_med = None
    prev_file = sorted([f for f in os.listdir(AUC_DIR) if f.endswith(".json") and f[:10] < day])
    if prev_file:
        pv = load_auction(prev_file[-1][:10])
        if pv:
            pvs = [_num(pv["rows"][c].get("chg_pct")) for c in CODES if c in pv["rows"]]
            prev_med = _med(pvs)
    g = {}
    for gname, codes in GROUPS.items():
        sub = [i for i in items if i["code"] in codes]
        g[gname] = _med([i["chg"] for i in sub])
    up = sum(1 for i in items if (i["chg"] or 0) > 0)
    dn = sum(1 for i in items if (i["chg"] or 0) < 0)
    mkt = _med([_num(r.get("chg_pct")) for r in a["rows"].values()])
    return dict(date=day, quote_ts=a["quote_ts"], prev_date=a["prev_date"], n=len(items),
                up=up, down=dn, flat=len(items) - up - dn,
                median=_med([i["chg"] for i in items]), prev_median=prev_med,
                mkt_median=mkt,
                lu=sum(i["lu"] for i in items), lu_list=[i for i in items if i["lu"]],
                groups=g,
                top_amount=sorted(items, key=lambda i: -i["amt"])[:3],
                top_ratio=sorted([i for i in items if i["ratio"] is not None],
                                 key=lambda i: -i["ratio"])[:3],
                gainers=sorted(items, key=lambda i: -(i["chg"] or 0))[:5],
                losers=sorted(items, key=lambda i: (i["chg"] or 0))[:5])


def pre_text(day):
    s = pre_stat(day)
    if not s:
        return f"昇腾链 · 盘前（{day}）\n\n没有今日竞价快照（data/auction/{day}.json 不存在），不猜读数。"
    q = s["quote_ts"] or ""
    if len(q) == 14 and q.isdigit():
        ts = f"{q[8:10]}:{q[10:12]}"
    else:
        ts = q[11:16] if len(q) >= 16 else q
    cmp_ = ""
    if s["prev_median"] is not None and s["median"] is not None:
        cmp_ = f"（上一交易日盘前 {s['prev_median']:+.2f}%）"
    lines = [f"▍昇腾链 · 竞价异动（{day[5:]} {ts}）", ""]
    lines.append(f"池 {s['n']} 家：涨 {s['up']} / 跌 {s['down']} / 平 {s['flat']}，"
                 f"竞价中位 {s['median']:+.2f}%{cmp_}")
    if s.get("mkt_median") is not None and s["median"] is not None:
        lines.append(f"全市场竞价中位 {s['mkt_median']:+.2f}%，"
                     f"池内相对 {s['median'] - s['mkt_median']:+.2f}pp")
    if s["top_ratio"]:
        lines.append("量比前列：" + "｜".join(
            f"{i['name']} {i['ratio']:.1f}× {i['chg']:+.1f}%" for i in s["top_ratio"]))
    lines.append("竞价额前列：" + "｜".join(
        f"{i['name']} {i['amt']:.1f} 亿" for i in s["top_amount"]))
    lu = s["lu_list"]
    lines.append(f"竞价涨停：{s['lu']} 家" + (("（" + "、".join(f"{i['name']} {i['chg']:+.1f}%" for i in lu) + "）") if lu else ""))
    lines.append("涨幅前五：" + "｜".join(f"{i['name']} {i['chg']:+.1f}%" for i in s["gainers"]))
    lines.append("跌幅前五：" + "｜".join(f"{i['name']} {i['chg']:+.1f}%" for i in s["losers"]))
    gs = sorted([(k, v) for k, v in s["groups"].items() if v is not None], key=lambda kv: -kv[1])
    lines.append("分组：" + "｜".join(f"{k} {v:+.1f}%" for k, v in gs))
    lines.append("")
    lines.append("口径：竞价涨幅=竞价价对昨收；量比=竞价额/上一交易日全天额。只读数，不作建议。")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None)
    ap.add_argument("--premarket", action="store_true")
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    day = a.date or D.today().isoformat()
    if a.premarket:
        s = pre_stat(day)
        if a.json:
            print(json.dumps(s, ensure_ascii=False, default=str))
            return 0 if s else 2
        text = pre_text(day)
        print(text)
        if a.push:
            rc = push_text(text, f"premarket_{day}.txt")
            print(f"[push] exit={rc}")
            return rc
        return 0 if s else 2
    if a.json:
        print(json.dumps(close_stat(day), ensure_ascii=False, default=str))
        return 0
    line = close_line(day)
    if not line:
        print(f"[ascend] {day} 没有快照，跳过")
        return 2
    print(line)
    if a.push:
        text = f"▍昇腾链 · 收盘（{day[5:]}）\n\n" + line + "\n\n口径：快照收盘；只读数，不作建议。"
        rc = push_text(text, f"close_{day}.txt")
        print(f"[push] exit={rc}")
        return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
