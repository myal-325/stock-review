# -*- coding: utf-8 -*-
"""尾盘抢筹（日线代理）→ 次日走势概率
代理定义：收盘价=当日最高价（收在最高），且当日涨幅>=阈值，且成交额>=20日均额*倍数
"""
import json, glob, statistics as st, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def load():
    bars = {}
    for p in sorted(glob.glob("data/hist/shard_*.jsonl")):
        for line in open(p, encoding="utf-8"):
            try: d = json.loads(line)
            except Exception: continue
            code = d["code"]
            if "." not in code: code = code[:2] + "." + code[2:]
            if code.startswith("bj."): continue
            rows = []
            for r in d["rows"]:
                try:
                    rows.append((r[0], float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5]), float(r[6])))
                except Exception: continue
            if len(rows) > 60: bars[code] = rows
    return bars

def study(bars, min_ret, min_amt_ratio, tol=0.0005, min_price=2.0, horizon=3):
    ev = []   # (gap, r1, r1_high, r3)
    base_gap, base_r1 = [], []
    for code, rows in bars.items():
        rows.sort()
        amts = [r[6] for r in rows]; closes=[r[4] for r in rows]; pcs=[r[5] for r in rows]
        for i in range(25, len(rows)-horizon-1):
            d,o,h,l,c,pc,amt = rows[i]
            if pc <= 0 or c < min_price: continue
            # 排除除权/数据异常
            if abs(rows[i][5]/rows[i-1][4]-1) > 0.5: continue
            ret = c/pc - 1
            if abs(ret) > 0.25: continue
            ma20 = sum(amts[i-20:i])/20
            if ma20 <= 0: continue
            amt_ratio = amt/ma20
            up_shadow = (h-c)/pc
            # 基准：全样本次日的 cl→next open gap 与 cl→next close
            nxt = rows[i+1]
            if abs(nxt[5]/c - 1) < 0.001:
                base_gap.append(nxt[1]/c - 1); base_r1.append(nxt[4]/c - 1)
            if up_shadow <= tol and ret >= min_ret and amt_ratio >= min_amt_ratio:
                if abs(nxt[5]/c - 1) >= 0.001:  # 除权跳过
                    continue
                gap = nxt[1]/c - 1
                r1 = nxt[4]/c - 1
                r1_hi = nxt[2]/c - 1
                last = rows[i+horizon]
                r3 = last[4]/c - 1 if abs(last[5]/nxt[4]-1) < 0.001 else None
                ev.append((gap, r1, r1_hi, r3))
    def pct(xs, f):
        xs=[x for x in xs if x is not None]
        return f(xs) if xs else float('nan')
    n=len(ev)
    out = {
        "n": n,
        "gap_mean": pct([e[0] for e in ev], st.mean)*100,
        "gap_median": pct([e[0] for e in ev], st.median)*100,
        "p_gap_up": pct([e[0] for e in ev], lambda xs: sum(1 for x in xs if x>0)/len(xs)*100),
        "r1_mean": pct([e[1] for e in ev], st.mean)*100,
        "r1_median": pct([e[1] for e in ev], st.median)*100,
        "p_r1_up": pct([e[1] for e in ev], lambda xs: sum(1 for x in xs if x>0)/len(xs)*100),
        "r1_hi_mean": pct([e[2] for e in ev], st.mean)*100,
        "p_hi_gt2": pct([e[2] for e in ev], lambda xs: sum(1 for x in xs if x>=0.02)/len(xs)*100),
        "r3_mean": pct([e[3] for e in ev], st.mean)*100,
        "p_r3_up": pct([e[3] for e in ev], lambda xs: sum(1 for x in xs if x>0)/len(xs)*100),
        "base_gap": st.mean(base_gap)*100, "base_r1": st.mean(base_r1)*100,
        "base_p_r1_up": sum(1 for x in base_r1 if x>0)/len(base_r1)*100,
        "base_n": len(base_r1),
    }
    return out

if __name__ == "__main__":
    bars = load()
    print(f"stocks={len(bars)}")
    grids = [(0.03,1.2),(0.03,2.0),(0.05,1.5),(0.07,1.5),(0.095,1.0)]
    for mr, ar in grids:
        o = study(bars, mr, ar)
        print(f"\n== 涨幅>={mr*100:.1f}% & 收在最高 & 额>=20日均额*{ar}  n={o['n']}")
        print(f"  次日跳空: 均{o['gap_mean']:+.2f}% 中位{o['gap_median']:+.2f}% 高开概率{o['p_gap_up']:.0f}%")
        print(f"  次日收盘: 均{o['r1_mean']:+.2f}% 中位{o['r1_median']:+.2f}% 收涨概率{o['p_r1_up']:.0f}%  盘中最高均{o['r1_hi_mean']:+.2f}% (≥+2%概率{o['p_hi_gt2']:.0f}%)")
        print(f"  3日后:   均{o['r3_mean']:+.2f}% 上涨概率{o['p_r3_up']:.0f}%")
        print(f"  基准(全样本 n={o['base_n']}): 次日跳空{o['base_gap']:+.2f}% 次日收盘{o['base_r1']:+.2f}% 收涨概率{o['base_p_r1_up']:.0f}%")
