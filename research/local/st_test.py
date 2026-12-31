# -*- coding: utf-8 -*-
"""威科夫四步（市场级代理）回测：SC 抄底 vs ST 确认后买入。

数据：data/hist10/shard_*.jsonl（2015-01 起，主板样本，一行一票）
      单遍扫描缓存到 out/st_hist10.json：date -> [涨停家数, 跌停家数, 等权涨跌%, 成交额(亿)]

SC  = 恐慌抛售：跌停家数>=60 或 等权涨跌<=-3.0%（20 个交易日内去重）
AR  = 自动反弹：SC 之后 1~3 日内出现等权涨跌 > 0
ST  = 二次测试：SC 之后 3~10 日内某日
        成交额 <= 0.7 * SC 日成交额（缩量）
        指数收盘 >= SC 日收盘（二次探底不破 SC 低点）
        当日等权涨跌 < 0.5（横盘/回踩）
入场 = 信号日收盘买入，收益用等权合成指数（按每日等权涨跌复利）算 10/20/60 日。
用法：python st_test.py
产出：out/st_test.json + 控制台表格
"""
import collections
import io
import json
import os
import statistics as st
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "hist10")
CACHE = os.path.join(HERE, "out", "st_hist10.json")
OUT = os.path.join(HERE, "out", "st_test.json")

WINDOWS = [
    ("2015股灾", "2015-06-12", "2015-08-31"),
    ("2016熔断", "2016-01-04", "2016-01-29"),
    ("2018熊市", "2018-01-02", "2018-12-28"),
    ("2024+", "2024-01-02", "2026-11-19"),
    ("全期", "2015-01-05", "2026-11-19"),
]


def build_cache():
    t0 = time.time()
    lu, ld = collections.Counter(), collections.Counter()
    rsum, rcnt, asum = collections.Counter(), collections.Counter(), collections.Counter()
    n = 0
    for fn in sorted(os.listdir(DATA)):
        if not fn.endswith(".jsonl"):
            continue
        with io.open(os.path.join(DATA, fn), encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                rows = o.get("rows") or []
                if len(rows) < 60:
                    continue
                n += 1
                for r in rows:
                    pre = r[5]
                    if not pre or pre <= 0:
                        continue
                    up = round(pre * 1.10, 2)
                    dn = round(pre * 0.90, 2)
                    hi, lo, cl, amt = r[2], r[3], r[4], r[6]
                    if cl is None:
                        continue
                    rsum[r[0]] += cl / pre - 1.0
                    rcnt[r[0]] += 1
                    if amt:
                        asum[r[0]] += amt
                    if hi is not None and hi >= up - 0.004 and cl >= up - 0.004:
                        lu[r[0]] += 1
                    elif lo is not None and lo <= dn + 0.004 and cl <= dn + 0.004:
                        ld[r[0]] += 1
    d = {}
    for day in rcnt:
        if rcnt[day] < 200:
            continue
        d[day] = [lu[day], ld[day], round(100.0 * rsum[day] / rcnt[day], 4), round(asum[day] / 1e8, 1)]
    print("[build] %d 只，%d 个交易日，%.1fs" % (n, len(d), time.time() - t0))
    json.dump(d, io.open(CACHE, "w", encoding="utf-8"))
    return d


def load():
    if os.path.exists(CACHE):
        d = json.load(io.open(CACHE, encoding="utf-8"))
        if len(d) > 1000:
            return d
    return build_cache()


def build_index(days, dmap):
    idx, v = [], 1000.0
    for day in days:
        v *= 1.0 + dmap[day][2] / 100.0
        idx.append(v)
    return idx


def find_sc(days, dmap):
    out, last = [], -999
    for i, day in enumerate(days):
        lu, ld, mean, amt = dmap[day]
        if ld >= 60 or mean <= -3.0:
            if i - last >= 20:
                out.append(i)
                last = i
    return out


def find_st(days, dmap, idx, i_sc):
    a_sc = dmap[days[i_sc]][3]
    if not a_sc:
        return None
    for j in range(i_sc + 3, min(i_sc + 11, len(days))):
        a = dmap[days[j]][3]
        if not a:
            continue
        if a <= 0.7 * a_sc and idx[j] >= idx[i_sc] and dmap[days[j]][2] < 0.5:
            return j
    return None


def fwd(idx, i, h):
    if i + h >= len(idx):
        return None
    return (idx[i + h] / idx[i] - 1.0) * 100.0


def maxdd(idx, i, h=60):
    seg = idx[i:min(i + h + 1, len(idx))]
    if len(seg) < 2:
        return None
    peak, md = seg[0], 0.0
    for v in seg:
        peak = max(peak, v)
        md = min(md, v / peak - 1.0)
    return md * 100.0


def agg(vals):
    if not vals:
        return None
    return dict(n=len(vals), mean=round(st.mean(vals), 2), median=round(st.median(vals), 2),
                win=round(100.0 * sum(1 for v in vals if v > 0) / len(vals), 1),
                worst=round(min(vals), 2), best=round(max(vals), 2))


def main():
    dmap = load()
    days = sorted(dmap)
    idx = build_index(days, dmap)
    print("[data] %d 个交易日 %s → %s" % (len(days), days[0], days[-1]))

    scs = find_sc(days, dmap)
    print("[SC] %d 次" % len(scs))

    recs = []
    for i in scs:
        j = find_st(days, dmap, idx, i)
        rec = dict(sc_date=days[i], sc_ld=dmap[days[i]][1], sc_mean=dmap[days[i]][2],
                   st_date=days[j] if j is not None else None,
                   sc_amt=dmap[days[i]][3], st_amt=dmap[days[j]][3] if j is not None else None)
        for h in (10, 20, 60):
            rec["sc_%d" % h] = fwd(idx, i, h)
            rec["st_%d" % h] = fwd(idx, j, h) if j is not None else None
        rec["sc_dd"] = maxdd(idx, i)
        rec["st_dd"] = maxdd(idx, j) if j is not None else None
        recs.append(rec)

    out = dict(generated=days[-1], days=len(days), sc_count=len(scs), windows={}, events=recs)
    for name, a, b in WINDOWS:
        cell = {}
        sub = [r for r in recs if a <= r["sc_date"] <= b]
        for k in ("sc", "st"):
            for h in (10, 20, 60):
                vals = [r["%s_%d" % (k, h)] for r in sub if r["%s_%d" % (k, h)] is not None]
                cell["%s_%d" % (k, h)] = agg(vals)
            dds = [r["%s_dd" % k] for r in sub if r["%s_dd" % k] is not None]
            cell["%s_dd" % k] = agg(dds)
        base = []
        for i, day in enumerate(days):
            if a <= day <= b:
                v = fwd(idx, i, 20)
                if v is not None:
                    base.append(v)
        cell["base_20"] = agg(base)
        out["windows"][name] = cell

    hdr = "%-9s %-4s %4s %9s %9s %6s %9s" % ("窗口", "入场", "n", "20日均%", "中位%", "胜率%", "最差%")
    print("\n" + hdr)
    print("-" * 52)
    for name, _, _ in WINDOWS:
        cell = out["windows"][name]
        for k in ("sc", "st"):
            a = cell.get("%s_20" % k)
            if a:
                print("%-9s %-4s %4d %9.2f %9.2f %6.1f %9.2f"
                      % (name, k.upper(), a["n"], a["mean"], a["median"], a["win"], a["worst"]))
        b0 = cell.get("base_20")
        if b0:
            print("%-9s %-4s %4d %9.2f %9.2f %6.1f %9.2f"
                  % (name, "基准", b0["n"], b0["mean"], b0["median"], b0["win"], b0["worst"]))
        print("-" * 52)

    print("\n60 日与后续回撤：")
    for name, _, _ in WINDOWS:
        cell = out["windows"][name]
        for k in ("sc", "st"):
            a60, dd = cell.get("%s_60" % k), cell.get("%s_dd" % k)
            if a60 and dd:
                print("  %-9s %-3s 60日均 %6.2f%% 胜率 %4.1f%% ｜ 后60日最大回撤 均 %6.2f%% 最差 %6.2f%%"
                      % (name, k.upper(), a60["mean"], a60["win"], dd["mean"], dd["worst"]))

    json.dump(out, io.open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("\n[saved] %s（SC %d 次，识别出 ST %d 次）"
          % (OUT, len(scs), sum(1 for r in recs if r["st_date"])))


if __name__ == "__main__":
    main()
