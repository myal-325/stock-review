"""龙虎榜日度卡片：拉当日榜单 -> 渲染文本 -> 推微信。

用法：
  python lhb.py                       # 今天，出文本不推送
  python lhb.py --push                # 今天，渲染并推送
  python lhb.py --date 2026-11-18 --push
  python lhb.py --push --wait 30      # 数据没出就每 2 分钟重试，最多等 30 分钟

退出码：0 成功 / 1 数据缺失或推送失败 / 2 参数错
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

OUT = Path("out")
OUT.mkdir(exist_ok=True)
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}
API = "https://datacenter-web.eastmoney.com/api/data/v1/get"

# 关注的席位（营业部全名 -> 简称）
SEATS = {
    "国泰海通证券股份有限公司武汉紫阳东路证券营业部": "武汉紫阳东路",
}
# 今天要单独拆席位明细的股票
FOCUS = {"002242": "九阳股份", "000530": "冰山冷热"}


def dc(report: str, filt: str, size: int = 1000, sort: str | None = "TRADE_DATE"):
    q = {
        "reportName": report,
        "columns": "ALL",
        "pageSize": size,
        "pageNumber": 1,
        "source": "WEB",
        "client": "WEB",
        "filter": filt,
    }
    if sort:
        q["sortColumns"] = sort
        q["sortTypes"] = "-1"
    url = API + "?" + urllib.parse.urlencode(q)
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def rows(report: str, filt: str, size: int = 1000) -> list[dict]:
    try:
        r = dc(report, filt, size)
    except Exception as exc:  # 网络抖动不该把整张卡炸掉
        print(f"[warn] {report} {exc}")
        return []
    return (r.get("result") or {}).get("data") or []


def yi(v) -> str:
    if not v:
        return "0"
    return f"{v / 1e8:.2f}亿" if abs(v) >= 1e8 else f"{v / 1e4:.0f}万"


def fetch(date: str):
    """返回 (summary_rows, buy_rows, sell_rows)；summary 空说明数据还没出。"""
    summ = rows("RPT_DAILYBILLBOARD_DETAILSNEW", f"(TRADE_DATE='{date}')", 2000)
    buy = rows("RPT_BILLBOARD_DAILYDETAILSBUY", f"(TRADE_DATE='{date}')", 2000)
    sell = rows("RPT_BILLBOARD_DAILYDETAILSSELL", f"(TRADE_DATE='{date}')", 2000)
    return summ, buy, sell


def dedup(summ: list[dict]) -> list[dict]:
    """同一只票会因多个上榜原因重复出现，按代码合并，取成交额最大那条。"""
    best: dict[str, dict] = {}
    for x in summ:
        c = x["SECURITY_CODE"]
        if c not in best or (x.get("BILLBOARD_DEAL_AMT") or 0) > (best[c].get("BILLBOARD_DEAL_AMT") or 0):
            best[c] = x
    return list(best.values())


def dedup_seat(lst: list[dict], field: str) -> list[dict]:
    """同一席位可能因多个上榜原因重复出现，按席位名合并取最大。"""
    best: dict[str, dict] = {}
    for x in lst:
        k = x.get("OPERATEDEPT_NAME") or ""
        if k not in best or (x.get(field) or 0) > (best[k].get(field) or 0):
            best[k] = x
    return list(best.values())


def render(date: str, summ: list[dict], buy: list[dict], sell: list[dict], names: dict) -> str:
    d = dedup(summ)
    d.sort(key=lambda x: x.get("BILLBOARD_NET_AMT") or 0, reverse=True)
    net_total = sum(x.get("BILLBOARD_NET_AMT") or 0 for x in d)
    L = [f"【{date[5:]} 龙虎榜】上榜 {len(d)} 只，合计净买 {yi(net_total)}"]

    top_buy = [x for x in d if (x.get("BILLBOARD_NET_AMT") or 0) > 0][:5]
    if top_buy:
        L.append("")
        L.append("▍净买前五")
        for x in top_buy:
            L.append(
                f"{x.get('SECURITY_NAME_ABBR', x['SECURITY_CODE'])} {x['SECURITY_CODE']} "
                f"收{x.get('CLOSE_PRICE')} {x.get('CHANGE_RATE', 0):+.2f}% 净买{yi(x.get('BILLBOARD_NET_AMT'))}"
            )

    top_sell = [x for x in d if (x.get("BILLBOARD_NET_AMT") or 0) < 0][-5:][::-1]
    if top_sell:
        L.append("")
        L.append("▍净卖前五")
        for x in top_sell:
            L.append(
                f"{x.get('SECURITY_NAME_ABBR', x['SECURITY_CODE'])} {x['SECURITY_CODE']} "
                f"收{x.get('CLOSE_PRICE')} {x.get('CHANGE_RATE', 0):+.2f}% 净卖{yi(-(x.get('BILLBOARD_NET_AMT') or 0))}"
            )

    # 关注席位
    for full, short in SEATS.items():
        b = [x for x in buy if x.get("OPERATEDEPT_NAME") == full]
        s = [x for x in sell if x.get("OPERATEDEPT_NAME") == full]
        L.append("")
        if not b and not s:
            L.append(f"▍{short}：今日未上榜")
            continue
        L.append(f"▍{short}")
        seen = set()
        for x in b:
            if x["SECURITY_CODE"] in seen:
                continue
            seen.add(x["SECURITY_CODE"])
            nm = names.get(x["SECURITY_CODE"], "")
            L.append(
                f"买 {nm or x['SECURITY_CODE']} {x['SECURITY_CODE']} "
                f"{yi(x.get('BUY'))}（当日 {x.get('CHANGE_RATE', 0):+.2f}%）"
            )
        seen = set()
        for x in s:
            if x["SECURITY_CODE"] in seen:
                continue
            seen.add(x["SECURITY_CODE"])
            nm = names.get(x["SECURITY_CODE"], "")
            L.append(
                f"卖 {nm or x['SECURITY_CODE']} {x['SECURITY_CODE']} "
                f"{yi(x.get('SELL'))}（当日 {x.get('CHANGE_RATE', 0):+.2f}%）"
            )
        if s:
            L.append("  → 砸盘信号：该席位 265 次卖出后，次日跳空均值 -1.26%（胜率仅 30%）、5 日中位 -5.56%")
        if b:
            L.append("  → 打板席位：439 次买入、当日均涨 +10.8%（几乎全是涨停），次日跳空 +0.75%，"
                     "但持到 T+5 中位 -1.14% —— 只有隔夜这一段")

    # 关注个股的席位结构
    for code, name in FOCUS.items():
        if code not in {x["SECURITY_CODE"] for x in d}:
            continue
        L.append("")
        L.append(f"▍{name} {code} 席位")
        bb = dedup_seat([x for x in buy if x["SECURITY_CODE"] == code], "BUY")
        ss = dedup_seat([x for x in sell if x["SECURITY_CODE"] == code], "SELL")
        bb.sort(key=lambda x: x.get("BUY") or 0, reverse=True)
        ss.sort(key=lambda x: x.get("SELL") or 0, reverse=True)
        for x in bb[:3]:
            L.append(f"  买 {yi(x.get('BUY'))} {x['OPERATEDEPT_NAME']}")
        for x in ss[:3]:
            L.append(f"  卖 {yi(x.get('SELL'))} {x['OPERATEDEPT_NAME']}")

    L.append("")
    L.append("口径：交易所当日公布的营业部席位，不含未上榜成交；净买=席位买入-卖出。")
    L.append(f"生成 {datetime.now():%Y-%m-%d %H:%M}")
    return "\n".join(L)


def load_pool_names() -> dict:
    for p in (Path("_pool.json"),
              Path(r"D:\sc\123456\新建文件夹\yal\yal\yal-a股\_pool.json")):
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                return {x["code"].split(".")[-1]: x["name"] for x in data}
            except Exception:
                pass
    return {}


def build(date: str, wait_min: int = 0, interval: int = 120) -> tuple[str | None, list, list, list]:
    deadline = time.time() + wait_min * 60
    while True:
        summ, buy, sell = fetch(date)
        if summ:
            names = {x["SECURITY_CODE"]: x.get("SECURITY_NAME_ABBR") or "" for x in summ}
            names.update(load_pool_names())
            return render(date, summ, buy, sell, names), summ, buy, sell
        if time.time() >= deadline:
            return None, summ, buy, sell
        print(f"[wait] {date} 榜单还没出，{interval}s 后重试（剩余 {int((deadline - time.time()) / 60)} 分钟）")
        time.sleep(interval)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--wait", type=int, default=0, help="数据没出时最多等多少分钟")
    ap.add_argument("--interval", type=int, default=120, help="重试间隔秒")
    a = ap.parse_args()

    text, summ, _buy, _sell = build(a.date, a.wait, a.interval)
    if not text:
        print(f"[miss] {a.date} 龙虎榜数据未发布")
        return 1

    path = OUT / f"lhb_{a.date}.txt"
    path.write_text(text, encoding="utf-8")
    print(text)
    print(f"\n[saved] {path} ({len(text)} 字)")

    if not a.push:
        return 0

    import im_push

    token = im_push.resolve_token()
    if not token:
        print("[push] 没有 context_token，请先给 bot 发一条消息")
        return 1
    ok = im_push.send_text(text, token)
    print(f"[push] {'exit=0' if ok else 'exit=1'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
