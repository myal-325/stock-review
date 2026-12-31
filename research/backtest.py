# -*- coding: utf-8 -*-
"""回测 daily.pick() 的那套选股规则。

规则（与 daily.py 一致）：
  候选 = 当日封板(收盘==涨停价) & 行业属当日封板家数前三 & 连板>=2
  次日挂限价单在 hi = 收盘*0.97，当日最低<=hi 即成交（成交价 min(开盘, hi)）
  止损 = lo*0.93（lo = max(MA5, 收盘*0.93)），或统一 -7%
  持有 N 天后按收盘平仓

用法： python backtest.py
"""
import glob
import json
import os
import statistics as st
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
DATA = os.path.join(PROJ, "_data")
POOL = os.path.join(PROJ, "_pool.json")
OUT = os.path.join(HERE, "out")
START = "2026-08-03"      # 引擎 warmup，之前的形态不可靠
FEE = 0.0012              # 双边成本（印花税+佣金）


# ---------- 基础规则 ----------
def board_pct(code, name):
    """真实涨跌停幅度（不是 9.5% 检测阈值）"""
    n = (name or "").upper()
    if "ST" in n:
        return 0.05
    if code.startswith("sz.30") or code.startswith("sh.68"):
        return 0.20
    if code.startswith("bj."):
        return 0.30
    return 0.10


def f(x):
    try:
        return float(x)
    except Exception:
        return 0.0


def load():
    pool = {p["code"]: p for p in json.load(open(POOL, encoding="utf-8"))}
    bars = defaultdict(list)
    for fp in sorted(glob.glob(os.path.join(DATA, "shard_*.jsonl"))):
        for line in open(fp, encoding="utf-8"):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except Exception:
                continue
            code = obj.get("code")
            for r in obj.get("rows") or []:
                if len(r) < 9:
                    continue
                c = f(r[5])
                if c <= 0:
                    continue
                bars[code].append((r[0], f(r[2]), f(r[3]), f(r[4]), c, f(r[6]), f(r[8]), f(r[9])))
    for code in bars:
        bars[code].sort(key=lambda x: x[0])
    return pool, bars


def build_flags(pool, bars):
    """(code,date) -> 封板连板数；0 表示未封板。另返回每日跌停家数。"""
    limit = {}
    lu_by_date = defaultdict(list)
    ld_by_date = defaultdict(int)
    for code, rows in bars.items():
        name = pool.get(code, {}).get("name", "")
        pct = board_pct(code, name)
        cnt = 0
        for i, r in enumerate(rows):
            date, o, h, l, c, pc, amt, to = r
            if pc <= 0:
                cnt = 0
                continue
            lim = round(pc * (1 + pct), 2)
            if c > lim * 1.35 or c < pc * 0.65:   # 新股/异常
                cnt = 0
                continue
            if abs(c - lim) <= max(0.011, c * 0.0012):
                cnt += 1
                limit[(code, date)] = cnt
                lu_by_date[date].append(code)
            else:
                cnt = 0
            rlim = round(pc * (1 - pct), 2)
            if abs(c - rlim) <= max(0.011, c * 0.0012):
                ld_by_date[date] += 1
    return limit, lu_by_date, ld_by_date


def ma(rows, i, n):
    if i + 1 < n:
        return 0.0
    s = [rows[j][4] for j in range(i - n + 1, i + 1)]
    return sum(s) / n if all(x > 0 for x in s) else 0.0


def make_picks(date, lu_codes, limit, pool, bars, idx, sector_filter):
    """复刻 daily.pick()，返回 [(code, lo, hi, board)]"""
    sec_cnt = defaultdict(int)
    for code in lu_codes:
        sec_cnt[pool.get(code, {}).get("industry", "")] += 1
    top = [s for s, _ in sorted(sec_cnt.items(), key=lambda x: -x[1])[:sector_filter]]
    picks = []
    for code in lu_codes:
        info = pool.get(code, {})
        if sector_filter and info.get("industry") not in top:
            continue
        board = limit.get((code, date), 0)
        if board < 2:
            continue
        rows = bars.get(code) or []
        i = idx.get((code, date))
        if i is None:
            continue
        close = rows[i][4]
        m5 = ma(rows, i, 5)
        if not m5 or close <= 0:
            continue
        lo = max(m5, close * 0.93)
        hi = close * 0.97
        if lo >= hi:
            continue
        picks.append((code, round(lo, 2), round(hi, 2), board))
    # 排序：连板多的优先，同板数成交额大的优先
    picks.sort(key=lambda x: (-x[3], -f(bars[x[0]][idx[(x[0], date)]][6])))
    return picks[:2]


def run(pool, bars, limit, lu_by_date, dates, sector_filter=3, hold=3, stop_mode="lo",
        max_hold=None, ld_by_date=None, gate=False):
    """返回逐笔交易列表"""
    idx = {}
    for code, rows in bars.items():
        for i, r in enumerate(rows):
            idx[(code, r[0])] = i
    pos = {code: i for (code, _), i in idx.items()}  # unused
    trades = []
    horizon = max_hold or hold
    for di, date in enumerate(dates):
        if date < START or di + 1 >= len(dates):
            continue
        if gate and ld_by_date:
            n_lu, n_ld = len(lu_by_date.get(date, [])), ld_by_date.get(date, 0)
            if n_ld >= 40 or n_lu <= 20:      # 杀跌档：空仓
                continue
        picks = make_picks(date, lu_by_date.get(date, []), limit, pool, bars, idx, sector_filter)
        nxt = dates[di + 1]
        for code, lo, hi, board in picks:
            rows = bars.get(code) or []
            j = idx.get((code, nxt))
            if j is None:
                continue
            o, h, l, c = rows[j][1], rows[j][2], rows[j][3], rows[j][4]
            if l > hi:                      # 没回踩到，未成交
                trades.append(dict(code=code, date=date, entry_date=nxt, status="miss",
                                   board=board, ret=0.0))
                continue
            entry = min(o, hi) if o > 0 else hi
            if entry <= 0:
                continue
            stop = round(lo * 0.93, 2) if stop_mode == "lo" else round(entry * 0.93, 2)
            if stop >= entry:
                stop = round(entry * 0.93, 2)
            k_end = min(j + horizon, len(rows) - 1)
            exit_price, exit_date, why = None, None, ""
            for k in range(j, k_end + 1):
                r = rows[k]
                if k > j:                    # 入场当日不触发止损（简化）
                    if r[1] and r[1] <= stop:
                        exit_price, exit_date, why = r[1], r[0], "gap_stop"
                        break
                    if r[3] <= stop:
                        exit_price, exit_date, why = stop, r[0], "stop"
                        break
                if k == k_end:
                    exit_price, exit_date, why = r[4], r[0], "time"
            if exit_price is None:
                trades.append(dict(code=code, date=date, entry_date=nxt, status="open",
                                   board=board, ret=0.0))
                continue
            ret = (exit_price / entry - 1) - FEE
            trades.append(dict(code=code, date=date, entry_date=nxt, status="ok", board=board,
                               entry=round(entry, 2), exit=round(exit_price, 2),
                               exit_date=exit_date, why=why, ret=round(ret, 5)))
    return trades


def stats(trades):
    ok = [t for t in trades if t["status"] == "ok"]
    miss = [t for t in trades if t["status"] == "miss"]
    if not ok:
        return dict(n=0, n_fill=0, n_miss=len(miss))
    rets = [t["ret"] for t in ok]
    win = [r for r in rets if r > 0]
    loss = [r for r in rets if r <= 0]
    pw = sum(win) / len(win) if win else 0
    pl = sum(loss) / len(loss) if loss else 0
    pf = (sum(win) / abs(sum(loss))) if loss else float("inf")
    # 简单复利：每笔 8% 仓位，按入场日期顺序
    eq, curve = 1.0, []
    for t in sorted(ok, key=lambda x: (x["entry_date"], x["code"])):
        eq *= (1 + 0.08 * t["ret"])
        curve.append(eq)
    peak, mdd = 1.0, 0.0
    for v in curve:
        peak = max(peak, v)
        mdd = min(mdd, v / peak - 1)
    return dict(
        n=len(trades), n_fill=len(ok), n_miss=len(miss),
        fill_rate=len(ok) / max(1, len(ok) + len(miss)),
        win_rate=len(win) / len(ok), avg_win=pw, avg_loss=pl, pf=pf,
        expectancy=sum(rets) / len(rets), median=st.median(rets),
        best=max(rets), worst=min(rets),
        stop_hits=sum(1 for t in ok if t["why"] in ("stop", "gap_stop")),
        equity=eq, mdd=mdd,
    )


def fmt(tag, s):
    if not s.get("n_fill"):
        return f"{tag:28s} 无成交"
    return (f"{tag:28s} 笔数{s['n_fill']:4d} 成交率{s['fill_rate']*100:5.1f}% "
            f"胜率{s['win_rate']*100:5.1f}% 均盈{s['avg_win']*100:+5.2f}% 均亏{s['avg_loss']*100:+5.2f}% "
            f"PF{s['pf']:4.2f} 期望{s['expectancy']*100:+5.2f}% 净值{s['equity']:5.3f} 回撤{s['mdd']*100:5.1f}%")


def main():
    pool, bars = load()
    limit, lu_by_date, ld_by_date = build_flags(pool, bars)
    dates = sorted(lu_by_date)
    print(f"数据 {len(bars)} 只 / {len(dates)} 个交易日 / {dates[0]} ~ {dates[-1]}")
    print(f"回测区间 {START} ~ {dates[-1]}，规则=每日取前2只，次日限价回踩买入\n")

    rows_out = []
    for sf, sf_name in ((3, "前三板块"), (1, "仅第一板块"), (0, "不限板块")):
        for hold in (3, 5):
            for sm, sm_name in (("lo", "止损=lo*0.93"), ("entry", "止损=-7%")):
                trades = run(pool, bars, limit, lu_by_date, dates, sf, hold, sm,
                             ld_by_date=ld_by_date, gate=True)
                s = stats(trades)
                s.update(sector=sf_name, hold=hold, stop=sm_name)
                rows_out.append(s)
                print(fmt(f"{sf_name} 持{hold}日 {sm_name}", s))

    # 基线：所有封板(含首板)，次日同样回踩买入，持3日
    print("\n--- 不加杀跌档总闸（每天都开单）---")
    for sf, sf_name in ((3, "前三板块"), (0, "不限板块")):
        trades = run(pool, bars, limit, lu_by_date, dates, sf, 5, "lo", ld_by_date=ld_by_date, gate=False)
        print(fmt(f"无闸 {sf_name} 持5日", stats(trades)))
    # 上面 sector=0 仍要求连板>=2；这里单独做"全封板首板也算"的对照
    print("\n分层：按连板数分组（前三板块/持5日/-7%止损）")
    trades = run(pool, bars, limit, lu_by_date, dates, 3, 5, "lo", ld_by_date=ld_by_date, gate=True)
    ok = [t for t in trades if t["status"] == "ok"]
    for b in (2, 3, 4):
        sub = [t["ret"] for t in ok if t["board"] == b] if b < 4 else [t["ret"] for t in ok if t["board"] >= 4]
        if sub:
            print(f"  {b}{'+' if b == 4 else ''}板: n={len(sub):3d} 胜率{sum(1 for x in sub if x>0)/len(sub)*100:5.1f}% "
                  f"期望{sum(sub)/len(sub)*100:+5.2f}%")

    os.makedirs(OUT, exist_ok=True)
    json.dump(rows_out, open(os.path.join(OUT, "backtest.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)
    print(f"\n[saved] {os.path.join(OUT,'backtest.json')}")


if __name__ == "__main__":
    main()
