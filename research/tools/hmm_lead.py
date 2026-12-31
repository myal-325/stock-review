# -*- coding: utf-8 -*-
"""HMM 到底有没有「提前量」：用次日杀跌概率与次日收益检验"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hmm_state import build_daily, fit_hmm, _fb  # noqa: E402

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "out")


def series(dates, arr, K):
    lu, ld, med, upr, n = arr.T
    feats = np.column_stack([np.log1p(lu), np.log1p(ld), med, upr])
    cut = 2022
    idx_tr = np.array([i for i, d in enumerate(dates) if int(d[:4]) < cut])
    idx_te = np.array([i for i, d in enumerate(dates) if int(d[:4]) >= cut])
    mu0, sd0 = feats[idx_tr].mean(axis=0), feats[idx_tr].std(axis=0)
    z = (feats - mu0) / sd0
    best = None
    for seed in range(4):
        model, gamma = fit_hmm(z[idx_tr], K=K, seed=seed)
        if best is None or model["ll"] > best[0]["ll"]:
            best = (model, gamma)
    model, _ = best
    gamma_te, *_ = _fb(z[idx_te], model["pi"], model["A"], model["mu"], model["var"])
    raw = np.array([model["mu"][k] * sd0 + mu0 for k in range(K)])
    stress = int(np.argmax(raw[:, 1]))
    return gamma_te[:, stress], idx_te, ld, med


def main():
    dates, arr = build_daily()
    for K in (2, 3):
        p, idx, ld, med = series(dates, arr, K)
        kill = (ld >= 30)
        kill_te = kill[idx]
        med_te = med[idx]
        base = kill_te.mean()
        print("\n=== K=%d（样本外 %d 日，杀跌日 %.1f%%）===" % (K, len(idx), base * 100))

        for thr in (0.5, 0.7):
            alarm = p >= thr
            # 次日杀跌：alarm_t -> kill_{t+1}
            a = alarm[:-1]
            nxt = kill_te[1:]
            p_next_alarm = nxt[a].mean() if a.sum() else float("nan")
            p_next_quiet = nxt[~a].mean() if (~a).sum() else float("nan")
            # 次日中位涨幅
            r_next = med_te[1:]
            lift = p_next_alarm / base if base else float("nan")
            print("  阈值 %.1f：亮灯 %.1f%% 的日子 | 次日杀跌率 %.1f%%（无灯 %.1f%%，基准 %.1f%%，倍数 %.2fx）| 次日中位 %+.2f%%（无灯 %+.2f%%）"
                  % (thr, alarm.mean() * 100, p_next_alarm * 100, p_next_quiet * 100,
                     base * 100, lift, r_next[a].mean(), r_next[~a].mean()))

        # 杀跌起始日的当天亮灯率 vs 窗口
        alarm = p >= 0.5
        starts = [i for i in range(1, len(kill_te)) if kill_te[i] and not kill_te[i - 1]]
        same = np.mean([alarm[s] for s in starts])
        for lead in (1, 2, 3, 5):
            w = np.mean([alarm[max(0, s - lead):s].any() for s in starts])
            print("    起始日当天亮灯 %.0f%%；前 %d 日内曾亮灯 %.0f%%（增量 %+.0fpp）"
                  % (same * 100, lead, w * 100, (w - same) * 100))

        # 亮灯日之后 3 日的路径
        fwd = np.array([med_te[i:i + 3].cumsum()[-1] if i + 3 <= len(med_te) else np.nan
                        for i in range(len(med_te))])
        ok = ~np.isnan(fwd)
        print("    亮灯后 3 日中位累计 %+.2f%%（无灯 %+.2f%%）"
              % (fwd[ok & alarm].mean(), fwd[ok & ~alarm].mean()))


if __name__ == "__main__":
    main()
