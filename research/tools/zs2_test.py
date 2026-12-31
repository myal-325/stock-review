# -*- coding: utf-8 -*-
"""政视财经 11-23 公布的选股公式：5 年回测 + 周五信号的事后核对。

公式（视频画面，逐字）：
  MID:=MA(C,20); TMP:=STD(C,20); TOP:=MID+2*TMP; BOTTOM:=MID-2*TMP;
  BOLLB:=(C-BOTTOM)/(TOP-BOTTOM); DIF:=EMA(C,12)-EMA(C,26); DEA:=EMA(DIF,9);
  MACD:=2*(DIF-DEA); SD:=REF(C,1)<REF(C,2) AND REF(C,2)<REF(C,3);
  B条件:=CROSS(BOLLB,WIDTH) AND MACD>=REF(MACD,1) AND NOT(SD); XG:B条件;

口径：主板非 ST/退、价≥2、额≥2 亿、次日开盘买、持 3/5/10 日收盘卖、成本 0.30%。
"""
import json, os, glob, statistics, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HIST = os.path.join(HERE, "data", "hist10")
START, END = "2021-11-22", "2026-11-19"
COST = 0.00125 + 0.00175


def load():
    pool = {}
    for p in glob.glob(os.path.join(HERE, "data", "_pool.json")):
        pass
    bars = {}
    for f in sorted(glob.glob(os.path.join(HIST, "shard_*.jsonl"))):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                code = r.get("code") or r.get("c")
                if not code:
                    continue
                for row in r.get("rows") or []:
                    bars.setdefault(code, []).append(tuple(row))
    names = {}
    pf = os.path.join(HERE, "data", "_pool.json")
    if os.path.exists(pf):
        for k, v in json.load(open(pf, encoding="utf-8")).items():
            names[k] = v
    return bars, names


def ma(xs, n, i):
    if i + 1 < n:
        return None
    return sum(xs[i - n + 1:i + 1]) / n


def std(xs, n, i):
    if i + 1 < n:
        return None
    seg = xs[i - n + 1:i + 1]
    m = sum(seg) / n
    return (sum((x - m) ** 2 for x in seg) / n) ** 0.5


def ema_series(xs, n):
    out, k = [], 2 / (n + 1)
    prev = None
    for x in xs:
        prev = x if prev is None else x * k + prev * (1 - k)
        out.append(prev)
    return out


def run():
    bars, names = load()
    rows = []      # (date, code, close, next_open, c3, c5, c10)
    sig_live = []  # 2026-11-20 信号
    base = {3: [], 5: [], 10: []}
    sig = {3: [], 5: [], 10: []}
    total_days = 0
    for code, b in bars.items():
        if not code.startswith(("sh60", "sz00")):
            continue
        nm = (names.get(code) or {}).get("name", "") if isinstance(names.get(code), dict) else ""
        if any(x in nm for x in ("ST", "退")):
            continue
        b.sort()
        n = len(b)
        if n < 90:
            continue
        c = [x[4] for x in b]
        d12, d26 = ema_series(c, 12), ema_series(c, 26)
        dif = [a - z for a, z in zip(d12, d26)]
        dea = ema_series(dif, 9)
        macd = [2 * (a - z) for a, z in zip(dif, dea)]
        for i in range(60, n - 11):
            date = b[i][0]
            if not (START <= date <= END) and date != "2026-11-20":
                continue
            m, s = ma(c, 20, i), std(c, 20, i)
            if m is None or s is None or m == 0:
                continue
            top, bot = m + 2 * s, m - 2 * s
            if top - bot <= 0:
                continue
            bollb = (c[i] - bot) / (top - bot)
            width = 0.6 * (top - bot) / m
            m2, s2 = ma(c, 20, i - 1), std(c, 20, i - 1)
            if m2 is None or s2 is None or m2 == 0:
                continue
            t2, b2 = m2 + 2 * s2, m2 - 2 * s2
            bollb_p = (c[i - 1] - b2) / (t2 - b2) if t2 - b2 > 0 else 0
            width_p = 0.6 * (t2 - b2) / m2
            cross = bollb > width and bollb_p <= width_p
            macd_up = macd[i] >= macd[i - 1]
            sd = c[i - 1] < c[i - 2] and c[i - 2] < c[i - 3]
            hit = cross and macd_up and not sd
            amt = b[i][6]
            ok_pool = c[i] >= 2 and amt >= 2e8
            if not ok_pool:
                continue
            if START <= date <= END:
                total_days += 1
                nxt = b[i + 1][1]
                for h in (3, 5, 10):
                    if i + h >= n:
                        continue
                    r = b[i + h][4] / nxt - 1 - COST
                    base[h].append(r)
                    if hit:
                        sig[h].append(r)
            if date == "2026-11-20" and hit:
                sig_live.append(code)
    return base, sig, sig_live, total_days, bars, names


def stat(xs):
    n = len(xs)
    if n < 2:
        return (n, 0, 0, 0, 0)
    m = sum(xs) / n
    sd = statistics.pstdev(xs) or 1e-9
    t = m / (sd / n ** 0.5)
    return (n, m * 100, statistics.median(xs) * 100, t, sum(1 for x in xs if x > 0) / n * 100)


if __name__ == "__main__":
    base, sig, live, total_days, bars, names = run()
    print(f"[样本] 合格股票日 {total_days:,}")
    for h in (3, 5, 10):
        bn, bm, bmd, bt, bw = stat(base[h])
        sn, sm, smd, st, sw = stat(sig[h])
        print(f"[{h:>2}日] 信号 n={sn:>6} 均{sm:+.2f}% 中位{smd:+.2f}% 胜率{sw:.1f}% t={st:+.2f}"
              f" | 基准 均{bm:+.2f}% | 超额 {sm-bm:+.2f}pp")
    json.dump({"live_20261120": sorted(set(live))}, open(os.path.join(HERE, "out", "zs2_live.json"), "w"), ensure_ascii=False)
    print(f"[11-20 信号] {len(set(live))} 只：{' '.join(sorted(set(live))[:30])}")
