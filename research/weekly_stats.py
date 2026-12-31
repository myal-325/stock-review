"""周度统计：从 _data/shard_*.jsonl 汇总本周（起止日期可配）的个股/板块表现。

输出：out/weekly_stats.json
- weekly: 起止收盘、涨跌幅分布、涨跌家数、中位数、均值
- sectors: 板块周涨跌幅（成员等权均值）+ 成员数 + 本周涨停次数合计
- top/bottom: 周涨幅榜/跌幅榜
- ladder: 末日连板梯队（1/2/3/4+ 板名单）
"""
import json, glob, os, statistics, sys, collections

PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)

START_CLOSE = "2026-11-06"   # 本周开始前最后一个交易日
END_CLOSE = "2026-11-13"     # 本周最后一个交易日
WEEK_DAYS = ["2026-11-09", "2026-11-10", "2026-11-11", "2026-11-12", "2026-11-13"]

LU_MIN = 0.095


def board_limit(code, name):
    """有效涨跌停阈值，与项目 _breadth.py 的 limit_pct() 完全一致：
    ST 4.5%，创业板/科创板 19.5%，北交所 29.5%，主板 9.5%（再各减 0.2% 容差）。"""
    if "ST" in (name or ""):
        return 0.045
    if code[:5] in ("sz.30", "sh.68"):
        return 0.195
    if code[:3] == "bj.":
        return 0.295
    return 0.095


def is_limit_up(preclose, close, name, code, tol=0.002):
    if preclose <= 0:
        return False
    lim = board_limit(code, name)
    return (close / preclose - 1.0) >= lim - tol


pool = {p["code"]: p for p in json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))}

ret = {}          # code -> weekly return
first_close = {}
last_close = {}
lu_days = collections.Counter()   # code -> 本周涨停次数
ladder_last = collections.defaultdict(list)   # date->... 只留末日
last_bars = {}
daily = {d: dict(lu=0, ld=0, max_board=0, up=0, down=0, flat=0, chg=[]) for d in WEEK_DAYS}

for path in sorted(glob.glob(os.path.join(PROJ, "_data", "shard_*.jsonl"))):
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            code = obj["code"]
            rows = obj["rows"]
            start_px = end_px = None
            streak = 0
            last_streak = 0
            for r in rows:
                try:
                    date = r[0]
                    o, h, l, c, pc = (float(r[2]), float(r[3]), float(r[4]),
                                      float(r[5]), float(r[6]))
                    to = float(r[9]) if r[9] else 0.0
                except (ValueError, IndexError):
                    continue      # 停牌/缺字段的行直接跳过
                if date == START_CLOSE:
                    start_px = c
                if date == END_CLOSE:
                    end_px = c
                    last_bars[code] = dict(open=o, high=h, low=l, close=c, preclose=pc, turnover=to)
                if date in WEEK_DAYS:
                    _p = pool.get(code, {})
                    d_ = daily[date]
                    lim = board_limit(code, _p.get("name", ""))
                    if pc > 0:
                        chg_ = c / pc - 1.0
                        d_["chg"].append(chg_)
                        if chg_ > 0.0001:
                            d_["up"] += 1
                        elif chg_ < -0.0001:
                            d_["down"] += 1
                        else:
                            d_["flat"] += 1
                        if is_limit_up(pc, c, _p.get("name", ""), code):
                            d_["lu"] += 1
                            lu_days[code] += 1
                        if chg_ <= -lim + 0.002:
                            d_["ld"] += 1
                # 连板梯队的末日状态：连续涨停（严格口径）
                if c > 0 and pc > 0:
                    _p = pool.get(code, {})
                    if is_limit_up(pc, c, _p.get("name", ""), code):
                        streak += 1
                    else:
                        streak = 0
                    if date in WEEK_DAYS and streak > daily[date]["max_board"]:
                        daily[date]["max_board"] = streak
                if date == END_CLOSE:
                    last_streak = streak
            if start_px and end_px and start_px > 0:
                ret[code] = end_px / start_px - 1.0
            if last_streak >= 2 and last_bars.get(code, {}).get("close"):
                # 末日是否封在板上
                b = last_bars[code]
                _p = pool.get(code, {})
                if is_limit_up(b["preclose"], b["close"], _p.get("name", ""), code):
                    ladder_last[last_streak].append(code)

vals = sorted(ret.items(), key=lambda kv: kv[1], reverse=True)
chg = list(ret.values())
up = sum(1 for v in chg if v > 0.0001)
down = sum(1 for v in chg if v < -0.0001)

# 板块周表现
sec = collections.defaultdict(list)
for code, v in ret.items():
    p = pool.get(code)
    if p:
        sec[p["industry"]].append(v)
sector_rows = []
for name, vs in sec.items():
    if len(vs) >= 8:
        sector_rows.append(dict(industry=name, n=len(vs), ret=statistics.mean(vs),
                                median=statistics.median(vs)))
sector_rows.sort(key=lambda x: x["ret"], reverse=True)

def pack(code):
    p = pool.get(code, {})
    return dict(code=code, name=p.get("name", ""), industry=p.get("industry", ""),
                ret=round(ret[code] * 100, 2))

out = dict(
    start=START_CLOSE, end=END_CLOSE, stocks=len(chg),
    up=up, down=down, flat=len(chg) - up - down,
    median=round(statistics.median(chg) * 100, 2),
    mean=round(statistics.mean(chg) * 100, 2),
    up_5pct=sum(1 for v in chg if v >= 0.05), down_5pct=sum(1 for v in chg if v <= -0.05),
    up_10pct=sum(1 for v in chg if v >= 0.10), down_10pct=sum(1 for v in chg if v <= -0.10),
    top=[pack(c) for c, _ in vals[:15]],
    bottom=[pack(c) for c, _ in vals[-15:]][::-1],
    sectors_top=[dict(industry=s["industry"], n=s["n"], ret=round(s["ret"] * 100, 2),
                      median=round(s["median"] * 100, 2)) for s in sector_rows[:12]],
    sectors_bottom=[dict(industry=s["industry"], n=s["n"], ret=round(s["ret"] * 100, 2))
                    for s in sector_rows[-8:]][::-1],
    lu_counter=[[dict(code=c, name=pool.get(c, {}).get("name", ""), days=n)
                 for c, n in lu_days.most_common(15)]],
    ladder={str(k): [dict(code=c, name=pool.get(c, {}).get("name", ""),
                          industry=pool.get(c, {}).get("industry", ""))
                     for c in v] for k, v in sorted(ladder_last.items(), reverse=True)},
)
json.dump(out, open(os.path.join(OUT, "weekly_stats.json"), "w", encoding="utf-8"),
          ensure_ascii=False, indent=2)

print("\n每日严格口径:")
for d in WEEK_DAYS:
    x = daily[d]
    med = statistics.median(x["chg"]) * 100 if x["chg"] else 0
    print(f'  {d} 涨停{x["lu"]:3d} 跌停{x["ld"]:3d} 最高{x["max_board"]}板 '
          f'涨{x["up"]:4d} 跌{x["down"]:4d} 中位{med:+.2f}%')

print("stocks", out["stocks"], "up", out["up"], "down", out["down"], "median", out["median"], "mean", out["mean"])
print("±5%:", out["up_5pct"], "/", out["down_5pct"], " ±10%:", out["up_10pct"], "/", out["down_10pct"])
print("\n板块前8:")
for s in out["sectors_top"][:8]:
    print(f'  {s["ret"]:+6.2f}%  n={s["n"]:4d}  {s["industry"]}')
print("板块后5:")
for s in out["sectors_bottom"][-5:]:
    print(f'  {s["ret"]:+6.2f}%  n={s["n"]:4d}  {s["industry"]}')
print("\n涨幅榜:")
for s in out["top"][:10]:
    print(f'  {s["ret"]:+7.2f}%  {s["name"]}({s["code"]}) [{s["industry"][:14]}]')
print("跌幅榜:")
for s in out["bottom"][:8]:
    print(f'  {s["ret"]:+7.2f}%  {s["name"]}({s["code"]}) [{s["industry"][:14]}]')
print("\n末日连板梯队:")
for k, v in out["ladder"].items():
    print(f'  {k}板({len(v)}): ' + "、".join(x["name"] for x in v[:12]))
print("\n本周涨停次数榜:")
print("  " + "、".join(f'{x["name"]}{x["days"]}板' for x in out["lu_counter"][0][:12]))
