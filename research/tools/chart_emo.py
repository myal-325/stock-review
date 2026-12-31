# -*- coding: utf-8 -*-
"""把最近几个交易日的情绪读数画成一张 PNG（Pillow 手绘，不依赖 matplotlib）。

口径：
  涨停/跌停 = 收盘价等于交易所涨停/跌停价（metrics + state.json 的 snapshot）
  L1        = 引擎情绪分（snapshot.l1，0~10）
  个股中位  = 当日全市场涨跌幅中位数（data/snap/<date>.json）
  护盘裂口  = 沪深300 涨跌% − 个股中位%（正数=指数被权重托住）
"""
import json
import os
import statistics
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent.parent
OUT = HERE / "out"
SNAP = HERE / "data" / "snap"

FONT = "C:/Windows/Fonts/msyh.ttc"
FONT_B = "C:/Windows/Fonts/msyhbd.ttc"


def font(size, bold=False):
    p = FONT_B if bold else FONT
    try:
        return ImageFont.truetype(p, size)
    except Exception:
        return ImageFont.load_default()


def load_days():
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
        gap = None if (hs_pct is None or med is None) else hs_pct - med
        rows.append(dict(
            date=date,
            lu=snap.get("limit_up_count"),
            ld=snap.get("limit_down_count"),
            l1=snap.get("l1"),
            med=med,
            hs=hs_pct,
            gap=gap,
            sector=snap.get("main_sector"),
        ))
    return rows[-8:]


W, H = 1360, 760
PAD_L, PAD_R, PAD_T, PAD_B = 90, 60, 120, 130


def main():
    rows = load_days()
    if not rows:
        print("[chart] 没有 state_2026-*.json")
        return 1
    img = Image.new("RGB", (W, H), "#12151c")
    d = ImageDraw.Draw(img)
    f_title, f_sub, f_lab, f_num, f_small = font(34, True), font(19), font(16), font(15), font(14)

    last = rows[-1]
    d.text((PAD_L, 34), "A股情绪读数", font=f_title, fill="#e8ecf4")
    verdict = "杀跌" if (last["ld"] or 0) >= 40 else "退潮"
    d.text((PAD_L, 82), f"{rows[0]['date']} ~ {last['date']}　判定：{verdict}　"
                       f"涨停 {last['lu']}　跌停 {last['ld']}　L1 {last['l1']}　"
                       f"个股中位 {last['med']:+.2f}%" if last["med"] is not None else
                        f"{rows[0]['date']} ~ {last['date']}", font=f_sub, fill="#93a0b5")

    plot_w = W - PAD_L - PAD_R
    plot_h = H - PAD_T - PAD_B
    base_y = PAD_T + plot_h
    max_v = max([r["lu"] or 0 for r in rows] + [r["ld"] or 0 for r in rows] + [1])
    max_v = ((max_v // 20) + 1) * 20

    # 网格 + 左轴刻度（家数）
    for i in range(5):
        v = max_v * i / 4
        y = base_y - plot_h * i / 4
        d.line([(PAD_L, y), (W - PAD_R, y)], fill="#232a38", width=1)
        d.text((PAD_L - 54, y - 9), f"{int(v)}", font=f_small, fill="#6f7c92")

    n = len(rows)
    slot = plot_w / n
    bw = slot * 0.26
    for i, r in enumerate(rows):
        cx = PAD_L + slot * (i + 0.5)
        # 涨停（绿）在左，跌停（红）在右
        for val, color, dx in ((r["lu"], "#e74c3c", -bw * 0.55), (r["ld"], "#2ecc71", bw * 0.55)):
            if val is None:
                continue
            h = plot_h * val / max_v
            x0 = cx + dx - bw / 2
            d.rectangle([x0, base_y - h, x0 + bw, base_y], fill=color)
            d.text((x0 + bw / 2 - 7, base_y - h - 18), str(val), font=f_num, fill="#c8d2e2")
        d.text((cx - 30, base_y + 14), r["date"][5:], font=f_lab, fill="#9aa8bf")
        if r["med"] is not None:
            d.text((cx - 26, base_y + 38), f"{r['med']:+.1f}%", font=f_small,
                   fill="#ff6b5b" if r["med"] >= 0 else "#4cd97b")

    # L1 折线（放右侧独立刻度，0~10）
    l1x, l1y = [], []
    for i, r in enumerate(rows):
        if r["l1"] is None:
            continue
        cx = PAD_L + slot * (i + 0.5)
        l1x.append(cx)
        l1y.append(PAD_T + plot_h * (1 - min(r["l1"], 10) / 10))
    if len(l1x) > 1:
        d.line(list(zip(l1x, l1y)), fill="#f4d03f", width=3, joint="curve")
    for x, y in zip(l1x, l1y):
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill="#f4d03f")
    for v in (0, 5, 10):
        yy = PAD_T + plot_h * (1 - v / 10)
        d.text((W - PAD_R + 10, yy - 8), f"L1 {v}", font=f_small, fill="#f4d03f")
        d.line([(W - PAD_R - 6, yy), (W - PAD_R, yy)], fill="#f4d03f", width=2)

    # 图例
    ly = H - 62
    d.rectangle([PAD_L, ly, PAD_L + 16, ly + 16], fill="#e74c3c")
    d.text((PAD_L + 24, ly - 2), "封板涨停", font=f_small, fill="#c8d2e2")
    d.rectangle([PAD_L + 130, ly, PAD_L + 146, ly + 16], fill="#2ecc71")
    d.text((PAD_L + 154, ly - 2), "跌停", font=f_small, fill="#c8d2e2")
    d.line([(PAD_L + 236, ly + 8), (PAD_L + 268, ly + 8)], fill="#f4d03f", width=3)
    d.text((PAD_L + 276, ly - 2), "L1 情绪分", font=f_small, fill="#c8d2e2")
    d.text((PAD_L + 420, ly - 2), "柱下数字 = 全市场涨跌幅中位数", font=f_small, fill="#6f7c92")

    gaps = [f"{r['gap']:+.1f}" for r in rows if r["gap"] is not None]
    if gaps:
        d.text((PAD_L, H - 40), "护盘裂口（沪深300 − 个股中位，pp）：" + " / ".join(gaps),
               font=f_small, fill="#93a0b5")

    out = OUT / "情绪读数_最新.png"
    img.save(out)
    print(f"[chart] {out}  {W}x{H}  {len(rows)} 天")
    return 0


if __name__ == "__main__":
    sys.exit(main())
