#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""单只股票的龙虎榜卡片：上榜原因 + 买五/卖五营业部 + 席位结构，可推微信。

用法:
    python lhb_one.py 000530                 # 今天
    python lhb_one.py 000530 --date 2026-11-18 --push
    python lhb_one.py 000530 --push --wait 20  # 数据没出就等 20 分钟

退出码: 0 正常（含"今天没上榜"）；1 数据没出/推送失败
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = r"D:\新建文件夹\wx"
sys.path.insert(0, HERE)

import lhb  # noqa: E402

INST = "机构专用"
NORTH = ("深股通专用", "沪股通专用", "香港中央结算有限公司")
LASA = ("东方财富证券股份有限公司拉萨", "东方财富证券股份有限公司山南",
        "东方财富证券股份有限公司昌都", "东方财富证券股份有限公司金珠")
ZIYANG = "武汉紫阳东路"

# 席位统计（seat_stats.py 跑的，2026-11-18 核对）
ZIYANG_NOTE = "打板席位：439 次买入当日均涨 +10.8%，卖出后次日跳空 -1.26%（胜率 30%）、5 日中位 -5.56%"


def tag(name: str) -> str:
    if name == INST:
        return "机构"
    if any(n in name for n in NORTH):
        return "北向"
    if any(n in name for n in LASA):
        return "拉萨系"
    if ZIYANG in name:
        return "紫阳东路"
    return ""


def short(name: str) -> str:
    for a, b in (("股份有限公司", ""), ("证券营业部", "营业部"), ("证券有限公司", ""),
                 ("有限责任公司", ""), ("有限公司", ""), ("证券", "")):
        name = name.replace(a, b)
    return name


def money(v) -> str:
    v = v or 0
    if abs(v) >= 1e8:
        return f"{v / 1e8:+.2f}亿" if v else "0"
    if abs(v) >= 1e4:
        return f"{v / 1e4:+.0f}万" if v else "0"
    return f"{v:+.0f}" if v else "0"


def day_stats(date: str, code: str, summ: list[dict]):
    """当日收盘/涨跌/换手/成交额：优先用本地快照，没有就用单日上榜那条（避开"连续三日"那条的累计值）。"""
    import json
    from pathlib import Path
    p = Path(HERE) / "data" / "snap" / f"{date}.json"
    if p.exists():
        try:
            v = (json.loads(p.read_text(encoding="utf-8")).get("rows") or {}).get(
                ("sz." if code[0] == "0" else "sh.") + code)
            if v and v.get("close"):
                amt = (v.get("amount_wan") or 0) / 1e4
                return v["close"], (v["close"] / v["preclose"] - 1) * 100, v.get("turnover") or 0, amt
        except Exception:
            pass
    single = [x for x in summ if not (x.get("EXPLANATION") or "").startswith("连续")]
    r = max(single or summ, key=lambda x: x.get("BILLBOARD_DEAL_AMT") or 0)
    return (r.get("CLOSE_PRICE"), r.get("CHANGE_RATE") or 0, r.get("TURNOVERRATE") or 0,
            (r.get("ACCUM_AMOUNT") or 0) / 1e8)


def ths_block(date: str, code: str) -> list[str]:
    """同花顺龙虎榜：逐股口径（机构/游资净额、热度、涨停原因、概念、席位在该股的净额）。"""
    import os
    _tools = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools")
    if _tools not in sys.path:
        sys.path.insert(0, _tools)
    try:
        import ths
        d = ths.cached(date, "lhb") or {}
    except Exception as exc:  # 没 key / 没缓存 / 网络问题都不该拖垮卡片
        print(f"[ths] skip: {exc}")
        return []
    six = code.split(".")[0]
    hit, seats = None, {}
    for bt in ("hot_money", "org", "all"):
        for seat in ((d.get(bt) or {}).get("hot_money_items") or []):
            for r in (seat.get("rows") or []):
                if (r.get("ticker") or "") != six:
                    continue
                hit = hit or r
                nm = (seat.get("name") or "").strip()
                v = r.get("hot_money_item_net_value")
                if nm and v is not None:
                    seats[nm] = max(seats.get(nm, v), v)
    if not hit:
        return []

    L = ["", "▍同花顺口径"]
    L.append(f"龙虎榜 买 {money(hit.get('buy_value'))} 卖 {money(hit.get('sell_value'))}"
             f"｜机构净 {money(hit.get('org_net_value'))}"
             f"｜游资净 {money(hit.get('hot_money_net_value'))}"
             + (f"｜热度第 {hit.get('hot_rank')}" if hit.get("hot_rank") else ""))
    reason = (hit.get("limit_reason") or "").strip()
    cons = [c.get("name") for c in (hit.get("concept_list") or []) if c.get("name")][:3]
    bits = []
    if reason:
        bits.append("涨停原因 " + reason[:40])
    if cons:
        bits.append("概念 " + "、".join(cons))
    if bits:
        L.append("｜".join(bits))
    if seats:
        top = sorted(seats.items(), key=lambda kv: kv[1], reverse=True)[:5]
        L.append("该股席位（同花顺逐股净额）：" + "｜".join(f"{n} {money(v)}" for n, v in top))
    return L


def render_one(date: str, code: str, summ: list[dict], buy: list[dict], sell: list[dict]) -> str | None:
    s = [x for x in summ if x.get("SECURITY_CODE") == code]
    if not s:
        return None
    b = [x for x in buy if x.get("SECURITY_CODE") == code]
    e = [x for x in sell if x.get("SECURITY_CODE") == code]

    main = max(s, key=lambda x: x.get("BILLBOARD_DEAL_AMT") or 0)
    name = main.get("SECURITY_NAME_ABBR") or code
    close, chg, turn, amt = day_stats(date, code, s)
    L = [f"【{code} {name}】{date[5:]} 龙虎榜",
         f"收 {close}（{chg:+.2f}%）｜换手 {turn:.1f}%｜成交 {amt:.2f}亿"]

    reasons = []
    for x in s:
        r = x.get("EXPLANATION")
        if r and r not in reasons:
            reasons.append(r)
    L.append("上榜原因：" + "；".join(reasons))

    L.append(f"龙虎榜合计：买 {(main.get('BILLBOARD_BUY_AMT') or 0) / 1e8:.2f}亿"
             f"｜卖 {(main.get('BILLBOARD_SELL_AMT') or 0) / 1e8:.2f}亿"
             f"｜净 {money(main.get('BILLBOARD_NET_AMT'))}")

    # 同一席位可能因多个上榜原因重复出现：用「名字+买+卖」去重
    seen, allrows = set(), []
    for x in b + e:
        k = (x.get("OPERATEDEPT_NAME"), x.get("BUY"), x.get("SELL"))
        if k in seen:
            continue
        seen.add(k)
        allrows.append(x)

    def line(i, x):
        nm = short(x.get("OPERATEDEPT_NAME") or "?")
        t = tag(x.get("OPERATEDEPT_NAME") or "")
        return (f" {i}. {nm}｜买 {money(x.get('BUY'))} 卖 {money(x.get('SELL'))}"
                f" 净 {money(x.get('NET'))}" + (f" [{t}]" if t else ""))

    top_b = sorted(allrows, key=lambda x: x.get("BUY") or 0, reverse=True)[:5]
    top_s = sorted(allrows, key=lambda x: x.get("SELL") or 0, reverse=True)[:5]
    if top_b:
        L.append("")
        L.append("▍买入前五")
        L += [line(i, x) for i, x in enumerate(top_b, 1)]
    if top_s:
        L.append("")
        L.append("▍卖出前五")
        L += [line(i, x) for i, x in enumerate(top_s, 1)]

    agg: dict[str, list] = {}
    for x in allrows:
        t = tag(x.get("OPERATEDEPT_NAME") or "") or "其他"
        a = agg.setdefault(t, [0, 0.0])
        a[0] += 1
        a[1] += x.get("NET") or 0
    order = [k for k in ("机构", "北向", "拉萨系", "紫阳东路", "其他") if k in agg]
    L.append("")
    L.append("席位结构：" + "｜".join(f"{k} {agg[k][0]} 席净 {money(agg[k][1])}" for k in order))

    zy = [x for x in allrows if ZIYANG in (x.get("OPERATEDEPT_NAME") or "")]
    if zy:
        L.append(f"紫阳东路：买 {money(sum(x.get('BUY') or 0 for x in zy))}"
                 f" 卖 {money(sum(x.get('SELL') or 0 for x in zy))}")
        if sum(x.get("SELL") or 0 for x in zy) > sum(x.get("BUY") or 0 for x in zy):
            L.append("→ 砸盘信号。" + ZIYANG_NOTE)
        else:
            L.append("→ 打板信号。" + ZIYANG_NOTE)

    L += ths_block(date, code)

    L.append("")
    L.append(f"来源：东方财富龙虎榜 {date}（{datetime.now():%H:%M} 取数）")
    return "\n".join(L)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("code", help="6 位代码，如 000530")
    ap.add_argument("--date", default=datetime.now().strftime("%Y-%m-%d"))
    ap.add_argument("--push", action="store_true")
    ap.add_argument("--wait", type=int, default=0, help="数据没出时最多等多少分钟")
    ap.add_argument("--interval", type=int, default=120)
    a = ap.parse_args()

    code = a.code.replace(".", "")[-6:]
    deadline = time.time() + a.wait * 60
    text = None
    while True:
        summ, buy, sell = lhb.fetch(a.date)
        if summ:
            text = render_one(a.date, code, summ, buy, sell)
            if text is None:
                text = f"【{code}】{a.date[5:]} 没有上龙虎榜。"
            break
        if time.time() >= deadline:
            print(f"[miss] {a.date} 龙虎榜数据还没发布")
            return 1
        print(f"[wait] {a.date} 榜单还没出，{a.interval}s 后重试"
              f"（剩余 {int((deadline - time.time()) / 60)} 分钟）", flush=True)
        time.sleep(a.interval)

    print(text)
    out = lhb.OUT / f"lhb_{code}_{a.date}.txt"
    out.write_text(text, encoding="utf-8")
    print(f"\n[saved] {out}")

    if not a.push:
        return 0
    import im_push
    token = im_push.resolve_token()
    if not token:
        print("[push] 没有 context_token，让用户先给 bot 发一条消息")
        return 1
    ok = im_push.send_text(text, token)
    print(f"[push] {'exit=0' if ok else 'exit=1'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
