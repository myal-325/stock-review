#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""验证「低位涨停蓄力 → 只做潜伏」这条说法。

口径（尽量贴原话）：
  1. 回看 750 个交易日（≈3 年）；
  2. 该窗口内至少出现过 MIN_LU 次涨停（触板即算，含炸板）；
  3. 今日收盘价仍在 3 年最低价上方 35% 以内（= 位置低）；
  4. 今日涨停（触板）—— 视为「启动日」；
  5. 次日开盘买入，持 3/5/10 个交易日收盘卖出，成本单边 0.125%+印花 0.05%。

对照基准：同一批股票所有交易日的同口径前瞻收益。

输出 out/base_launch.json
"""
import json, math, os, sys, glob

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "data", "hist10")
OUT = os.path.join(HERE, "out", "base_launch.json")

MIN_LU = 2          # 3 年内至少涨停次数
LOOKBACK = 750      # 回看窗口（交易日）
LOW_BAND = 0.35     # 距离 3 年最低价不超过 +35%
HOLDS = (3, 5, 10)
COST = 0.00125 + 0.00175   # 买 + 卖（含印花）


def load():
    stocks = {}
    for f in sorted(glob.glob(os.path.join(DATA, "shard_*.jsonl"))):
        with open(f, encoding="utf-8") as fh:
            for line in fh:
                try:
                    o = json.loads(line)
                except Exception:
                    continue
                code = o.get("code", "")
                if "." not in code:
                    code = code[:2] + "." + code[2:]
                rows = []
                for r in o.get("rows", []):
                    try:
                        d = r[0]
                        op, hi, lo, cl, pc = (float(r[1]), float(r[2]), float(r[3]),
                                              float(r[4]), float(r[5]))
                        amt = float(r[6])
                    except Exception:
                        continue
                    if op <= 0 or cl <= 0 or pc <= 0:
                        continue
                    rows.append((d, op, hi, lo, cl, pc, amt))
                rows.sort(key=lambda x: x[0])
                if len(rows) > 300:
                    stocks[code] = rows
    return stocks


def stats(vals):
    n = len(vals)
    if n < 30:
        return None
    m = sum(vals) / n
    var = sum((v - m) ** 2 for v in vals) / max(1, n - 1)
    sd = math.sqrt(var)
    t = m / (sd / math.sqrt(n)) if sd > 0 else 0.0
    s = sorted(vals)
    med = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    win = sum(1 for v in vals if v > 0) / n
    return dict(n=n, mean=round(m * 100, 2), med=round(med * 100, 2),
                t=round(t, 2), win=round(win * 100, 1))


def main():
    stocks = load()
    print(f"[load] {len(stocks)} stocks")
    sig = {h: [] for h in HOLDS}
    base = {h: [] for h in HOLDS}
    n_sig = 0
    n_days = 0
    per_year = {}

    for code, rows in stocks.items():
        c = [r[4] for r in rows]
        h = [r[2] for r in rows]
        lo = [r[3] for r in rows]
        pc = [r[5] for r in rows]
        op = [r[1] for r in rows]
        # 涨停判定：最高价触及涨停价（主板 10%，四舍五入到分）
        is_lu = [False] * len(rows)
        for i in range(len(rows)):
            lim = round(pc[i] * 1.10, 2)
            if h[i] >= lim - 0.005:
                is_lu[i] = True

        n = len(rows)
        # 滚动 750 日的最低与涨停次数（滑动窗口，O(n)）
        lu_cnt = 0
        for i in range(n):
            j = i - LOOKBACK
            if j >= 0 and is_lu[j]:
                lu_cnt -= 1
            if is_lu[i]:
                lu_cnt += 1
            if i < LOOKBACK + 1:
                continue
            win_lo = min(lo[j + 1:i + 1])
            n_days += 1
            for hold in HOLDS:
                k = i + 1 + hold - 1          # 次日开盘买，持 hold 日收盘卖
                if k < n and op[i + 1] > 0:
                    r = c[k] / op[i + 1] - 1 - COST
                    base[hold].append(r)
            if lu_cnt >= MIN_LU and c[i] <= win_lo * (1 + LOW_BAND) and is_lu[i]:
                if i + 1 >= n or op[i + 1] <= 0:
                    continue
                ok = True
                for hold in HOLDS:
                    k = i + 1 + hold - 1
                    if k >= n:
                        ok = False
                if not ok:
                    continue
                n_sig += 1
                yr = rows[i][0][:4]
                per_year[yr] = per_year.get(yr, 0) + 1
                for hold in HOLDS:
                    k = i + 1 + hold - 1
                    sig[hold].append(c[k] / op[i + 1] - 1 - COST)

    res = dict(rule=dict(min_lu=MIN_LU, lookback=LOOKBACK, low_band=LOW_BAND,
                         cost=round(COST, 5), holds=list(HOLDS)),
               universe=len(stocks), stock_days=n_days, signals=n_sig,
               per_year=dict(sorted(per_year.items())),
               signal={str(h): stats(sig[h]) for h in HOLDS},
               baseline={str(h): stats(base[h]) for h in HOLDS})
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
