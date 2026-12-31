# -*- coding: utf-8 -*-
"""涨停次日：高开幅度 vs 当日承接（用 hist10 主板，近似检验「次日预期」那套说法）

口径：
- 涨停：主板（sh60/sz000/sz001/sz002），当日 chg >= 9.8% 且 收盘 == 最高（封板）
- 次日：gap = open/preclose - 1（高开幅度）；intra = close/open - 1（开盘后承接）
- 另算次日全天 chg 与后 3/5 日收益
"""
import json
import glob
import os

HERE = os.path.dirname(os.path.abspath(__file__))
SHARDS = sorted(glob.glob(os.path.join(HERE, "data", "hist10", "shard_*.jsonl")))

BUCKETS = [
    ("<-4%", lambda g: g < -4),
    ("-4~-2%", lambda g: -4 <= g < -2),
    ("-2~0%", lambda g: -2 <= g < 0),
    ("0~2%", lambda g: 0 <= g < 2),
    ("2~4%", lambda g: 2 <= g < 4),
    ("4~6%", lambda g: 4 <= g < 6),
    ("6~8%", lambda g: 6 <= g < 8),
    (">8%", lambda g: g >= 8),
]


def is_main(code):
    return code.startswith(("sh60", "sz000", "sz001", "sz002"))


def main():
    agg = {name: {"n": 0, "intra": [], "chg": [], "f3": [], "f5": [], "up": 0,
                  "premium": []} for name, _ in BUCKETS}
    total = 0
    for path in SHARDS:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                code = obj.get("code", "")
                if not is_main(code):
                    continue
                rows = obj.get("rows") or []
                n = len(rows)
                if n < 30:
                    continue
                for i in range(1, n - 6):
                    d = rows[i]
                    try:
                        o, h, l, c, pc = float(d[1]), float(d[2]), float(d[3]), float(d[4]), float(d[5])
                        o1, c1, pc1 = float(rows[i + 1][1]), float(rows[i + 1][4]), float(rows[i + 1][5])
                    except Exception:
                        continue
                    if pc <= 0 or c <= 0:
                        continue
                    chg = c / pc - 1
                    if chg < 0.098 or abs(c - h) > 1e-6:
                        continue
                    if o1 <= 0 or pc1 <= 0:
                        continue
                    gap = (o1 / pc1 - 1) * 100
                    intra = (c1 / o1 - 1) * 100
                    chg1 = (c1 / pc1 - 1) * 100
                    total += 1
                    for name, test in BUCKETS:
                        if test(gap):
                            b = agg[name]
                            b["n"] += 1
                            b["intra"].append(intra)
                            b["chg"].append(chg1)
                            b["up"] += 1 if chg1 > 0 else 0
                            b["premium"].append(gap)
                            if i + 3 < n:
                                b["f3"].append((float(rows[i + 3][4]) / c1 - 1) * 100)
                            if i + 5 < n:
                                b["f5"].append((float(rows[i + 5][4]) / c1 - 1) * 100)
                            break

    def mean(x):
        return sum(x) / len(x) if x else 0.0

    def med(x):
        if not x:
            return 0.0
        s = sorted(x)
        return s[len(s) // 2]

    print("主板涨停次日样本：%d" % total)
    print("%-9s %7s %8s %8s %8s %8s %8s %7s" % (
        "高开区间", "样本", "均高开", "开盘后", "开盘后胜率", "次日涨跌", "后3日均", "后5日均"))
    for name, _ in BUCKETS:
        b = agg[name]
        if not b["n"]:
            continue
        intra, chg = b["intra"], b["chg"]
        win = sum(1 for x in intra if x > 0) / len(intra) * 100
        print("%-9s %7d %+7.2f%% %+7.2f%% %7.1f%% %+7.2f%% %+7.2f%% %+7.2f%%" % (
            name, b["n"], mean(b["premium"]), mean(intra), win, mean(chg),
            mean(b["f3"]), mean(b["f5"])))
    # 全样本
    allintra = [x for b in agg.values() for x in b["intra"]]
    allchg = [x for b in agg.values() for x in b["chg"]]
    print("\n全样本：开盘后均值 %+.2f%%（中位 %+.2f%%，胜率 %.1f%%）｜次日涨跌均值 %+.2f%%（胜率 %.1f%%）"
          % (mean(allintra), med(allintra),
             100 * sum(1 for x in allintra if x > 0) / len(allintra),
             mean(allchg), 100 * sum(1 for x in allchg if x > 0) / len(allchg)))


if __name__ == "__main__":
    main()
