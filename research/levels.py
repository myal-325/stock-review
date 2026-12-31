"""给定股票名字，算出下一交易日的可执行价位。

价位全部来自 11-13 收盘的前复权序列（前复权序列的最后一根就是真实价，
所以 close(11-13) 就是周一开盘前的"昨收"，涨停价 = round(close*1.1, 2)）。

输出 out/levels.json + 控制台表格：
  昨收 / 涨停价 / 跌停价 / MA5 / MA10 / MA20 / 20日高 / 20日低 / 本周涨幅 / 换手 / 成交额
"""
import json, glob, os, math, statistics

PROJ = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out")
os.makedirs(OUT, exist_ok=True)

NAMES = ["天普股份", "金辰股份", "北纬科技", "好当家", "兴欣新材", "广百股份", "国统股份",
         "文投控股", "东方环宇", "菲沃泰", "燧原科技", "辰奕智能", "日出东方", "大东方",
         "大丰实业", "好想你"]

pool = json.load(open(os.path.join(PROJ, "_pool.json"), encoding="utf-8"))
by_name = {}
for p in pool:
    by_name.setdefault(p["name"], []).append(p)
want = {n: by_name.get(n, []) for n in NAMES}
codes = {c["code"]: c for lst in want.values() for c in lst}

def r2(x):
    return math.floor(x * 100 + 0.5) / 100.0

def limit_pct(code, name):
    if "ST" in (name or ""):
        return 0.05
    if code[:5] in ("sz.30", "sh.68"):
        return 0.20
    if code[:3] == "bj.":
        return 0.30
    return 0.10

series = {}
for path in sorted(glob.glob(os.path.join(PROJ, "_data", "shard_*.jsonl"))):
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        o = json.loads(line)
        if o["code"] in codes:
            series[o["code"]] = o["rows"]

rows = []
for name, lst in want.items():
    for meta in lst:
        code = meta["code"]
        rs = series.get(code) or []
        bars = []
        for r in rs:
            try:
                bars.append((r[0], float(r[2]), float(r[3]), float(r[4]), float(r[5]),
                             float(r[6]), float(r[7] or 0), float(r[8] or 0), float(r[9] or 0)))
            except (ValueError, IndexError):
                continue
        if not bars:
            rows.append(dict(name=name, code=code, note="无数据"))
            continue
        # 去掉最后几根空行
        closes = [b[4] for b in bars if b[4] > 0]
        if not closes:
            rows.append(dict(name=name, code=code, note="无收盘"))
            continue
        last = bars[-1]
        date, o_, h_, l_, c_, pc_, vol, amt, to = last
        L = limit_pct(code, name)
        ma = lambda n: round(sum(closes[-n:]) / min(n, len(closes)), 2)
        rows.append(dict(
            name=name, code=code, date=date, close=round(c_, 2), preclose=round(pc_, 2),
            chg=round((c_ / pc_ - 1) * 100, 2) if pc_ else None,
            up_limit=round(r2(c_ * (1 + L)), 2), down_limit=round(r2(c_ * (1 - L)), 2),
            limit_pct=int(L * 100),
            ma5=ma(5), ma10=ma(10), ma20=ma(20),
            hi20=round(max(closes[-20:]), 2), lo20=round(min(closes[-20:]), 2),
            amount_yi=round(amt / 1e8, 2), turnover=round(to, 2),
            n_bars=len(bars), industry=meta.get("industry", ""),
        ))

json.dump(rows, open(os.path.join(OUT, "levels.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)

hdr = f'{"名称":<8}{"代码":<10}{"昨收":>7}{"涨停":>7}{"跌停":>7}{"MA5":>7}{"MA10":>7}{"MA20":>7}{"20H":>7}{"20L":>7}{"成交亿":>7}{"换手":>6}'
print(hdr)
for r in rows:
    if r.get("note"):
        print(f'{r["name"]:<8}{r["code"]:<10}  {r["note"]}')
        continue
    print(f'{r["name"]:<8}{r["code"]:<10}{r["close"]:>7.2f}{r["up_limit"]:>7.2f}{r["down_limit"]:>7.2f}'
          f'{r["ma5"]:>7.2f}{r["ma10"]:>7.2f}{r["ma20"]:>7.2f}{r["hi20"]:>7.2f}{r["lo20"]:>7.2f}'
          f'{r["amount_yi"]:>7.2f}{r["turnover"]:>6.1f}')
