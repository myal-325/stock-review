# -*- coding: utf-8 -*-
"""国产算力替代：固定股票池与当日读数（计算层；展示层只读，不做判断）。

口径
- 股票池：按名称关键词在当日快照里精确匹配，缺失记 miss（不硬凑）。
- 涨停：close >= up_limit - 0.001（与 exact.py 容差一致）。
- 成交额：快照 amount_wan 单位是万元，合计 /1e4 = 亿元。
- 占比：池内成交额 / 全市场成交额。
- 龙头：寒武纪、海光信息，取当日涨跌幅。
"""
import io
import json
import os
import statistics

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPDIR = os.path.join(HERE, "data", "snap")

# (名称关键词, 分组)；关键词必须能在快照 name 里唯一命中
POOL = [
    ("寒武纪", "芯片"), ("海光信息", "芯片"), ("中芯国际", "制造"),
    ("长电科技", "封装"), ("通富微电", "封装"), ("甬矽电子", "封装"),
    ("北方华创", "设备"), ("中微公司", "设备"), ("拓荆科技", "设备"),
    ("香农芯创", "存储"), ("佰维存储", "存储"), ("深科技", "存储"),
    ("沪电股份", "PCB"), ("生益科技", "PCB"), ("深南电路", "PCB"),
    ("中际旭创", "光模块"), ("新易盛", "光模块"), ("锐捷网络", "光模块"),
    ("中科曙光", "整机"), ("浪潮信息", "整机"), ("紫光股份", "整机"),
    ("英维克", "液冷"), ("申菱环境", "液冷"), ("润泽科技", "IDC"),
]
LEADERS = ["寒武纪", "海光信息"]


def _rows(date):
    path = os.path.join(SNAPDIR, "%s.json" % date)
    if not os.path.exists(path):
        return None
    data = json.load(io.open(path, encoding="utf-8"))
    return data.get("rows") or {}


def compute(date):
    rows = _rows(date)
    if not rows:
        return None
    total_wan = sum((v.get("amount_wan") or 0.0) for v in rows.values())
    picked = []
    miss = []
    for kw, grp in POOL:
        hit = None
        for key, val in rows.items():
            if kw in (val.get("name") or ""):
                hit = (key, val)
                break
        if hit is None:
            miss.append(kw)
            continue
        picked.append((kw, grp, hit[0], hit[1]))

    chgs = [float(v.get("chg_pct") or 0.0) for _, _, _, v in picked]
    limit_up = sum(
        1 for _, _, _, v in picked
        if v.get("close") and v.get("up_limit")
        and float(v["close"]) >= float(v["up_limit"]) - 0.001
    )
    amount_wan = sum((v.get("amount_wan") or 0.0) for _, _, _, v in picked)

    groups = {}
    for _, grp, _, v in picked:
        groups.setdefault(grp, []).append(float(v.get("chg_pct") or 0.0))
    gmed = {k: round(statistics.median(v), 2) for k, v in groups.items() if v}

    leaders = []
    for nm in LEADERS:
        for kw, _, _, v in picked:
            if kw == nm:
                leaders.append((nm, round(float(v.get("chg_pct") or 0.0), 2)))
                break

    return dict(
        date=date, n=len(picked), miss=miss, limit_up=limit_up,
        median=round(statistics.median(chgs), 2) if chgs else None,
        mean=round(statistics.mean(chgs), 2) if chgs else None,
        amount_yi=round(amount_wan / 1e4, 1),
        share=round(amount_wan / total_wan * 100, 1) if total_wan else None,
        leaders=leaders, groups=gmed,
        codes={kw: k for kw, _, k, _ in picked},
    )


def line(date):
    """日卡用的一行；无快照返回空串。"""
    r = compute(date)
    if not r:
        return ""
    lead = " ".join("%s%+.1f%%" % (nm, chg) for nm, chg in r["leaders"]) or "—"
    return (
        "国产算力：%d 家 · 涨停 %d · 中位 %+.2f%% · 成交 %.0f 亿(占 %.1f%%) · 龙头 %s"
        % (r["n"], r["limit_up"], r["median"], r["amount_yi"], r["share"], lead)
    )


if __name__ == "__main__":
    import sys
    d = sys.argv[1] if len(sys.argv) > 1 else None
    if not d:
        files = sorted(os.path.basename(p)[:10] for p in
                       __import__("glob").glob(os.path.join(SNAPDIR, "*.json")))
        d = files[-1] if files else None
    r = compute(d)
    print(json.dumps(r, ensure_ascii=False, indent=1) if r else "no snapshot")
    print(line(d))
