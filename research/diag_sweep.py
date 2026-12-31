# -*- coding: utf-8 -*-
"""诊断：为什么本卡口径跑不出报告里的 +23.1%/+40.1%？
只换三样：成交额门槛、每日取几只、股票池是否剔 ST/低价。"""
import os, sys, json
from collections import defaultdict

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sweep as S   # noqa: E402
from oos import load, build, board_pct   # noqa: E402


def build_pool(pool, min_amt, min_px, drop_st):
    out = {}
    for c, p in pool.items():
        if not (c.startswith("sh.60") or c.startswith("sz.00")):
            continue
        nm = (p.get("name") or "").upper()
        if drop_st and ("ST" in nm or "退" in nm):
            continue
        out[c] = p
    return out


def main():
    pool, bars = load()
    limit, lu, ld = build(pool, bars)
    dates = sorted({d for c in bars for d in [r[0] for r in bars[c]]})
    cap = {dates[i]: dates[i + 1] for i in range(len(dates) - 1)}
    idx = S.arrs(bars)

    for min_amt, min_px, drop_st, topk in [
        (2e8, 2.0, True, 3),      # 本卡现行
        (2e8, 2.0, True, 8),      # 只改每日只数
        (0.8e8, 1.0, False, 8),   # 贴近报告口径
        (0.8e8, 1.0, False, 3),
        (0.8e8, 2.0, True, 8),
    ]:
        S.MIN_AMT, S.MIN_PX = min_amt, min_px
        P = build_pool(pool, min_amt, min_px, drop_st)
        line = []
        for kind in ("ice", "pullback5"):
            sig = S.signals(kind, P, bars, idx, limit, lu, ld)
            for hold, stop in ((5, 0.04), (3, 0.0), (5, 0.0)):
                tr = S.run(sig, idx, limit, dates, hold, stop, None, lu, ld, topk=topk, cap=cap)
                r = S.rep(tr)
                line.append(f"{kind[:4]}/h{hold}/s{int(stop*100)}%: n={r.get('n',0)} "
                            f"均={r.get('avg',0)*100:+.2f}% t={r.get('t',0):+.2f}")
        print(f"[amt>={min_amt/1e8:.1f}亿 px>={min_px} 剔ST={drop_st} top{topk}] 股票 {len(P)}")
        for x in line:
            print("   ", x, flush=True)


if __name__ == "__main__":
    main()
