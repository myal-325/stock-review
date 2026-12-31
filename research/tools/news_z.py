# -*- coding: utf-8 -*-
"""「新闻/情绪爆量→散户在高点」的本地检验
用可得的散户情绪代理（全市场成交额、涨停家数）做 250 日滚动 z 值，
|z|>=3 视为“媒体/情绪爆量”事件，按视频里的 7 日延迟平移到“散户入场”，
再统计之后 5/10/20 日的等权收益，并与全样本基准、动量分层对照。
数据：data/panel10.json（tools/daily_panel.py 生成，2722 天 2015-01~2026-11）
"""
import json, os, math, statistics, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL = os.path.join(HERE, "data", "panel10.json")
OUT = os.path.join(HERE, "out", "news_z.json")
WIN, ZTH, COOL, LAG = 250, 3.0, 10, 7
ZTH_LO = 2.0
HZ = (5, 10, 20)

def load():
    d = json.load(open(PANEL, encoding="utf-8"))
    ks = sorted(d)
    return ks, d

def zs(ks, d, field):
    out = []
    for i in range(len(ks)):
        if i < WIN: out.append(None); continue
        w = [d[ks[j]][field] for j in range(i - WIN, i)]
        mu = sum(w) / WIN
        sd = math.sqrt(sum((v - mu) ** 2 for v in w) / (WIN - 1)) or 1e-9
        out.append((d[ks[i]][field] - mu) / sd)
    return out

def fwd(ks, d, i, h):
    if i + h >= len(ks): return None
    return sum(d[ks[j]]["ew"] for j in range(i, i + h))

def prev_mom(ks, d, i, k=20):
    if i < k: return None
    return sum(d[ks[j]]["ew"] for j in range(i - k, i))

def events(z, sign):
    ev, last = [], -10 ** 9
    for i, v in enumerate(z):
        if v is None: continue
        thr = ZTH if sign > 0 else -ZTH_LO
        if (v >= thr if sign > 0 else v <= thr) and i - last >= COOL:
            ev.append(i); last = i
    return ev

def stat(vals):
    n = len(vals)
    if n < 3: return (n, 0.0, 0.0, 0.0)
    m = sum(vals) / n
    sd = statistics.stdev(vals)
    t = m / (sd / math.sqrt(n)) if sd else 0.0
    win = sum(1 for v in vals if v > 0) / n
    return (n, m * 100, t, win)

def base(ks, d, h):
    vals = [v for i in range(len(ks)) if (v := fwd(ks, d, i, h)) is not None]
    n, m, t, w = stat(vals)
    return dict(n=n, mean=round(m, 3), win=round(w, 3))

def run(ks, d, field, label, res):
    z = zs(ks, d, field)
    for sign, nm in ((1, "爆量(z>=3)"), (-1, "冰点(z<=-3)")):
        ev = events(z, sign)
        shifted = [i + LAG for i in ev if i + LAG < len(ks)]
        row = {"field": field, "label": label, "event": nm, "n_raw": len(ev), "n": len(shifted)}
        for h in HZ:
            vals = [v for i in shifted if (v := fwd(ks, d, i, h)) is not None]
            n, m, t, w = stat(vals)
            row[f"h{h}"] = dict(n=n, mean=round(m, 3), t=round(t, 2), win=round(w, 3))
        # 动量分层：事件日之前 20 日累计为正/负
        up = [v for i in shifted if (pm := prev_mom(ks, d, i)) is not None and pm > 0
              for v in [fwd(ks, d, i, 20)] if v is not None]
        dn = [v for i in shifted if (pm := prev_mom(ks, d, i)) is not None and pm <= 0
              for v in [fwd(ks, d, i, 20)] if v is not None]
        row["mom"] = {"前20日涨后20日": stat(up), "前20日跌后20日": stat(dn)}
        res["rows"].append(row)

def main():
    ks, d = load()
    res = {"window": f"{ks[0]}~{ks[-1]}", "days": len(ks), "rows": [],
           "base": {}, "cfg": {"z": ZTH, "lag": LAG, "cooldown": COOL, "win": WIN}}
    for h in HZ:
        res["base"][f"h{h}"] = base(ks, d, h)
    run(ks, d, "amt", "全市场成交额", res)
    run(ks, d, "lu", "封板涨停家数", res)
    # 分段稳定性
    half = len(ks) // 2
    for seg, (a, b) in {"前半": (0, half), "后半": (half, len(ks))}.items():
        ks2 = ks[a:b]; d2 = {k: d[k] for k in ks2}
        for field in ("amt", "lu"):
            z = zs(ks2, d2, field)
            for sign, nm in ((1, "爆量"), (-1, "冰点")):
                ev = [i + LAG for i in events(z, sign) if i + LAG < len(ks2)]
                vals = [v for i in ev if (v := fwd(ks2, d2, i, 20)) is not None]
                n, m, t, w = stat(vals)
                res.setdefault("seg", []).append(
                    dict(seg=seg, field=field, event=nm, n=n, mean=round(m, 3), t=round(t, 2), win=round(w, 3)))
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: res[k] for k in ("window", "days", "base")}, ensure_ascii=False))
    for r in res["rows"]:
        print(f"\n[{r['label']}] {r['event']}  原始 {r['n_raw']} 次 → 延迟7日后 {r['n']} 次")
        for h in HZ:
            x = r[f"h{h}"]
            ex = x["mean"] - res["base"][f"h{h}"]["mean"]
            print(f"  {h:>2}日 {x['mean']:+.2f}%  超额 {ex:+.2f}pp  t={x['t']:+.2f}  胜率 {x['win']*100:.0f}%  n={x['n']}")
        m1 = r["mom"]["前20日涨后20日"]; m2 = r["mom"]["前20日跌后20日"]
        print(f"  动量分层(20日): 前涨 {m1[1]:+.2f}% (t={m1[2]:+.2f},n={m1[0]}) | 前跌 {m2[1]:+.2f}% (t={m2[2]:+.2f},n={m2[0]})")
    print("\n[分段]")
    for s in res["seg"]:
        print(f"  {s['seg']} {s['field']} {s['event']:>4} 20日 {s['mean']:+.2f}% t={s['t']:+.2f} n={s['n']}")
    print(f"\n[out] {OUT}")

if __name__ == "__main__":
    main()
