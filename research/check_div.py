# -*- coding: utf-8 -*-
"""核对「指数新低 + MACD 白线不新低 = 底背离 → 反弹」这条说法。

上一版用「左右各 10 根的局部低点」做样本，天然有偏（局部低点后面当然会弹）。
这一版改成事件研究：
  事件 = 收盘创 60 日新低（且是过去 250 日里最低的那一批，避免同一段下跌重复计数）
  分组 = 与该股上一个 60 日新低相比：白线(DIF)更高 → 背离；更低 → 无背离
  度量 = 事件日收盘买入，5/10/20 日后的收益、20 日内最大涨幅、以及「10 日内是否出现 ≥3% 反弹」
  基准 = 同一样本里所有交易日的无条件前向收益（知道大盘平均在涨多少）
"""
import os, sys, json, math, urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))

UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}


def kline(code, start="2020-01-01", end="2026-11-18"):
    url = (f"https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?"
           f"param={code},day,{start},{end},1500,")
    req = urllib.request.Request(url, headers=UA)
    raw = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8"))
    dd = raw["data"]
    if isinstance(dd, list):                 # 有的代码返回列表
        rows = dd or []
    else:
        d = dd[code]
        rows = d.get("day") or d.get("qfqday") or []
    return [(r[0], float(r[1]), float(r[2])) for r in rows]      # date, open, close


def ema(vals, n):
    k = 2.0 / (n + 1)
    out, prev = [], vals[0]
    for v in vals:
        prev = v * k + prev * (1 - k)
        out.append(prev)
    return out


def macd(closes):
    dif = [a - b for a, b in zip(ema(closes, 12), ema(closes, 26))]
    return dif


def stat(v, label):
    if not v:
        print(f"    {label}: n=0")
        return
    m = sum(v) / len(v)
    win = sum(1 for x in v if x > 0) / len(v)
    sd = math.sqrt(sum((x - m) ** 2 for x in v) / max(1, len(v) - 1))
    t = m / (sd / math.sqrt(len(v))) if sd > 0 else 0
    print(f"    {label}: n={len(v)} 均={m*100:+.2f}% 胜率={win*100:.0f}% t={t:+.2f} "
          f"中位={sorted(v)[len(v)//2]*100:+.2f}%")


def run(name, code):
    rows = kline(code)
    dates = [r[0] for r in rows]
    closes = [r[2] for r in rows]
    dif = macd(closes)
    n = len(closes)

    # ── 事件：60 日新低，且 250 日内没有更早的同类事件（去重）
    events, last_ev = [], -999
    for i in range(60, n):
        if closes[i] == min(closes[i - 59:i + 1]) and closes[i] < min(closes[max(0, i - 250):i] or [1e9]):
            if i - last_ev >= 10:            # 同一段下跌不重复计数
                events.append(i)
                last_ev = i

    groups = {"背离": [], "无背离": [], "首次": []}
    for i in events:
        prev = None
        for j in reversed(events):
            if j < i - 20:
                prev = j
                break
        if prev is None:
            groups["首次"].append(i)
        elif dif[i] > dif[prev]:
            groups["背离"].append(i)
        else:
            groups["无背离"].append(i)

    print(f"\n=== {name}（{dates[0]} ~ {dates[-1]}，{n} 根）===")
    print("  事件明细（日期 收盘 DIF 归类）：")
    for i in events:
        prev = None
        for j in reversed(events):
            if j < i - 10:
                prev = j
                break
        tag = "首次" if prev is None else ("背离" if dif[i] > dif[prev] else "无背离")
        print(f"    {dates[i]} {closes[i]:8.2f} DIF {dif[i]:8.2f}  {tag}")
    print(f"  60 日新低事件 {len(events)} 次；背离 {len(groups['背离'])}、无背离 {len(groups['无背离'])}、首次 {len(groups['首次'])}")

    def fwd(i, k):
        return closes[i + k] / closes[i] - 1 if i + k < n else None

    def bounce(i, k=10, tgt=0.03):
        for j in range(1, k + 1):
            if i + j < n and closes[i + j] / closes[i] - 1 >= tgt:
                return j
        return None

    def maxup(i, k=20):
        seg = closes[i + 1:min(n, i + k + 1)]
        return (max(seg) / closes[i] - 1) if seg else None

    for key in ("背离", "无背离", "首次"):
        g = groups[key]
        if not g:
            continue
        print(f"  【{key}】")
        for k in (5, 10, 20):
            stat([x for x in (fwd(i, k) for i in g) if x is not None], f"{k} 日收益")
        mu = [x for x in (maxup(i) for i in g) if x is not None]
        if mu:
            print(f"    20 日内最大涨幅: 中位 {sorted(mu)[len(mu)//2]*100:+.2f}%，"
                  f"≥3% 的 {sum(1 for x in mu if x >= 0.03)}/{len(mu)}")
        bt = [bounce(i) for i in g]
        ok = [x for x in bt if x]
        if ok:
            print(f"    10 日内出现 ≥3% 反弹: {len(ok)}/{len(g)}，中位 {sorted(ok)[len(ok)//2]} 个交易日")
        else:
            print(f"    10 日内出现 ≥3% 反弹: 0/{len(g)}")

    base5 = [fwd(i, 5) for i in range(60, n - 5)]
    base10 = [fwd(i, 10) for i in range(60, n - 10)]
    print("  【无条件基准（所有交易日）】")
    stat(base5, "5 日收益")
    stat(base10, "10 日收益")

    # 当前状态
    i = n - 1
    prev = None
    for j in reversed(events):
        if j < i - 5:
            prev = j
            break
    print(f"  当前 {dates[i]} 收 {closes[i]:.2f}，DIF {dif[i]:.2f}；"
          f"上一个 60 日新低 {dates[prev] if prev else '-'} 收 {closes[prev] if prev else 0:.2f}，"
          f"DIF {dif[prev] if prev else 0:.2f}")
    if prev:
        print(f"    → 价格{'更低' if closes[i] < closes[prev] else '没有更低'}、"
              f"白线{'更高（背离成立）' if dif[i] > dif[prev] else '没有更高（还不算背离）'}；"
              f"DIF 昨日 {dif[i-1]:.2f} → 今日 {dif[i]:.2f}"
              f"（{'拐头向上' if dif[i] > dif[i-1] else '还在往下'}）")


def breadth():
    p = json.load(open(os.path.join(HERE, "data", "market_panel.json"), encoding="utf-8"))
    rows = p["rows"] if isinstance(p, dict) and "rows" in p else p
    dates = [r["date"] for r in rows]
    lu = [r["lu"] for r in rows]
    ld = [r["ld"] for r in rows]
    hits, days, fwd = [], [], []
    for i in range(len(rows) - 1):
        if ld[i] >= 70 and lu[i] <= 45:
            hits.append(dates[i])
            fwd.append((sum(lu[i + 1:i + 4]) / 3 if i + 3 < len(rows) else None, lu[i]))
            for k in range(1, 11):
                if i + k < len(rows) and lu[i + k] >= 60:
                    days.append(k)
                    break
    print(f"\n=== 宽度（{dates[0]} ~ {dates[-1]}）===")
    print(f"  跌停≥70 且 涨停≤45：{len(hits)} 次")
    if days:
        print(f"  之后涨停回到 60+：中位 {sorted(days)[len(days)//2]} 个交易日，"
              f"最短 {min(days)}，最长 {max(days)}，10 日内没回去 {len(hits)-len(days)} 次")


if __name__ == "__main__":
    run("上证指数", "sh000001")
    run("沪深300", "sh000300")
    run("创业板指", "sz399006")
    breadth()
