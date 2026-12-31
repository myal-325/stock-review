"""把「历史 shard + 当日快照」重放进仓库的情绪引擎，但用**精确涨跌停口径**覆盖 flags。

结果：L1/L2/L3、炸板率、晋级率、仓位档全部基于真实封板数据。
用法：python engine_run.py [--date 2026-11-13]
输出：out/state_<date>.json
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys
import time
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import exact  # noqa: E402
from metrics import load_pool, load_history, load_snapshots, PROJ, OUT  # noqa: E402

sys.path.insert(0, PROJ)
from src.indicators import Bar, to_signal  # noqa: E402
from src.sentiment import Config, EmotionEngine, State  # noqa: E402

WARMUP = "2026-08-03"


def load_hs300():
    path = os.path.join(PROJ, "_data", "hs300.json")
    with open(path, encoding="utf-8") as f:
        return {k: float(v) for k, v in json.load(f).items()}


def index_return_today(date):
    """沪深300 当日涨跌幅（快照里没有指数，单独抓一次）。"""
    import urllib.request
    try:
        req = urllib.request.Request("https://qt.gtimg.cn/q=sh000300",
                                     headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
        txt = urllib.request.urlopen(req, timeout=10).read().decode("gbk", "replace")
        f = txt.split('="', 1)[1].rstrip('";\n').split("~")
        close, pre = float(f[3]), float(f[4])
        if f[30][:8] == date.replace("-", "") and pre > 0:
            return close / pre - 1.0
    except Exception:
        pass
    return None


def build_series(pool, hist, snaps, upto):
    """code -> [(date, o,h,l,c,pc,vol,amt,to)]，已把快照接在 shard 后面。"""
    series = {}
    for code, rows in hist.items():
        series[code] = [r for r in rows if r[0] <= upto]
    for code, b in (snaps.get(upto) or {}).items():
        if b.get("open") is None:
            continue
        bar = [upto, b["open"], b["high"], b["low"], b["close"], b["preclose"],
               (b["volume"] or 0) * 100, (b["amount_wan"] or 0) * 1e4, b["turnover"] or 0.0]
        rows = series.setdefault(code, [])
        if rows and rows[-1][0] == upto:
            rows[-1] = bar
        else:
            rows.append(bar)
    return series


def run(target):
    t0 = time.time()
    pool = load_pool()
    hist = load_history()
    snaps = load_snapshots(upto=target)
    series = build_series(pool, hist, snaps, target)
    print(f"series={len(series)} loaded {time.time()-t0:.1f}s")

    hs = load_hs300()
    today_ret = index_return_today(target)
    if today_ret is not None:
        hs[target] = today_ret

    eng = EmotionEngine(Config(), State())
    sig_by_date = defaultdict(list)
    last = None
    t1 = time.time()
    for code, rows in series.items():
        info = pool.get(code, {})
        name = info.get("name") or (snaps.get(target, {}).get(code, {}) or {}).get("name", "")
        industry = info.get("industry", "?")
        histbars = []
        run_up = 0
        for r in rows:
            d = r[0]
            if d > target:
                break
            bar = Bar(code, preclose=r[5], open=r[1], high=r[2], low=r[3], close=r[4],
                      turnover=r[8], industry=industry, name=name, date=d)
            if d >= WARMUP:
                snap = (snaps.get(d) or {}).get(code)
                lu, ld, br = exact.classify(code, name, r[4], r[2], r[5], snap)
                run_up = run_up + 1 if lu else 0
                sig = to_signal(bar, histbars)
                bn = run_up if lu else (run_up + 1 if br else 0)
                sig.flags = dataclasses.replace(sig.flags, limit_up=lu, limit_down=ld,
                                                break_up=br, board_num=bn)
                sig_by_date[d].append(sig)
            else:
                if r[5] > 0 and r[4] / r[5] - 1 >= exact.board_pct(code, name) - 0.002:
                    run_up += 1
                else:
                    run_up = 0
            histbars.append(bar)
            if d == target:
                last = bar
    print(f"signals built {time.time()-t1:.1f}s")

    dates = sorted(sig_by_date)
    snaps_out = []
    t2 = time.time()
    for d in dates:
        s = eng.update(d, sig_by_date[d], hs.get(d))
        snaps_out.append(s)
    print(f"engine {time.time()-t2:.1f}s over {len(dates)} days")

    final = snaps_out[-1]
    res = dict(date=target, index_ret=today_ret, snapshot=dataclasses.asdict(final),
               series=[dict(date=s.date, l1=s.l1, l2=s.l2, l3=s.l3, mood=s.mood,
                            tier=s.position_tier, leader=s.leader,
                            lu=s.limit_up_count, ld=s.limit_down_count,
                            fry=s.fry_rate, promote=s.promote_rate,
                            sector=s.main_sector, hl=s.main_sector_hl) for s in snaps_out],
               config=dict(single_limit=Config().position_tiers))
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"state_{target}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, default=str, indent=2)
    print(f"L1={final.l1} L2={final.l2}({final.l2_parts}) mood={final.mood} "
          f"lu={final.limit_up_count} ld={final.limit_down_count} fry={final.fry_rate} "
          f"promote={final.promote_rate} tier={final.position_tier} sector={final.main_sector}")
    print(f"saved {path}")
    return res


def main():
    args = sys.argv[1:]
    date = args[args.index("--date") + 1] if "--date" in args else sorted(
        os.path.basename(p)[:10] for p in __import__("glob").glob(os.path.join(HERE, "data", "snap", "*.json")))[-1]
    run(date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
