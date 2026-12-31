# -*- coding: utf-8 -*-
"""历史相似形态：高位3日急涨 + 当日封板 -> 之后 1/3/5/10 日走势。
用法: python tools/similar_case.py [--r3 0.18] [--r20 0.40] [--ten]
口径: 主板样本(data/hist10)，买次日开盘、卖第 n 日收盘，成本双边 0.30%。
"""
import json, glob, sys, statistics as st

COST = 0.003


def load():
    out = []
    for f in sorted(glob.glob('data/hist10/shard_*.jsonl')):
        with open(f, encoding='utf-8') as fh:
            for line in fh:
                d = json.loads(line)
                out.append((d['code'], d['rows']))
    return out


def limit(pre, name=''):
    return round(pre * 1.1, 2)


def analyze(r3=0.18, r20=0.40):
    data = load()
    hits = []
    base = []
    for code, rows in data:
        n = len(rows)
        for i in range(21, n - 11):
            d, o, h, l, c, pre, amt = rows[i]
            if pre <= 0 or c <= 0:
                continue
            lu = limit(pre)
            if abs(h - lu) > 0.011 or abs(c - lu) > 0.011:
                continue  # 当日必须封板
            c3 = rows[i - 3][4]
            c20 = rows[i - 20][4]
            if c3 <= 0 or c20 <= 0:
                continue
            if c / c3 - 1 < r3 or c / c20 - 1 < r20:
                continue
            hits.append((code, d, i, rows))
    # 基准：全样本
    for code, rows in data:
        for i in range(21, len(rows) - 11):
            base.append((code, i, rows))

    def fwd(rows, i, n):
        o1 = rows[i + 1][1]
        cN = rows[i + n][4]
        if o1 <= 0 or cN <= 0:
            return None
        return cN / o1 - 1 - COST

    def gap(rows, i):
        return rows[i + 1][1] / rows[i][4] - 1

    res = {}
    for n in (1, 3, 5, 10):
        hs = [fwd(r, i, n) for _, _, i, r in hits]
        hs = [x for x in hs if x is not None]
        bs = [fwd(r, i, n) for _, i, r in base]
        bs = [x for x in bs if x is not None]
        res[n] = (hs, bs)

    gaps = [gap(r, i) for _, _, i, r in hits]
    gaps = [x for x in gaps if x is not None]
    print(f"样本数 {len(hits)}｜平均次日开盘 {statistics.mean(gaps)*100:+.2f}%｜"
          f"高开比例 {sum(1 for g in gaps if g>0)/len(gaps)*100:.1f}%")
    print(f"{'持有':>4} {'样例均值':>9} {'样例中位':>9} {'胜率':>6} {'基准均值':>9} {'超额':>7} {'t':>6}")
    for n, (hs, bs) in res.items():
        m = st.mean(hs); md = st.median(hs)
        wr = sum(1 for x in hs if x > 0) / len(hs) * 100
        bm = st.mean(bs)
        t = m / (st.stdev(hs) / len(hs) ** 0.5)
        print(f"{n:>3}日 {m*100:>8.2f}% {md*100:>8.2f}% {wr:>5.1f}% {bm*100:>8.2f}% "
              f"{(m-bm)*100:>+6.2f}pp {t:>6.2f}")
    return hits, res


if __name__ == '__main__':
    import statistics
    r3 = float(sys.argv[sys.argv.index('--r3') + 1]) if '--r3' in sys.argv else 0.18
    r20 = float(sys.argv[sys.argv.index('--r20') + 1]) if '--r20' in sys.argv else 0.40
    hits, res = analyze(r3, r20)
    print("\n近 20 个样例（代码 日期 之后3日/5日）：")
    for code, d, i, rows in hits[-20:]:
        r = rows
        f3 = r[i + 3][4] / r[i + 1][1] - 1 - COST if i + 3 < len(r) else None
        f5 = r[i + 5][4] / r[i + 1][1] - 1 - COST if i + 5 < len(r) else None
        print(f"  {code} {d} 3日{f3*100:+.1f}% 5日{f5*100:+.1f}%")
