# -*- coding: utf-8 -*-
"""HMM 稳健性扫描：状态数 × 特征平滑

结论用：不同设定下压力态的「当天命中 / 误报 / 提前量」是否稳定
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hmm_state import build_daily, fit_hmm, _fb  # noqa: E402

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "out")


def smooth_feats(x, w):
    if w <= 1:
        return x
    T, D = x.shape
    out = np.empty_like(x)
    csum = np.cumsum(np.vstack([np.zeros((1, D)), x]), axis=0)
    for t in range(T):
        lo = max(0, t - w + 1)
        out[t] = (csum[t + 1] - csum[lo]) / (t + 1 - lo)
    return out


def run(dates, arr, K, smooth):
    lu, ld, med, upr, n = arr.T
    feats = np.column_stack([np.log1p(lu), np.log1p(ld), med, upr])
    feats = smooth_feats(feats, smooth)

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
    model, gamma_tr = best
    gamma_te, *_ = _fb(z[idx_te], model["pi"], model["A"], model["mu"], model["var"])

    raw = np.array([model["mu"][k] * sd0 + mu0 for k in range(K)])
    stress = int(np.argmax(raw[:, 1]))
    p_te = gamma_te[:, stress]

    kill = (ld >= 30)[idx_te]
    res = dict(K=K, smooth=smooth, dwell=1.0 / (1 - model["A"][stress, stress]),
               p_kill=p_te[kill].mean(), p_norm=p_te[~kill].mean())
    for thr in (0.5, 0.7):
        alarm = p_te >= thr
        res["hit50" if thr == 0.5 else "hit70"] = alarm[kill].mean()
        res["far50" if thr == 0.5 else "far70"] = alarm[~kill].mean()

    alarm = p_te >= 0.5
    kull = kill
    starts = [i for i in range(1, len(kull)) if kull[i] and not kull[i - 1]]
    for lead in (1, 2, 3):
        hit = sum(1 for s in starts if alarm[max(0, s - lead):s + 1].any())
        res["lead%d" % lead] = hit / max(1, len(starts))
    res["n_kill"] = int(kill.sum())
    res["n_start"] = len(starts)
    return res


def main():
    dates, arr = build_daily()
    rows = []
    for K in (2, 3, 4):
        for smooth in (1, 5):
            r = run(dates, arr, K, smooth)
            rows.append(r)
            print("K=%d 平滑=%d 日  压力态停留 %.1f 日 | 杀跌日 P=%.2f vs 平日 %.2f | 命中 %.0f%% | 误报 %.1f%% | 提前1/2/3日 %0.f%%/%0.f%%/%0.f%%"
                  % (K, smooth, r["dwell"], r["p_kill"], r["p_norm"], r["hit50"] * 100,
                     r["far50"] * 100, r["lead1"] * 100, r["lead2"] * 100, r["lead3"] * 100))
    with open(os.path.join(OUT, "hmm_sweep.json"), "w", encoding="utf-8") as f:
        json.dump(rows, f, ensure_ascii=False, indent=1)
    print("\n已存 out/hmm_sweep.json（杀跌日 %d 天、起始 %d 次）" % (rows[0]["n_kill"], rows[0]["n_start"]))


if __name__ == "__main__":
    main()
