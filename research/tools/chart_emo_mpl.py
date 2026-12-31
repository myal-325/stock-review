# -*- coding: utf-8 -*-
"""情绪读数图（matplotlib 版）—— 上面板：涨停/跌停柱 + L1 线；下面板：护盘裂口。

数据口径同 tools/chart_emo.py：
  涨停/跌停 = 收盘价等于交易所涨停/跌停价
  L1        = 引擎情绪分 0~10
  个股中位  = 全部 A 股当日涨跌幅中位数
  护盘裂口  = 沪深300 涨跌% − 个股中位（pp）
"""
import json
import statistics
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import gridspec

HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "out"
SNAP = HERE / "data" / "snap"

plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Arial"]
plt.rcParams["axes.unicode_minus"] = False

RED, GREEN, GOLD = "#d94b3d", "#2e9e5b", "#c9a227"


def load_days(n=8):
    # 优先用 daily.py 落盘的裂口历史（它的沪深300 涨跌口径与卡片一致）
    hist = {}
    gh = OUT / "gap_hist.json"
    if gh.exists():
        try:
            hist = json.load(open(gh, encoding="utf-8"))
        except Exception:
            hist = {}
    idx = {}
    ih = HERE / "data" / "index_hs300.json"
    if ih.exists():
        try:
            idx = json.load(open(ih, encoding="utf-8"))
        except Exception:
            idx = {}
    idates = sorted(idx)
    rows = []
    for f in sorted(OUT.glob("state_2026-*.json")):
        try:
            d = json.load(open(f, encoding="utf-8"))
        except Exception:
            continue
        snap = d.get("snapshot") or {}
        date = d.get("date") or f.stem.split("_")[-1]
        med = None
        sp = SNAP / f"{date}.json"
        if sp.exists():
            try:
                s = json.load(open(sp, encoding="utf-8"))
                ch = [v.get("chg_pct") for v in (s.get("rows") or {}).values()
                      if isinstance(v.get("chg_pct"), (int, float))]
                if ch:
                    med = statistics.median(ch)
            except Exception:
                pass
        hs = d.get("index_ret")
        hs_pct = None if hs is None else hs * 100
        if hs_pct is None and date in idx:
            j = idates.index(date)
            if j > 0:
                prev = idx[idates[j - 1]]
                hs_pct = (idx[date] / prev - 1) * 100 if prev else None
        rows.append(dict(
            date=date,
            lu=snap.get("limit_up_count") or 0,
            ld=snap.get("limit_down_count") or 0,
            l1=snap.get("l1"),
            med=med,
            hs=hs_pct,
            gap=(hist.get(date) if date in hist else
                 (None if (hs_pct is None or med is None) else hs_pct - med)),
        ))
    return rows[-n:]


def main():
    rows = load_days()
    if not rows:
        print("[chart] 没有 state_2026-*.json")
        return 1
    x = list(range(len(rows)))
    labels = [f"{r['date'][5:]}\n{'—' if r['med'] is None else f'{r['med']:+.1f}%'}" for r in rows]
    lu = [r["lu"] for r in rows]
    ld = [r["ld"] for r in rows]
    l1 = [r["l1"] if r["l1"] is not None else float("nan") for r in rows]
    gaps = [r["gap"] for r in rows]

    fig = plt.figure(figsize=(13.6, 7.8), dpi=100)
    gs = gridspec.GridSpec(2, 1, height_ratios=[4.4, 1.15], hspace=0.12)
    ax = fig.add_subplot(gs[0])
    ax2 = ax.twinx()
    axg = fig.add_subplot(gs[1])

    w = 0.34
    b1 = ax.bar([i - w / 2 - 0.02 for i in x], lu, width=w, color=RED, label="封板涨停", zorder=3)
    b2 = ax.bar([i + w / 2 + 0.02 for i in x], ld, width=w, color=GREEN, label="跌停", zorder=3)
    ax.bar_label(b1, fontsize=10, color=RED, padding=2)
    ax.bar_label(b2, fontsize=10, color=GREEN, padding=2)

    ax2.plot(x, l1, marker="o", ms=6, lw=2.2, color=GOLD, label="L1 情绪分", zorder=5)
    ax2.set_ylim(0, 11.5)
    ax2.set_yticks([0, 2, 4, 6, 8, 10])
    ax2.set_ylabel("L1 情绪分（右轴）", color=GOLD, fontsize=11)
    ax2.tick_params(axis="y", colors=GOLD, labelsize=10)

    top = max(max(lu), max(ld), 1)
    ax.set_ylim(0, top * 1.22)
    ax.set_ylabel("家数", fontsize=11)
    ax.set_title("A股情绪读数 · 封板涨停 vs 跌停，L1 分值", fontsize=17, pad=30, loc="left", color="#1b1f27")
    last = rows[-1]
    verdict = "杀跌档" if last["ld"] >= 40 or last["lu"] <= 20 else ("修复档" if last["lu"] >= 60 and last["ld"] <= 15 else "退潮/收缩")
    ax.text(0, 1.055,
            f"{rows[0]['date']} ~ {last['date']}　{last['date']} 判定：{verdict}　"
            f"涨停 {last['lu']}｜跌停 {last['ld']}｜L1 {last['l1']}｜个股中位 "
            f"{'—' if last['med'] is None else f'{last['med']:+.2f}%'}",
            transform=ax.transAxes, fontsize=11.5, color="#5b6472")

    ax.grid(axis="y", color="#e6e9ef", lw=1, zorder=0)
    ax.set_axisbelow(True)
    ax.set_xticks(x)
    ax.set_xticklabels([])
    ax.set_xlim(-0.6, len(rows) - 0.4)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax2.spines["top"].set_visible(False)

    h1, l1_ = ax.get_legend_handles_labels()
    h2, l2_ = ax2.get_legend_handles_labels()
    ax.legend(h1 + h2, l1_ + l2_, loc="upper left", ncol=3, frameon=False, fontsize=11)

    # 下面板：护盘裂口
    gc = [RED if (g or 0) >= 0 else GREEN for g in gaps]
    axg.bar(x, [g or 0 for g in gaps], width=0.5, color=gc, zorder=3)
    axg.axhline(0, color="#9aa3b2", lw=1)
    for i, g in enumerate(gaps):
        if g is None:
            continue
        axg.text(i, g + (0.18 if g >= 0 else -0.34), f"{g:+.1f}", ha="center", fontsize=10,
                 color="#3b4350")
    axg.set_ylim(-1.2, max([g or 0 for g in gaps] + [1]) * 1.55)
    axg.set_ylabel("裂口 pp", fontsize=10)
    axg.set_xlim(-0.6, len(rows) - 0.4)
    axg.set_xticks(x)
    axg.set_xticklabels(labels, fontsize=10.5)
    axg.grid(axis="y", color="#eef1f5", lw=1, zorder=0)
    axg.set_axisbelow(True)
    for s in ("top", "right", "left"):
        axg.spines[s].set_visible(False)
    axg.tick_params(axis="y", length=0, labelsize=9)
    axg.text(0, 1.12, "护盘裂口 = 沪深300 涨跌% − 个股中位%（正数＝指数被权重托住，个股体感更差）",
             transform=axg.transAxes, fontsize=10, color="#7a828f")

    fig.text(0.06, 0.012,
             "柱子下第二行是全市场涨跌幅中位数。数据：data/snap + out/state_*.json；口径：封板=收盘价等于交易所涨跌停价。",
             fontsize=9, color="#8a93a1")
    fig.subplots_adjust(left=0.06, right=0.935, top=0.855, bottom=0.10)
    out = OUT / "情绪读数_mpl.png"
    fig.savefig(out)
    plt.close(fig)
    print(f"[chart] {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
