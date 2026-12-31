# -*- coding: utf-8 -*-
"""HMM 压力态概率图：十年全景 + 2026 局部"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hmm_state import build_daily, fit_hmm, _fb  # noqa: E402
import numpy as np  # noqa: E402

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "out")

for cand in (r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"):
    if os.path.exists(cand):
        font_manager.fontManager.addfont(cand)
        plt.rcParams["font.family"] = font_manager.FontProperties(fname=cand).get_name()
        break
plt.rcParams["axes.unicode_minus"] = False


def main():
    dates, arr = build_daily()
    lu, ld, med, upr, n = arr.T
    feats = np.column_stack([np.log1p(lu), np.log1p(ld), med, upr])
    cut = 2022
    idx_tr = np.array([i for i, d in enumerate(dates) if int(d[:4]) < cut])
    idx_te = np.array([i for i, d in enumerate(dates) if int(d[:4]) >= cut])
    mu0, sd0 = feats[idx_tr].mean(axis=0), feats[idx_tr].std(axis=0)
    z = (feats - mu0) / sd0
    best = None
    for seed in range(4):
        model, gamma = fit_hmm(z[idx_tr], K=2, seed=seed)
        if best is None or model["ll"] > best[0]["ll"]:
            best = (model, gamma)
    model, g_tr = best
    g_te, *_ = _fb(z[idx_te], model["pi"], model["A"], model["mu"], model["var"])
    raw = np.array([model["mu"][k] * sd0 + mu0 for k in range(2)])
    stress = int(np.argmax(raw[:, 1]))
    p = np.empty(len(dates))
    p[idx_tr] = g_tr[:, stress]
    p[idx_te] = g_te[:, stress]

    x = np.arange(len(dates))

    fig, axes = plt.subplots(3, 1, figsize=(14, 10), gridspec_kw={"height_ratios": [2.2, 1.6, 1.4]})

    ax = axes[0]
    ax.fill_between(x, 0, p, color="#2c3e50", alpha=0.30, label="P(压力态)")
    ax.set_ylim(0, 1)
    ax2 = ax.twinx()
    ax2.plot(x, ld, color="#16a085", lw=0.5, alpha=0.55, label="跌停家数")
    ax2.set_yscale("symlog", linthresh=10)
    ax.set_title("2015-2026：2 状态 HMM 压力态概率（阴影）与每日跌停家数（绿线，对数）")
    ax.set_ylabel("P(压力态)")
    ax2.set_ylabel("跌停家数")
    h1, l1 = ax.get_legend_handles_labels()
    h2, l2 = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1 + l2, loc="upper left", fontsize=9)
    ax.grid(alpha=0.25)

    i26 = [i for i, d in enumerate(dates) if d.startswith("2026")]
    ax = axes[1]
    ax.fill_between(i26, 0, p[i26], color="#2c3e50", alpha=0.30)
    ax.set_ylim(0, 1)
    ax2 = ax.twinx()
    ax2.plot(i26, ld[i26], color="#16a085", lw=0.8)
    ax.set_title("2026 年放大：P(压力态) 与跌停家数")
    ax.set_ylabel("P(压力态)")
    ax2.set_ylabel("跌停家数")
    ax.grid(alpha=0.25)

    ax = axes[2]
    tail = i26[-45:]
    ax.bar(tail, ld[tail], color="#16a085", label="跌停家数")
    ax2 = ax.twinx()
    ax2.plot(tail, p[tail], color="#c0392b", lw=2, marker="o", ms=3, label="P(压力态)")
    ax2.set_ylim(0, 1)
    ticks = tail[::5]
    ax.set_xticks(ticks)
    ax.set_xticklabels([dates[i][5:] for i in ticks], rotation=45, fontsize=8)
    ax.set_title("最近 45 个交易日：跌停家数 vs 压力态概率")
    ax.legend(loc="upper left", fontsize=9)
    ax2.legend(loc="upper right", fontsize=9)
    ax.grid(alpha=0.25)

    fig.tight_layout()
    path = os.path.join(OUT, "hmm_stress.png")
    fig.savefig(path, dpi=130)
    print("已存", path)

    # 打印最近 10 日
    print("\n最近 10 日：日期  跌停  中位%  P(压力)")
    for i in range(-10, 0):
        print("  %s  %4.0f  %+6.2f  %.2f" % (dates[i], ld[i], med[i], p[i]))


if __name__ == "__main__":
    main()
