# -*- coding: utf-8 -*-
"""行业分散回测：同一板块最多进 1 只 / 2 只 vs 现在的不限制。

口径
  · 数据 data/hist10（2015 起），取最近 5 年：START=2021-11-22 ~ END=2026-11-19
  · 沪深主板、剔 ST/退，信号日成交额>=2 亿、收盘>=2 元
  · 前复权（用 preclose/前收 累计复权因子）
  · 信号当日收盘算，次日开盘买（一字板/开盘>+9.5% 跳过），持 3 日收盘卖（止损 0 = 不设）
  · 成本 买 0.125% + 卖 0.175%（含印花）
  · 行业 = _pool.json 的证监会行业代码前 3 位（如 C39 / I65）

输出 out/sector_test.json + 终端表
"""
import os
import sys
import json
import glob
import math
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oos  # noqa: E402  build() / board_pct()

PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
START = "2021-11-22"
END = "2026-11-19"
BUF = "2021-09-01"          # 预热：20 日均线 + 5 日收益
MIN_AMT = 2e8
MIN_PX = 2.0
BUY = 0.00125
SELL = 0.00175
HOLD = 3
TOPK = 3


def fl(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def load_hist(since=BUF):
    pool = {p["code"]: p for p in json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))}
    bars = defaultdict(dict)
    files = sorted(glob.glob(os.path.join(HERE, "data", "hist10", "shard_*.jsonl")))
    print(f"[load] {len(files)} 个分片 从 {since} 起", flush=True)
    for fp in files:
        with open(fp, encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                o = json.loads(line)
                code = o["code"]
                if "." not in code:
                    code = code[:2] + "." + code[2:]
                p = pool.get(code)
                if not p:
                    continue
                b = bars[code]
                for r in o.get("rows") or []:
                    if len(r) < 6 or r[0] < since:
                        continue
                    if fl(r[4]) <= 0:
                        continue
                    b[r[0]] = (fl(r[1]), fl(r[2]), fl(r[3]), fl(r[4]), fl(r[5]),
                               fl(r[6]) if len(r) > 6 else 0.0)
    keep = {}
    for c, b in bars.items():
        p = pool[c]
        nm = (p.get("name") or "").upper()
        if not (c.startswith("sh.60") or c.startswith("sz.00")):
            continue
        if "ST" in nm or "退" in nm:
            continue
        if len(b) < 30:
            continue
        keep[c] = p
    print(f"[load] 主板非 ST {len(keep)} 只", flush=True)
    return keep, {c: bars[c] for c in keep}


def arrs(bars):
    """code -> (dates, o,h,l,c,pc,amt) 的列数组 + 日期索引

    价格做**前复权**：用 preclose 与上一根收盘的比值累计出复权因子 F，
    真实价 / F 得到连续序列。不做这一步，除权当天的 -30% 会被算成跌幅，
    20 日新高/5 日收益全部失真（yz2 那份报告修了 385 处，效果差 3~4 个百分点）。
    成交额是钱，不复权。
    """
    D = {}
    for code, rows in bars.items():
        if not rows:
            continue
        d = [r[0] for r in rows]
        o = [r[1] for r in rows]; h = [r[2] for r in rows]; l = [r[3] for r in rows]
        c = [r[4] for r in rows]; pc = [r[5] for r in rows]; amt = [r[6] for r in rows]
        F = [1.0] * len(d)
        for i in range(1, len(d)):
            r = 1.0
            if pc[i] > 0 and c[i - 1] > 0:
                q = pc[i] / c[i - 1]
                if abs(q - 1.0) > 0.005:          # 除权/除息
                    r = q
            F[i] = F[i - 1] * r
        ao = [o[i] / F[i] for i in range(len(d))]
        ah = [h[i] / F[i] for i in range(len(d))]
        al = [l[i] / F[i] for i in range(len(d))]
        ac = [c[i] / F[i] for i in range(len(d))]
        apc = [pc[i] / F[i] for i in range(len(d))]
        D[code] = (d, ao, ah, al, ac, apc, amt, {x: i for i, x in enumerate(d)})
    return D


def ice_signals(pool, idx, lu, ld):
    """炒股养家·冰点：连跌3日 + 5日跌幅<=-6% + 收盘<20日线 + 市场跌停>=8 家"""
    sig = []
    for code, p in pool.items():
        rows = idx.get(code)
        if not rows:
            continue
        d, o, h, l, c, pc, amt, pos = rows
        n = len(d)
        for i in range(20, n - 1):
            day = d[i]
            if day < START or day > END:
                continue
            if pc[i] <= 0 or c[i] <= 0 or amt[i] < MIN_AMT or c[i] < MIN_PX:
                continue
            d1 = c[i] / pc[i] - 1
            d2 = c[i - 1] / pc[i - 1] - 1 if pc[i - 1] > 0 else 0
            d3 = c[i - 2] / pc[i - 2] - 1 if pc[i - 2] > 0 else 0
            if not (d1 < 0 and d2 < 0 and d3 < 0):
                continue
            ret5 = c[i] / c[i - 5] - 1
            if ret5 > -0.06:
                continue
            if c[i] >= sum(c[i - 19:i + 1]) / 20:
                continue
            if ld.get(day, 0) < 8:
                continue
            sig.append((day, code, -ret5))
    sig.sort(key=lambda x: (x[0], -x[2]))
    return sig


def pick(sig, ind, topk=TOPK, cap=0):
    """cap=0 不限制；cap=1/2 表示同行业最多几只"""
    by = defaultdict(list)
    for d, code, sc in sig:
        by[d].append((sc, code))
    out = {}
    for d, lst in by.items():
        chosen, used = [], defaultdict(int)
        for sc, code in sorted(lst, key=lambda x: -x[0]):
            k = ind.get(code, "?")
            if cap and used[k] >= cap:
                continue
            chosen.append(code)
            used[k] += 1
            if len(chosen) >= topk:
                break
        out[d] = chosen
    return out


def trades(picks, idx, capmap):
    """次日开盘买、持 HOLD 日收盘卖（止损 0）。返回含入场/出场日期的交易。"""
    tr = []
    for d, codes in picks.items():
        nxt = capmap.get(d)
        if not nxt:
            continue
        for code in codes:
            rows = idx.get(code)
            if not rows:
                continue
            dd, o, h, l, c, pc, amt, pos = rows
            k = pos.get(nxt)
            if k is None:
                continue
            i = pos[d]
            prev_close = c[i]
            if o[k] <= 0 or prev_close <= 0:
                continue
            if o[k] >= round(prev_close * (1 + oos.board_pct(code, "")) , 2) - 0.011:
                continue
            if o[k] / prev_close - 1 > 0.095:
                continue
            j = k + HOLD - 1
            if j >= len(dd):
                continue
            exit_d = dd[j]
            gross = c[j] / o[k] - 1
            net = gross - BUY - SELL
            tr.append(dict(sig=d, code=code, entry_date=nxt, exit_date=exit_d,
                           entry=o[k], exit=c[j], net=net, gross=gross))
    return tr


def stats(v, tr=None):
    if not v:
        return dict(n=0)
    n = len(v)
    mean = sum(v) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in v) / max(1, n - 1))
    t = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    wins = [x for x in v if x > 0]
    losses = [x for x in v if x <= 0]
    pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else 99.0
    return dict(n=n, win=len(wins) / n, avg=mean, med=sorted(v)[n // 2], t=t, pf=pf,
                best=max(v), worst=min(v))


def portfolio(tr, idx, cal, topk=TOPK):
    """等权组合模拟：每天按 topk 分仓、当日可取现金。返回净值序列与指标。"""
    by_entry = defaultdict(list)
    for x in tr:
        by_entry[x["entry_date"]].append(x)
    open_pos = []
    eq = 1.0
    curve = []
    daily = []
    idxset = set(cal)
    last_eq = 1.0
    peak = 1.0
    mdd = 0.0
    for t in cal:
        # 平掉到期的（昨日收盘已卖，这里只移除）
        open_pos = [p for p in open_pos if p["exit_date"] > t]
        for x in by_entry.get(t, []):
            if len(open_pos) >= topk:
                break
            open_pos.append(x)
        ret = 0.0
        for p in open_pos:
            rows = idx[p["code"]]
            dd, o, h, l, c, pc, amt, pos = rows
            k = pos.get(t)
            if k is None:
                continue
            if t == p["entry_date"]:
                r = c[k] / o[k] - 1 - BUY
            else:
                r = c[k] / c[k - 1] - 1
                if t == p["exit_date"]:
                    # 收盘卖出：用收盘价算，卖出费单列
                    r = c[k] / c[k - 1] - 1 - SELL
            ret += r / topk
        eq *= (1 + ret)
        daily.append(ret)
        curve.append((t, eq))
        peak = max(peak, eq)
        mdd = min(mdd, eq / peak - 1)
        open_pos = [p for p in open_pos if p["exit_date"] > t]
    if not daily:
        return dict(nav=1.0, cagr=0.0, mdd=0.0, sharpe=0.0, days=0)
    yrs = len(cal) / 244.0
    cagr = eq ** (1 / yrs) - 1 if yrs > 0 else 0
    mu = sum(daily) / len(daily)
    sd = math.sqrt(sum((x - mu) ** 2 for x in daily) / max(1, len(daily) - 1))
    sharpe = mu / sd * math.sqrt(244) if sd > 0 else 0
    return dict(nav=eq, cagr=cagr, mdd=mdd, sharpe=sharpe, days=len(daily))


def main():
    pool, bars = load_hist()
    print("[build] 涨跌停…", flush=True)
    bars_list = {}
    for c, b in bars.items():
        if isinstance(b, list):          # duckdb 源：已是 [(date,o,h,l,c,pc,amt)]
            bars_list[c] = [(r[0],) + tuple(r[1:]) for r in b]
        else:                            # jsonl 源：{date: (o,h,l,c,pc,amt)}
            bars_list[c] = [(d,) + tuple(v) for d, v in sorted(b.items())]
    limit, lu, ld = oos.build(pool, bars_list)
    del bars_list
    idx = arrs(bars)
    cal = sorted({d for rows in bars.values() for d in rows if START <= d <= END})
    capmap = {cal[i]: cal[i + 1] for i in range(len(cal) - 1)}
    ind = {c: ((p.get("industry") or "?")[:3]) for c, p in pool.items()}
    print(f"[build] {len(cal)} 个交易日 {cal[0]} ~ {cal[-1]}", flush=True)

    sig = ice_signals(pool, idx, lu, ld)
    print(f"[sig] 冰点信号 {len(sig)} 条（{len({s[0] for s in sig})} 个交易日）", flush=True)

    res = {"meta": dict(start=cal[0], end=cal[-1], days=len(cal), stocks=len(pool),
                        signals=len(sig), hold=HOLD, topk=TOPK, buy=BUY, sell=SELL)}
    rows = []
    for cap, name in ((0, "不限制（现状）"), (2, "同行业最多 2 只"), (1, "同行业最多 1 只")):
        pk = pick(sig, ind, TOPK, cap)
        tr = trades(pk, idx, capmap)
        v = [x["net"] for x in tr]
        s = stats(v)
        pf = portfolio(tr, idx, cal, TOPK)
        # 同日 3 只里同行业 >=2 的占比
        dup = 0
        for d, codes in pk.items():
            if len(codes) >= 2:
                sec = [ind.get(c, "?") for c in codes]
                if len(set(sec)) < len(sec):
                    dup += 1
        dup_rate = dup / max(1, len([1 for d in pk if len(pk[d]) >= 2]))
        yby = defaultdict(list)
        for x in tr:
            yby[x["sig"][:4]].append(x["net"])
        y = {k: dict(n=len(v2), avg=sum(v2) / len(v2), win=sum(1 for z in v2 if z > 0) / len(v2))
             for k, v2 in sorted(yby.items())}
        r = dict(mode=name, cap=cap, **s, nav=pf["nav"], cagr=pf["cagr"], mdd=pf["mdd"],
                 sharpe=pf["sharpe"], dup_rate=dup_rate, years=y)
        rows.append(r)
        res.setdefault("modes", []).append(r)
        print(f"\n=== {name} cap={cap} ===")
        print(f"  n={s['n']} 胜率={s['win']*100:.1f}% 均={s['avg']*100:+.2f}% 中位={s['med']*100:+.2f}% "
              f"t={s['t']:+.2f} PF={s['pf']:.2f} 最差={s['worst']*100:+.1f}%")
        print(f"  组合净值={pf['nav']:.3f} 年化={pf['cagr']*100:+.1f}% 最大回撤={pf['mdd']*100:.1f}% "
              f"夏普={pf['sharpe']:.2f} 同行业重复日占比={dup_rate*100:.0f}%")
        for k, vv in y.items():
            print(f"    {k}: n={vv['n']:4d} 均={vv['avg']*100:+.2f}% 胜率={vv['win']*100:.0f}%", flush=True)

    os.makedirs(os.path.join(HERE, "out"), exist_ok=True)
    json.dump(res, open(os.path.join(HERE, "out", "sector_test.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    print("\n[done] out/sector_test.json")


if __name__ == "__main__":
    main()
