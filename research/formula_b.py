# -*- coding: utf-8 -*-
"""政视财经「波段公式 1.1 版」逐条实现 + 分段回测

公式（从视频画面逐帧读出的源码）：
    MID:=MA(C,20); TMP:=STD(C,20);
    TOP:=MID+2*TMP; BOTTOM:=MID-2*TMP;
    BOLLB:(C-BOTTOM)/(TOP-BOTTOM);
    WIDTH:0.6*(TOP-BOTTOM)/MID;
    DIF:=EMA(C,12)-EMA(C,26); DEA:=EMA(DIF,9); MACD:=2*(DIF-DEA);
    SD:=REF(C,1)<REF(C,2) AND REF(C,2)<REF(C,3);
    B:=CROSS(BOLLB,WIDTH) AND MACD>=REF(MACD,1) AND NOT(SD);
    S:=REF(BOLLB,1)>1 AND BOLLB<1;

口径：信号日 t 收盘算，t+1 开盘买，持 N 日收盘卖（N=1,3,5,10）；
     成本双边 0.30%（买 0.125% + 卖 0.175%，含印花）；
     池子：沪深主板、剔 ST/退、信号日成交额 >= 2 亿、收盘 >= 2 元。
分段：用个股自身状态（信号日）
     上坡 = C>MA60 且 MA20 十日斜率 >= +2%
     下坡 = C<MA60 且 MA20 十日斜率 <= -2%
     震荡 = 其余
"""
import io
import json
import os
import sys
import glob
import statistics as st

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HIST = "data/hist"
POOL = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股\_pool.json"
COST = 0.003
HORIZONS = (1, 3, 5, 10)
MIN_AMT = 2e8
MIN_PRICE = 2.0
MIN_BARS = 70


def load_pool():
    with io.open(POOL, encoding="utf-8") as f:
        pool = json.load(f)
    keep, name = {}, {}
    for p in pool:
        c = p["code"]                      # sh.600000
        n = p.get("name") or ""
        name[c] = n
        if not (c.startswith("sh.60") or c.startswith("sz.00")):
            continue
        if "ST" in n.upper() or "退" in n:
            continue
        keep[c] = 1
    return keep, name


def ema(x, n):
    a = 2.0 / (n + 1)
    out = x.copy()
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def roll_mean(x, n):
    c = x.cumsum()
    out = x.copy()
    out[:] = 0.0
    out[n - 1:] = (c[n - 1:] - np.concatenate(([0.0], c[:-n]))) / n
    out[: n - 1] = float("nan")
    return out


def roll_std(x, n):
    m = roll_mean(x, n)
    m2 = roll_mean(x * x, n)
    v = m2 - m * m
    v[v < 0] = 0.0
    return np.sqrt(v)


import numpy as np  # noqa: E402  (放在函数定义后，避免污染顶部)


def main():
    keep, _ = load_pool()
    print(f"[pool] 主板非 ST 共 {len(keep)} 只")

    recs = []          # (code, date, seg, feats, fwd returns)
    base = {h: {"all": [], "up": [], "down": [], "range": []} for h in HORIZONS}
    sig = {h: {"all": [], "up": [], "down": [], "range": []} for h in HORIZONS}
    n_sig = 0
    n_bar = 0

    files = sorted(glob.glob(os.path.join(HIST, "shard_*.jsonl")))
    for fi, path in enumerate(files):
        with io.open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                raw = obj.get("code", "")
                code = raw if "." in raw else raw[:2] + "." + raw[2:]
                if code not in keep:
                    continue
                rows = obj.get("rows") or []
                rows = [r for r in rows if r[4] not in ("", None)]
                if len(rows) < MIN_BARS:
                    continue
                rows.sort(key=lambda r: r[0])
                d = [r[0] for r in rows]
                o = np.array([float(r[1]) for r in rows])
                hh = np.array([float(r[2]) for r in rows])
                ll = np.array([float(r[3]) for r in rows])
                c = np.array([float(r[4]) for r in rows])
                amt = np.array([float(r[6]) for r in rows])
                n = len(c)

                mid = roll_mean(c, 20)
                tmp = roll_std(c, 20)
                top, bot = mid + 2 * tmp, mid - 2 * tmp
                width = np.where(top > bot, 0.6 * (top - bot) / mid, np.nan)
                bollb = np.where(top > bot, (c - bot) / (top - bot), np.nan)

                dif = ema(c, 12) - ema(c, 26)
                dea = ema(dif, 9)
                macd = 2 * (dif - dea)

                ma20 = mid
                ma60 = roll_mean(c, 60)
                slope20 = np.full(n, np.nan)
                slope20[10:] = ma20[10:] / ma20[:-10] - 1.0

                # CROSS(BOLLB, WIDTH) = 今日 bollb>width 且 昨日 bollb<=width
                prev_b = np.concatenate(([np.nan], bollb[:-1]))
                prev_w = np.concatenate(([np.nan], width[:-1]))
                cross = (bollb > width) & (prev_b <= prev_w)
                macd_up = macd >= np.concatenate(([np.nan], macd[:-1]))
                # SD: ref(c,1)<ref(c,2) 且 ref(c,2)<ref(c,3)
                sd = np.zeros(n, dtype=bool)
                if n > 4:
                    sd[3:] = (c[2:-1] < c[1:-2]) & (c[1:-2] < c[:-3])
                B = cross & macd_up & (~sd)

                ok = (~np.isnan(bollb)) & (~np.isnan(width)) & (~np.isnan(ma60)) & (~np.isnan(slope20))
                liquid = (amt >= MIN_AMT) & (c >= MIN_PRICE)

                for i in range(MIN_BARS, n - 10):
                    if not ok[i] or not liquid[i]:
                        continue
                    if c[i] > ma60[i] and slope20[i] >= 0.02:
                        seg = "up"
                    elif c[i] < ma60[i] and slope20[i] <= -0.02:
                        seg = "down"
                    else:
                        seg = "range"
                    entry = o[i + 1]
                    if entry <= 0:
                        continue
                    n_bar += 1
                    is_sig = bool(B[i])
                    if is_sig:
                        n_sig += 1
                    for hz in HORIZONS:
                        if i + hz >= n:
                            continue
                        r = c[i + hz] / entry - 1.0 - COST
                        base[hz]["all"].append(r)
                        base[hz][seg].append(r)
                        if is_sig:
                            sig[hz]["all"].append(r)
                            sig[hz][seg].append(r)
        print(f"  [{fi+1}/{len(files)}] 累计股票日 {n_bar:,} 信号 {n_sig:,}", flush=True)

    def stat(xs):
        if len(xs) < 30:
            return None
        m = st.mean(xs)
        sd_ = st.stdev(xs) if len(xs) > 1 else 0.0
        t = m / (sd_ / (len(xs) ** 0.5)) if sd_ else 0.0
        win = sum(1 for v in xs if v > 0) / len(xs)
        return dict(n=len(xs), mean=m * 100, t=t, win=win * 100, med=st.median(xs) * 100)

    out = {"bars": n_bar, "signals": n_sig, "cost": COST, "rows": []}
    for hz in HORIZONS:
        for grp in ("all", "up", "range", "down"):
            s = stat(sig[hz][grp])
            b = stat(base[hz][grp])
            row = {"h": hz, "seg": grp, "sig": s, "base": b}
            out["rows"].append(row)

    with io.open("out/formula_b.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(f"\n[总] 股票日 {n_bar:,}｜B 信号 {n_sig:,}（命中率 {n_sig/max(n_bar,1)*100:.2f}%）｜成本 {COST*100:.2f}%\n")
    hdr = f"{'持有':>4} {'分段':<6} {'信号n':>8} {'信号均值':>9} {'t':>7} {'胜率':>7} {'基准均值':>9} {'超额':>8}"
    print(hdr)
    print("-" * len(hdr))
    label = {"all": "全部", "up": "上坡", "range": "震荡", "down": "下坡"}
    for hz in HORIZONS:
        for grp in ("all", "up", "range", "down"):
            s = stat(sig[hz][grp])
            b = stat(base[hz][grp])
            if not s:
                print(f"{hz:>3}日 {label[grp]:<6} {s['n'] if s else 0:>8}  样本不足")
                continue
            ex = s["mean"] - (b["mean"] if b else 0)
            print(f"{hz:>3}日 {label[grp]:<6} {s['n']:>8} {s['mean']:>8.2f}% {s['t']:>7.2f} {s['win']:>6.1f}% "
                  f"{(b['mean'] if b else 0):>8.2f}% {ex:>+7.2f}%")
        print()
    print("[out] out/formula_b.json")


if __name__ == "__main__":
    main()
