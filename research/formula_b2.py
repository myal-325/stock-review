# -*- coding: utf-8 -*-
"""「布林顶底」指标三版本对比回测

截图里 App（11196 人安装 / 4.8 分 / 分类「抄底逃顶」，介绍："s点适合逃顶使用，b点可以配合价格背离使用"）
公开展示的源码是：
    MID:=MA(CLOSE,20); TMP:=STD(CLOSE,20);
    TOP:=MID+2*TMP; BOTTOM:=MID-2*TMP;
    BOLLB:(CLOSE-BOTTOM)/(TOP-BOTTOM),COLORRED;
    WIDTH:0.6*(TOP-BOTTOM)/MID,colorgreen;
    B条件:=CROSS(BOLLB,WIDTH);
    S条件:=REF(BOLLB,1)>1 AND BOLLB<1;
    DRAWTEXT(...) HORLINE(...) DRAWTEXT_FIX(...)

注意：这一版没有 MACD、没有 SD 过滤 —— 与视频里讲的「1.1 版」不是同一份。
本脚本同时测三个变体：
    pure  = 截图原版：CROSS(BOLLB,WIDTH)
    macd  = 只加 MACD 抬头
    v11   = 视频 1.1 版：CROSS + MACD 抬头 + NOT(SD)
另测 S 点（逃顶）后续走势，以及「B 点 + 底背离」组合。
"""
import io
import json
import os
import sys
import glob
import statistics as st

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

import numpy as np

HIST = os.environ.get("HIST_DIR", "data/hist")
POOL = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股\_pool.json"
COST = 0.003
HORIZONS = (1, 3, 5, 10)
MIN_AMT = 2e8
MIN_PRICE = 2.0
MIN_BARS = 70


def load_pool():
    with io.open(POOL, encoding="utf-8") as f:
        pool = json.load(f)
    keep = {}
    for p in pool:
        c = p["code"]
        n = p.get("name") or ""
        if not (c.startswith("sh.60") or c.startswith("sz.00")):
            continue
        if "ST" in n.upper() or "退" in n:
            continue
        keep[c] = 1
    return keep


def ema(x, n):
    a = 2.0 / (n + 1)
    out = x.copy()
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def roll_mean(x, n):
    c = x.cumsum()
    out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n - 1:] - np.concatenate(([0.0], c[:-n]))) / n
    return out


def roll_std(x, n):
    m = roll_mean(x, n)
    m2 = roll_mean(x * x, n)
    v = m2 - m * m
    v[v < 0] = 0.0
    return np.sqrt(v)


VARIANTS = ("pure", "macd", "v11")


def main():
    keep = load_pool()
    print(f"[pool] 主板非 ST {len(keep)} 只")

    sig = {v: {h: [] for h in HORIZONS} for v in VARIANTS}
    base = {h: [0, 0.0, 0.0, 0] for h in HORIZONS}   # n, sum, sumsq, wins
    seq = {h: [] for h in HORIZONS}          # S 点
    yr = {}                                  # (variant, h) -> [(year, ret)]
    n_bar = 0
    n_sig = {v: 0 for v in VARIANTS}
    n_seq = 0
    n_div = 0
    div = {h: [] for h in HORIZONS}          # B 点 + 底背离

    for fi, path in enumerate(sorted(glob.glob(os.path.join(HIST, "shard_*.jsonl")))):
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
                rows = [r for r in (obj.get("rows") or []) if r[4] not in ("", None)]
                if len(rows) < MIN_BARS:
                    continue
                rows.sort(key=lambda r: r[0])
                dates = [str(r[0]) for r in rows]
                o = np.array([float(r[1]) for r in rows])
                c = np.array([float(r[4]) for r in rows])
                amt = np.array([float(r[6]) for r in rows])
                n = len(c)

                mid = roll_mean(c, 20)
                tmp = roll_std(c, 20)
                top, bot = mid + 2 * tmp, mid - 2 * tmp
                span = np.where(top > bot, top - bot, np.nan)
                width = 0.6 * span / mid
                bollb = (c - bot) / span

                dif = ema(c, 12) - ema(c, 26)
                dea = ema(dif, 9)
                macd = 2 * (dif - dea)

                prev_b = np.concatenate(([np.nan], bollb[:-1]))
                prev_w = np.concatenate(([np.nan], width[:-1]))
                cross = (bollb > width) & (prev_b <= prev_w)
                macd_up = macd >= np.concatenate(([np.nan], macd[:-1]))
                sd = np.zeros(n, dtype=bool)
                if n > 4:
                    sd[3:] = (c[2:-1] < c[1:-2]) & (c[1:-2] < c[:-3])
                S = np.zeros(n, dtype=bool)
                S[1:] = (bollb[:-1] > 1) & (bollb[1:] < 1)

                ok = (~np.isnan(bollb)) & (~np.isnan(width))
                liquid = (amt >= MIN_AMT) & (c >= MIN_PRICE)

                years = [str(x)[:4] for x in dates]
                for i in range(MIN_BARS, n - 10):
                    if not ok[i] or not liquid[i]:
                        continue
                    entry = o[i + 1]
                    if entry <= 0:
                        continue
                    n_bar += 1
                    flags = {
                        "pure": bool(cross[i]),
                        "macd": bool(cross[i] and macd_up[i]),
                        "v11": bool(cross[i] and macd_up[i] and not sd[i]),
                    }
                    # 底背离：价格创 40 日新低，但 DIF 高于上一低点
                    is_div = False
                    if i > 45:
                        win = c[i - 40:i + 1]
                        if c[i] <= win.min() + 1e-9:
                            prev_low = int(np.argmin(win[:-1]))
                            if dif[i] > dif[i - 40 + prev_low]:
                                is_div = True
                    for hz in HORIZONS:
                        j = i + hz
                        if j >= n:
                            continue
                        r = c[j] / entry - 1.0 - COST
                        ba = base[hz]
                        ba[0] += 1; ba[1] += r; ba[2] += r * r
                        if r > 0: ba[3] += 1
                        for v in VARIANTS:
                            if flags[v]:
                                sig[v][hz].append(r)
                                yr.setdefault((v, hz), []).append((years[i], r))
                        if S[i]:
                            seq[hz].append(r)
                        if flags["pure"] and is_div:
                            div[hz].append(r)
                    for v in VARIANTS:
                        if flags[v]:
                            n_sig[v] += 1
                    if S[i]:
                        n_seq += 1
                    if flags["pure"] and is_div:
                        n_div += 1
        print(f"  [{fi+1}/8] bars {n_bar:,} pure {n_sig['pure']:,} seq {n_seq:,}", flush=True)

    def stat(xs):
        if len(xs) < 30:
            return None
        m = st.mean(xs)
        sd_ = st.stdev(xs) if len(xs) > 1 else 0.0
        t = m / (sd_ / (len(xs) ** 0.5)) if sd_ else 0.0
        win = sum(1 for x in xs if x > 0) / len(xs)
        return dict(n=len(xs), mean=m * 100, t=t, win=win * 100, med=st.median(xs) * 100)

    def bstat(ba):
        n, ssum, ssq, wins = ba
        if n < 30:
            return None
        m = ssum / n
        var = max(ssq / n - m * m, 0.0)
        sd_ = var ** 0.5
        t = m / (sd_ / (n ** 0.5)) if sd_ else 0.0
        return dict(n=n, mean=m * 100, t=t, win=wins / n * 100, med=m * 100)

    out = {"bars": n_bar, "counts": n_sig, "seq": n_seq, "div": n_div}
    rows = []
    for hz in HORIZONS:
        b = bstat(base[hz])
        for v in VARIANTS:
            s = stat(sig[v][hz])
            rows.append({"kind": v, "h": hz, "sig": s, "base": b})
        s = stat(seq[hz])
        rows.append({"kind": "S点", "h": hz, "sig": s, "base": b})
        s = stat(div[hz])
        rows.append({"kind": "B+背离", "h": hz, "sig": s, "base": b})
    out["rows"] = rows
    with io.open("out/formula_b2.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)

    print(f"\n[总] 股票日 {n_bar:,}｜pure {n_sig['pure']:,}｜macd {n_sig['macd']:,}｜v11 {n_sig['v11']:,}"
          f"｜S点 {n_seq:,}｜B+背离 {n_div:,}｜成本 {COST*100:.2f}%\n")
    hdr = f"{'持有':>4} {'版本':<8} {'n':>7} {'均值':>8} {'t':>7} {'胜率':>7} {'基准':>8} {'超额':>8}"
    print(hdr)
    print("-" * 66)
    for hz in HORIZONS:
        b = bstat(base[hz])
        print(f"  -- 持有 {hz} 日（基准 {b['mean']:+.2f}% / n={b['n']:,}）")
        for v in VARIANTS + ("S点", "B+背离"):
            s = stat(sig[v][hz]) if v in VARIANTS else stat(seq[hz] if v == "S点" else div[hz])
            if not s:
                print(f"     {v:<8} 样本不足")
                continue
            print(f"     {v:<8} {s['n']:>7} {s['mean']:>7.2f}% {s['t']:>7.2f} {s['win']:>6.1f}% "
                  f"{b['mean']:>7.2f}% {s['mean']-b['mean']:>+7.2f}%")
        print()
    print("\n[分年] pure 版 10 日")
    for v in ("pure",):
        bucket = {}
        for y, r in yr.get((v, 10), []):
            k = "2015-2017" if y <= "2017" else "2018-2019" if y <= "2019" else "2020-2021" if y <= "2021" else "2022-2023" if y <= "2023" else "2024-2026"
            bucket.setdefault(k, []).append(r)
        for k in sorted(bucket):
            xs = bucket[k]
            if len(xs) < 30:
                continue
            m = st.mean(xs) * 100
            t = m / (st.stdev(xs) / (len(xs) ** 0.5)) * 100 if len(xs) > 1 else 0
            win = sum(1 for x in xs if x > 0) / len(xs) * 100
            print(f"     {k}  n={len(xs):>6}  均值 {m:>6.2f}%  t={t:>6.2f}  胜率 {win:>5.1f}%")
    print("[out] out/formula_b2.json")


if __name__ == "__main__":
    main()
