"""S20（乔帮主 · 回踩 5 日线缩量低吸，gate=repair）极端行情压力测试。

口径
  · 样本 data/hist10（3266 只沪深主板，含退市 shard_delisted）
  · 信号 = picks._sig_pullback5 同口径：L<=MA5*1.02 且 C>=MA5*0.98、amt/前5日均量<=1.0、
           C/C[-20]-1>5%、C>MA20（i>=21）
  · 闸门 repair：当日涨停家数>=LU_MIN 且 跌停家数<=LD_MAX
        hist10 只有主板（约 3266 只），与全市场（约 5224 只）不同口径 →
        默认按池子比例缩放阈值（60*0.625≈38、15*0.625≈9），可用 --raw 用原始 60/15
  · 撮合：t 日收盘出信号 → t+1 开盘买（一字板跳过、开盘涨幅>9.5% 不追）→ 持 3 日收盘卖
  · 成本双边 0.3%；每笔等权（不做 8 只上限，方便看信号本身）
输出
  out/stress_s20.json + 控制台表格
"""
from __future__ import annotations

import collections
import io
import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data", "hist10")
OUT = os.path.join(HERE, "out", "stress_s20.json")

WINDOWS = [
    ("股灾 2015", "2015-06-12", "2015-08-31"),
    ("熔断 2016", "2016-01-04", "2016-01-29"),
    ("熊市 2018", "2018-01-02", "2018-12-28"),
    ("近两年 2024+", "2024-01-02", "2026-11-13"),
    ("全期", "2015-01-05", "2026-11-19"),
]
LU_MIN_RAW, LD_MAX_RAW = 60, 15
SHRINK = 3266.0 / 5224.0       # 主板池 / 全市场
COST = 0.003
HOLD = 3


def iter_codes():
    """逐条产出 (code, rows)，rows 为 [date, open, high, low, close, preclose, amt]。"""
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
                if len(rows) > 60:
                    yield o["code"], rows


def limit_pct(code):
    """主板一律 10%（hist10 里没有 300/688/8xx）。"""
    return 0.10


def breadth(verbose=True):
    """一遍扫全样本，返回 {date: [涨停家数, 跌停家数]}。"""
    t0 = time.time()
    lu = collections.Counter()
    ld = collections.Counter()
    rsum = collections.Counter()
    rcnt = collections.Counter()
    n = 0
    for code, rows in iter_codes():
        n += 1
        p = limit_pct(code)
        for r in rows:
            pre = r[5]
            if not pre or pre <= 0:
                continue
            up = round(pre * (1 + p), 2)
            dn = round(pre * (1 - p), 2)
            hi, lo, cl = r[2], r[3], r[4]
            if cl is not None:
                rsum[r[0]] += cl / pre - 1.0
                rcnt[r[0]] += 1
            if hi is not None and cl is not None and hi >= up - 0.004 and cl >= up - 0.004:
                lu[r[0]] += 1
            elif lo is not None and cl is not None and lo <= dn + 0.004 and cl <= dn + 0.004:
                ld[r[0]] += 1
    eq = {d: rsum[d] / rcnt[d] for d in rcnt if rcnt[d]}
    if verbose:
        print(f"  广度扫描：{n} 只，{len(lu)} 个交易日，{time.time()-t0:.1f}s")
    return lu, ld, eq


def signal_at(rows, i):
    """pullback(ma=5, tol=0.02, max_vr=1.0)。"""
    if i < 21:
        return False
    cl = [rows[j][4] for j in range(i - 20, i + 1)]
    if any(not x for x in cl):
        return False
    C, L, amt = rows[i][4], rows[i][3], rows[i][6]
    if not C or not L or not amt:
        return False
    m5 = sum(cl[-5:]) / 5.0
    m20 = sum(cl) / 20.0
    if C <= m20:
        return False
    c20 = cl[0]
    if not c20 or c20 <= 0 or (C / c20 - 1) <= 0.05:
        return False
    if not (L <= m5 * 1.02 and C >= m5 * 0.98):
        return False
    prev5 = [rows[j][6] for j in range(i - 5, i)]
    if any((not x) for x in prev5):
        return False
    base = sum(prev5) / 5.0
    if base <= 0 or (amt / base) > 1.0:
        return False
    return True


def simulate(repair, verbose=True):
    """在 repair 日找信号并模拟。返回 trades 列表。"""
    t0 = time.time()
    trades = []
    n = 0
    for code, rows in iter_codes():
        n += 1
        L = len(rows)
        for i in range(21, L - 4):
            d = rows[i][0]
            if d not in repair:
                continue
            if not signal_at(rows, i):
                continue
            b = rows[i + 1]
            o1, h1, l1 = b[1], b[2], b[3]
            if not o1:
                continue
            c0 = rows[i][4]
            if not c0 or c0 <= 0:
                continue
            if (h1 is not None and l1 is not None and h1 == l1 == o1):   # 一字板
                continue
            if (o1 / c0 - 1) > 0.095:
                continue
            s = rows[i + HOLD]
            sell = s[4]
            if not sell:
                continue
            ret = (sell * (1 - COST / 2)) / (o1 * (1 + COST / 2)) - 1
            trades.append(dict(code=code, sig=d, buy=b[0], sell=s[0],
                               entry=o1, exit=sell, ret=round(ret * 100, 3)))
    if verbose:
        print(f"  信号扫描：{n} 只，命中 {len(trades)} 笔，{time.time()-t0:.1f}s")
    return trades


def stats(trades, days_in_win):
    """单笔统计 + 按买入日聚合的组合曲线（80% 仓位、逐日复利）。"""
    if not trades:
        return None
    rets = sorted(t["ret"] for t in trades)
    n = len(rets)
    wins = [x for x in rets if x > 0]
    losses = [x for x in rets if x < 0]
    gw, gl = sum(wins), -sum(losses)
    # 按买入日聚合
    by_day = collections.defaultdict(list)
    for t in trades:
        by_day[t["buy"]].append(t["ret"])
    nav, peak, mdd = 1.0, 1.0, 0.0
    day_rets = []
    for d in days_in_win:
        rs = by_day.get(d)
        if not rs:
            continue
        r = (sum(rs) / len(rs)) / 100.0 * 0.8
        day_rets.append(r)
        nav *= (1 + r)
        peak = max(peak, nav)
        mdd = min(mdd, nav / peak - 1)
    return dict(
        n=n, win=len(wins), loss=len(losses),
        wr=round(len(wins) / n * 100, 1),
        mean=round(sum(rets) / n, 3),
        median=round(rets[n // 2], 3),
        worst=round(rets[0], 2), best=round(rets[-1], 2),
        pf=round(gw / gl, 2) if gl > 0 else None,
        nav=round(nav, 4), mdd=round(mdd * 100, 2),
        trade_days=len(day_rets),
        worst_day=round(min(day_rets) * 100, 2) if day_rets else 0.0,
    )


def main():
    lu_min = max(1, round(LU_MIN_RAW * SHRINK))
    ld_max = max(1, round(LD_MAX_RAW * SHRINK))
    print("▍S20 极端行情压力测试（乔帮主 · 回踩 5 日线缩量低吸，持 3 日、成本 0.3%）")
    lu, ld, eq = breadth()
    days = sorted(lu)
    # 等权主板指数（用于大盘过滤）
    idx, lvl = {}, 1.0
    for d in days:
        lvl *= (1 + eq.get(d, 0.0))
        idx[d] = lvl
    ma20 = {}
    for i, d in enumerate(days):
        if i >= 19:
            ma20[d] = sum(idx[x] for x in days[i - 19:i + 1]) / 20.0

    def base(d):
        return lu.get(d, 0) >= lu_min and ld.get(d, 0) <= ld_max

    def base_raw(d):
        return lu.get(d, 0) >= LU_MIN_RAW and ld.get(d, 0) <= LD_MAX_RAW

    def bull(d):
        return base(d) and d in ma20 and idx[d] > ma20[d]

    def dd5(d):
        i = days.index(d)
        if i < 5:
            return False
        return base(d) and idx[d] / idx[days[i - 5]] - 1 > -0.06

    gates = [
        ("scale", "主板池缩放 38/9（只做 repair）", base),
        ("raw", "原始 60/15", base_raw),
        ("bull", "scale + 等权主板指数站上 MA20", bull),
        ("dd5", "scale + 等权主板指数 5 日跌幅未超 6%", dd5),
        ("off", "关闭闸门（全交易日）", lambda d: True),
    ]
    result = {"params": dict(cost=COST, hold=HOLD, shrink=round(SHRINK, 4)),
              "breadth": {"days": len(days)}, "gates": {}}
    for gname, glabel, pred in gates:
        rep = set(d for d in days if pred(d))
        print(f"\n▍{glabel} → 开仓日 {len(rep)}/{len(days)} 天"
              f"（{len(rep)/len(days)*100:.1f}%）")
        trades = simulate(rep, verbose=False)
        gres = {"label": glabel, "open_days": len(rep),
                "trades": len(trades), "windows": {}}
        print(f"  {'窗口':<10}{'笔数':>7}{'胜率%':>8}{'均值%':>9}{'中位%':>9}"
              f"{'最差%':>9}{'PF':>7}{'净值':>9}{'回撤%':>9}{'最差日%':>9}")
        for name, a, b in WINDOWS:
            sub = [t for t in trades if a <= t["sig"] <= b]
            win_days = [d for d in days if a <= d <= b]
            st = stats(sub, win_days)
            if not st:
                print(f"  {name:<10}{0:>7}{'—':>8}")
                gres["windows"][name] = {"n": 0}
                continue
            print(f"  {name:<10}{st['n']:>7}{st['wr']:>8.1f}{st['mean']:>9.2f}"
                  f"{st['median']:>9.2f}{st['worst']:>9.2f}{(st['pf'] or 0):>7.2f}"
                  f"{st['nav']:>9.3f}{st['mdd']:>9.1f}{st['worst_day']:>9.2f}")
            gres["windows"][name] = st
        result["gates"][gname] = gres
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with io.open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)
    print(f"\n  结果已写 {OUT}")


if __name__ == "__main__":
    main()
