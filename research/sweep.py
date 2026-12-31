# -*- coding: utf-8 -*-
"""参数敏感性：把「炒股养家·冰点」和「乔帮主·回踩5日线」两条规则，
在持有天数 × 止损宽度 两个维度上扫一遍，看哪一档真的站得住。

数据：data/hist(2024-01 起) + 项目 shard(2026-06 起，同日覆盖)，主板，
      剔除 ST/退、价格<2、成交额<2 亿；成本 单边 0.125% + 卖出印花 0.05%。

输出：out/sweep.json 与终端表格。
"""
import os, sys, json, glob, math
from collections import defaultdict, Counter

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from oos import load, build, board_pct, ma, f   # noqa: E402

MIN_AMT = 2e8
MIN_PX = 2.0
BUY_FEE = 0.00125
SELL_FEE = 0.00125 + 0.0005      # 含印花税


def main_pool(pool):
    out = {}
    for c, p in pool.items():
        if not (c.startswith("sh.60") or c.startswith("sz.00")):
            continue
        nm = (p.get("name") or "").upper()
        if "ST" in nm or "退" in nm:
            continue
        out[c] = p
    return out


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


def signals(kind, pool, bars, idx, limit, lu, ld):
    """返回 [(date, code, score)]，同一天按 score 降序取前 3"""
    sig = []
    for code, p in pool.items():
        if code not in idx:
            continue
        d, o, h, l, c, pc, amt, pos = idx[code]
        n = len(d)
        if n < 26:
            continue
        for i in range(20, n - 1):
            if pc[i] <= 0 or c[i] <= 0 or amt[i] < MIN_AMT or c[i] < MIN_PX:
                continue
            if kind == "ice":
                if i < 5:
                    continue
                d1 = c[i] / pc[i] - 1
                d2 = c[i - 1] / pc[i - 1] - 1 if pc[i - 1] > 0 else 0
                d3 = c[i - 2] / pc[i - 2] - 1 if pc[i - 2] > 0 else 0
                if not (d1 < 0 and d2 < 0 and d3 < 0):
                    continue
                ret5 = c[i] / c[i - 5] - 1
                if ret5 > -0.06:
                    continue
                m20 = sum(c[i - 19:i + 1]) / 20
                if c[i] >= m20:
                    continue
                if ld.get(d[i], 0) < 8:
                    continue
                ret5 = c[i] / c[i - 5] - 1
                sig.append((d[i], code, -ret5))          # 跌得越多越靠前
            else:                                        # pullback5
                m5 = sum(c[i - 4:i + 1]) / 5
                if m5 <= 0:
                    continue
                if not (l[i] <= m5 * 1.02 and c[i] >= m5 * 0.98):
                    continue
                amt5 = sum(amt[i - 5:i]) / 5
                if amt5 <= 0 or amt[i] / amt5 > 1.0:
                    continue
                if c[i] <= sum(c[i - 19:i + 1]) / 20:
                    continue
                if c[i] / c[i - 20] - 1 <= 0.05:
                    continue
                sig.append((d[i], code, amt[i]))         # 成交额越大越靠前
    sig.sort(key=lambda x: (x[0], -x[2]))
    return sig


def run(sig, idx, limit, dates, hold, stop, gate=None, lu=None, ld=None, topk=3, cap=None):
    by = defaultdict(list)
    for d, code, sc in sig:
        by[d].append((sc, code))
    tr = []
    for d in sorted(by):
        if gate and not gate(d, lu, ld):
            continue
        nxt = cap.get(d) if cap else None
        if nxt is None:
            continue
        picks = [c for _, c in sorted(by[d], key=lambda x: -x[0])[:topk]]
        for code in picks:
            rows = idx.get(code)
            if not rows:
                continue
            dd, o, h, l, c, pc, amt, pos = rows
            k = pos.get(nxt)
            if k is None:
                continue
            o1 = o[k]
            prev_close = c[pos[d]]
            if o1 <= 0 or prev_close <= 0:
                continue
            if o1 >= round(prev_close * (1 + board_pct(code, "")), 2) - 0.001:
                continue                                  # 一字板买不到
            if o1 / prev_close - 1 > 0.095:
                continue                                  # 开盘抢不到
            entry = o1
            sp = entry * (1 - stop) if stop else None
            exit_px, why = None, "hold"
            for j in range(1, hold):
                q = k + j
                if q >= len(dd):
                    break
                if sp and l[q] <= sp:
                    exit_px = min(o[q], sp)
                    why = "stop"
                    break
                if j == hold - 1:
                    exit_px = c[q]
                    why = "hold"
            if exit_px is None:
                continue
            gross = exit_px / entry - 1
            net = gross - BUY_FEE - SELL_FEE
            tr.append(dict(date=d, code=code, entry=entry, exit=exit_px, why=why,
                           gross=gross, net=net))
    return tr


def rep(tr):
    if not tr:
        return dict(n=0)
    v = [t["net"] for t in tr]
    n = len(v)
    mean = sum(v) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in v) / max(1, n - 1))
    tstat = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    wins = [x for x in v if x > 0]
    losses = [x for x in v if x <= 0]
    pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else 99.0
    return dict(n=n, win=len(wins) / n, avg=mean, med=sorted(v)[n // 2],
                t=tstat, pf=pf, best=max(v), worst=min(v),
                stop_rate=sum(1 for x in tr if x["why"] == "stop") / n)


def main():
    print("[load] 读历史分片…", flush=True)
    pool, bars = load()
    pool = main_pool(pool)
    print(f"[load] 主板股票 {len(pool)} 只", flush=True)
    print("[build] 算涨跌停…", flush=True)
    limit, lu, ld = build(pool, bars)
    dates = sorted({d for c in bars for d in [r[0] for r in bars[c]]})
    cap = {dates[i]: dates[i + 1] for i in range(len(dates) - 1)}
    idx = arrs(bars)
    print(f"[build] {len(dates)} 个交易日 {dates[0]} ~ {dates[-1]}", flush=True)

    def gate_repair(d, lu_, ld_):
        return len(lu_.get(d, [])) >= 60 and ld_.get(d, 0) <= 15

    def gate_repair_split(d, lu_, ld_):
        return len(lu_.get(d, [])) >= 45 and ld_.get(d, 0) <= 25

    out = {"grid": [], "meta": {"stocks": len(pool), "days": len(dates),
                                "start": dates[0], "end": dates[-1]}}
    for kind in ("ice", "pullback5"):
        print(f"[sig] {kind}…", flush=True)
        sig = signals(kind, pool, bars, idx, limit, lu, ld)
        print(f"[sig] {kind} 信号 {len(sig)} 条", flush=True)
        gates = [(None, "全部")] if kind == "ice" else [
            (None, "全部"), (gate_repair, "修复档"), (gate_repair_split, "修复+分歧")]
        for hold in (3, 5, 8):
            for stop in (0.03, 0.04, 0.05, 0.0):
                for g, gname in gates:
                    tr = run(sig, idx, limit, dates, hold, stop, g, lu, ld, cap=cap)
                    r = rep(tr)
                    r.update(kind=kind, hold=hold, stop=stop or None, gate=gname)
                    out["grid"].append(r)
                    print(f"  {kind} hold={hold} stop={(stop or 0)*100:.0f}% {gname}: "
                          f"n={r['n']} 胜率={r['win']*100:.1f}% 均={r['avg']*100:+.2f}% "
                          f"t={r['t']:+.2f} PF={r['pf']:.2f} 止损率={r['stop_rate']*100:.0f}%", flush=True)
    json.dump(out, open(os.path.join(HERE, "out", "sweep.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    print("[done] out/sweep.json")


if __name__ == "__main__":
    main()
