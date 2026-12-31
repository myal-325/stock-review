# -*- coding: utf-8 -*-
"""从 data/hist10 建日频市场面板：涨停/跌停家数、成交额、等权收益、中位涨幅。
输出 data/panel10.json  {date: {n,lu,ld,amt,ew,med,up}}  amt 单位亿元
"""
import json, os, glob, statistics, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(HERE, "data", "hist10")
OUT = os.path.join(HERE, "data", "panel10.json")

def limit_pct(code, name=""):
    n = name.upper()
    if "ST" in n: return 0.05
    if code[:5] in ("sz.30", "sh.68"): return 0.20
    if code.startswith("bj."): return 0.30
    return 0.10

def main():
    day = {}
    files = sorted(glob.glob(os.path.join(SRC, "shard_*.jsonl")))
    for fp in files:
        with open(fp, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line: continue
                try: o = json.loads(line)
                except Exception: continue
                code = o.get("code") or ""
                if not code: continue
                if "." not in code: code = code[:2] + "." + code[2:]
                name = o.get("name") or ""
                pct = limit_pct(code, name)
                for r in o.get("rows") or []:
                    if len(r) < 7: continue
                    d, o_, h, l, c, pc, amt = r[0], r[1], r[2], r[3], r[4], r[5], r[6]
                    if not c or not pc: continue
                    chg = c / pc - 1
                    if abs(chg) > 0.45: continue      # 除权/异常
                    x = day.setdefault(d, {"rets": [], "amt": 0.0, "lu": 0, "ld": 0})
                    x["rets"].append(chg)
                    x["amt"] += (amt or 0.0)
                    lim = round(pc * (1 + pct), 2)
                    dlim = round(pc * (1 - pct), 2)
                    if c >= lim - 0.001: x["lu"] += 1
                    if c <= dlim + 0.001: x["ld"] += 1
    out = {}
    for d, x in day.items():
        rs = x["rets"]
        if len(rs) < 500: continue
        out[d] = {"n": len(rs), "lu": x["lu"], "ld": x["ld"],
                  "amt": round(x["amt"] / 1e8, 1),
                  "ew": sum(rs) / len(rs), "med": statistics.median(rs)}
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False)
    ks = sorted(out)
    print(f"[panel] {len(out)} 天  {ks[0]} ~ {ks[-1]}  -> {OUT}")

if __name__ == "__main__":
    main()
