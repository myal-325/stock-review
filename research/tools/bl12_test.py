# -*- coding: utf-8 -*-
"""通达信「布林顶底」（视频 1.2 版：BOLLB 上穿 0.5 / 1 + OBV + MACD + RSI）五年回测

视频源码（逐帧读出，末尾几行被编辑器裁掉，按语义补全）：
    主图:
      MID:=MA(CLOSE,20); TMP:=STD(CLOSE,20);
      TOP:=MID+2*TMP; BOTTOM:=MID-2*TMP;
      UPPER:TOP,COLORMAGENTA,DOTLINE; LOWER:BOTTOM,COLORCYAN,DOTLINE;
      MA20:MID,COLORWHITE,LINETHICK2;              {上翘白、下弯绿}
      BOLLB:=(CLOSE-BOTTOM)/(TOP-BOTTOM);
      DIF:=EMA(C,12)-EMA(C,26); DEA:=EMA(DIF,9); MACD:=(DIF-DEA)*2;
      MACD_UP:=MACD>REF(MACD,1) AND DIF>DEA;
      VA:=IF(CLOSE>REF(CLOSE,1),VOL,-VOL);
      OBV:=SUM(IF(CLOSE=REF(CLOSE,1),0,VA),0); MAOBV:=MA(OBV,30);
      BUY1:=CROSS(BOLLB,0.5) AND OBV>MAOBV AND MACD_UP;
      BUY2:=CROSS(BOLLB,1)   AND OBV>MAOBV AND RSI1>50;
      DRAWTEXT(BUY1,BOLLB*0.97,'B'),COLORWHITE; DRAWTEXT(SELL1,BOLLB*1.03,'S'),COLORGREEN;
    副图: BOLLB(红) + WIDTH(黄) + 0/0.5/1 三条灰虚线

与 2026-11 那版（商店 11196 人安装的 1.0）相比，关键差异：
  1.0 的 B 点 = CROSS(BOLLB, WIDTH) —— 价格位置(0~1) 与带宽比例(0.1~0.3) 跨量纲交叉；
  1.2 改成 CROSS(BOLLB, 0.5/1.0) —— 与常数比，量纲问题消失，并叠加 OBV / MACD / RSI 三重过滤。
本脚本量化回答：这个改动把期望从负变成什么。

口径：data/hist10 主板非 ST，2021-11-22 ~ 2026-11-19，成交额≥2 亿、价≥2 元，
     信号日收盘判定 → 次日开盘买 → 持有 N 日收盘卖，双边成本 0.30%。
"""
import io
import json
import os
import sys
import glob

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import numpy as np

HIST = os.environ.get("HIST_DIR", "data/hist10")
POOL = r"D:\sc\123456\新建文件夹\yal\yal\yal-a股\_pool.json"
START, END = "2021-11-22", "2026-11-19"
COST = 0.003
HORIZONS = (3, 5, 10)
MIN_AMT, MIN_PRICE, MIN_BARS = 2e8, 2.0, 70


def load_pool():
    with io.open(POOL, encoding="utf-8") as f:
        pool = json.load(f)
    keep = set()
    for p in pool:
        c, n = p["code"], p.get("name") or ""
        if not (c.startswith("sh.60") or c.startswith("sz.00")):
            continue
        if "ST" in n.upper() or "退" in n:
            continue
        keep.add(c)
    return keep


def ema(x, n):
    a = 2.0 / (n + 1)
    out = x.copy()
    for i in range(1, len(x)):
        out[i] = a * x[i] + (1 - a) * out[i - 1]
    return out


def roll_mean(x, n):
    c = x.cumsum()
    out = np.full(len(x), np.nan)
    out[n - 1:] = (c[n - 1:] - np.concatenate(([0.0], c[:-n]))) / n
    return out


def roll_std(x, n):
    m = roll_mean(x, n)
    m2 = roll_mean(x * x, n)
    v = np.maximum(m2 - m * m, 0.0)
    return np.sqrt(v)


def rsi(c, n=6):
    d = np.diff(c, prepend=c[0])
    up = np.where(d > 0, d, 0.0)
    dn = np.where(d < 0, -d, 0.0)
    au, ad = ema(up, n), ema(dn, n)
    return 100.0 * au / np.where(au + ad == 0, np.nan, au + ad)


def cross_up(a, b):
    prev = np.concatenate(([np.nan], a[:-1]))
    prevb = b if np.isscalar(b) else np.concatenate(([np.nan], b[:-1]))
    return (a > b) & (prev <= prevb)


def main():
    keep = load_pool()
    print(f"[pool] 主板非 ST {len(keep)} 只  窗口 {START}~{END}")
    VAR = ("buy1", "buy2", "both")
    acc = {v: {h: [0, 0.0, 0.0, 0] for h in HORIZONS} for v in VAR}
    base = {h: [0, 0.0, 0.0, 0] for h in HORIZONS}
    bars = 0
    for path in sorted(glob.glob(os.path.join(HIST, "shard_*.jsonl"))):
        with io.open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                raw = obj.get("code", "")
                code = raw if "." in raw else raw[:2] + "." + raw[2:]
                if code not in keep:
                    continue
                rows = [r for r in (obj.get("rows") or []) if r[4] not in ("", None)]
                rows = [r for r in rows if START <= str(r[0]) <= END or str(r[0]) < START]
                if len(rows) < MIN_BARS:
                    continue
                rows.sort(key=lambda r: r[0])
                dates = np.array([str(r[0]) for r in rows])
                o = np.array([float(r[1]) for r in rows])
                c = np.array([float(r[4]) for r in rows])
                amt = np.array([float(r[6]) for r in rows])
                n = len(c)

                mid = roll_mean(c, 20)
                tmp = roll_std(c, 20)
                top, bot = mid + 2 * tmp, mid - 2 * tmp
                span = np.where(top > bot, top - bot, np.nan)
                bollb = (c - bot) / span

                dif = ema(c, 12) - ema(c, 26)
                dea = ema(dif, 9)
                macd = 2 * (dif - dea)
                prev_macd = np.concatenate(([np.nan], macd[:-1]))
                macd_up = (macd > prev_macd) & (dif > dea)

                # OBV：hist10 没有成交量，用 成交额/收盘价 作量能代理
                vol = amt / np.where(c > 0, c, np.nan)
                sgn = np.sign(np.concatenate(([0.0], np.diff(c))))
                obv = np.cumsum(np.nan_to_num(sgn * np.nan_to_num(vol)))
                maobv = roll_mean(obv, 30)
                r = rsi(c, 6)

                b1 = cross_up(bollb, 0.5) & (obv > maobv) & macd_up
                b2 = cross_up(bollb, 1.0) & (obv > maobv) & (r > 50)

                liquid = (amt >= MIN_AMT) & (c >= MIN_PRICE)
                inwin = (dates >= START)
                valid = (~np.isnan(bollb)) & (~np.isnan(maobv)) & liquid

                for i in range(MIN_BARS, n - max(HORIZONS) - 1):
                    if not valid[i] or not inwin[i]:
                        continue
                    bars += 1
                    e = o[i + 1]
                    if e <= 0:
                        continue
                    for h in HORIZONS:
                        j = i + 1 + h
                        if j >= n:
                            continue
                        ret = c[j] / e - 1.0 - COST
                        s = base[h]
                        s[0] += 1
                        s[1] += ret
                        s[2] += ret * ret
                        s[3] += 1 if ret > 0 else 0
                        for v, flag in (("buy1", b1[i]), ("buy2", b2[i]), ("both", b1[i] or b2[i])):
                            if flag:
                                a = acc[v][h]
                                a[0] += 1
                                a[1] += ret
                                a[2] += ret * ret
                                a[3] += 1 if ret > 0 else 0

    def stat(s):
        nn = s[0]
        if nn < 2:
            return (0, 0.0, 0.0, 0.0, 0.0)
        m = s[1] / nn
        var = max(s[2] / nn - m * m, 0.0)
        t = m / (var / nn) ** 0.5 if var > 0 else 0.0
        return (nn, m * 100, t, s[3] / nn * 100, 0.0)

    print(f"[bars] 合格股票日 {bars:,}")
    print("\n基准（同期所有合格股票日，持有 N 日）：")
    bstat = {h: stat(base[h]) for h in HORIZONS}
    for h in HORIZONS:
        nn, m, t, w, _ = bstat[h]
        print(f"  {h:>2}日  n={nn:>8,}  均 {m:+.2f}%  t={t:+.2f}  胜率 {w:.1f}%")
    print("\n信号组：")
    for v in VAR:
        print(f"[{v}]")
        for h in HORIZONS:
            nn, m, t, w, _ = stat(acc[v][h])
            ex = m - bstat[h][1]
            print(f"  {h:>2}日  n={nn:>7,}  均 {m:+.2f}%  t={t:+.2f}  胜率 {w:.1f}%  超额 {ex:+.2f}pp")


if __name__ == "__main__":
    main()
