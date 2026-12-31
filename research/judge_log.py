"""判定回填：把每天的档位判定落成记录，回填次日结果，算命中率。

口径（阈值与 daily.judge 一致）：
  kill  : 跌停>=40 或 涨停<=20
  repair: 涨停>=60 且 跌停<=15
  split : 涨停>=45
  shrink: 其余
封板判定用 exact.classify（真实限价，与 metrics.compute 同一套），不走 metrics.compute
（它会为算晋级率去读历史分片，单日 1.5 秒；这里只需要宽度与中位，直接读快照 0.05 秒）。

命中定义（只看方向，不预测幅度）：
  kill          -> 次日全市场中位 < 0 记为命中
  repair/split  -> 次日全市场中位 > 0 记为命中
  shrink        -> 不计入命中率，只记录
观察名单回填（连板>=2 的票）：次日收益 = 次日 close / 当日 close - 1（收盘对收盘，不含成本）

样本提示：data/snap 从 2026-11-09 起共 20 个交易日，样本小，只作方向校准，不当规则。

用法：
  python judge_log.py --report
  python judge_log.py --json
  python judge_log.py --summary 10
"""
from __future__ import annotations

import glob
import json
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SNAP_DIR = os.path.join(HERE, "data", "snap")
CACHE = os.path.join(HERE, "out", "judge_cache.json")
CACHE_VER = 2      # 2 = 改走快照自带 up_limit/down_limit（与 metrics.compute 同口径）
EPS = 0.001

sys.path.insert(0, HERE)
import exact  # noqa: E402
import metrics  # noqa: E402

_POOL = None
_CACHE = None


def _pool():
    global _POOL
    if _POOL is None:
        _POOL = metrics.load_pool()
    return _POOL


def trading_days():
    out = []
    for p in glob.glob(os.path.join(SNAP_DIR, "*.json")):
        d = os.path.basename(p)[:-len(".json")]
        if len(d) == 10 and d[4] == "-" and d[7] == "-":
            out.append(d)
    return sorted(out)


def load_snap(day):
    with open(os.path.join(SNAP_DIR, day + ".json"), encoding="utf-8") as f:
        return json.load(f).get("rows") or {}


def _cache_read():
    global _CACHE
    if _CACHE is None:
        try:
            with open(CACHE, encoding="utf-8") as f:
                _CACHE = json.load(f)
        except Exception:
            _CACHE = {}
        if _CACHE.get("_v") != CACHE_VER:   # 口径变了就整体作废重算
            _CACHE = {"_v": CACHE_VER}
    return _CACHE


def _cache_write():
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        _CACHE["_v"] = CACHE_VER
        with open(CACHE, "w", encoding="utf-8") as f:
            json.dump(_CACHE, f, ensure_ascii=False)
    except Exception as e:  # 缓存写不进不算失败，只是下次重算
        print("[judge_log] cache write failed:", e, file=sys.stderr)


def day_stats(day):
    """涨停/跌停家数 + 全市场中位（口径同 metrics.compute，走快照 + exact）。"""
    cache = _cache_read()
    if day in cache:
        return cache[day]
    rows = load_snap(day)
    pool = _pool()
    lu = ld = 0
    pcts = []
    for code, r in rows.items():
        close, pre = r.get("close"), r.get("preclose")
        # 传 snap=r 用快照自带的交易所限价，与 metrics.compute 完全同口径
        up, dn, _z = exact.classify(code, r.get("name", ""), close,
                                    r.get("high"), pre, snap=r)
        if up:
            lu += 1
        if dn:
            ld += 1
        # metrics.compute 的中位是 close/preclose-1（不是快照的 chg_pct），这里保持一致
        if close and pre and close > 0 and pre > 0:
            pcts.append(close / pre - 1.0)
    st = {
        "limit_up": lu,
        "limit_down": ld,
        "median": round(statistics.median(pcts) * 100, 2) if pcts else None,
        "stocks": len(rows),
    }
    cache[day] = st
    _cache_write()
    return st


def verdict(st):
    lu, ld = st["limit_up"], st["limit_down"]
    if ld >= 40 or lu <= 20:
        return "kill"
    if lu >= 60 and ld <= 15:
        return "repair"
    if lu >= 45:
        return "split"
    return "shrink"


def _is_limit(r):
    close, up = r.get("close"), r.get("up_limit")
    return close is not None and up is not None and close >= up - EPS


def build(n=None):
    """逐日复算 + 回填；n 给定时只算最近 n 天（仍需全序列算连板）。"""
    days = trading_days()
    rows_by_day = {d: load_snap(d) for d in days}
    streak = {}
    recs = []
    for i, d in enumerate(days):
        rows = rows_by_day[d]
        board = {c: streak.get(c, 0) + 1 for c, r in rows.items() if _is_limit(r)}
        watch = [{"code": c, "board": board[c]} for c, b in board.items() if b >= 2]
        st = day_stats(d)
        nxt = None
        if i + 1 < len(days):
            d2 = days[i + 1]
            rows2 = rows_by_day[d2]
            st2 = day_stats(d2)
            rets = []
            for w in watch:
                a, b = rows.get(w["code"]) or {}, rows2.get(w["code"]) or {}
                if a.get("close") and b.get("close"):
                    rets.append(b["close"] / a["close"] - 1.0)
            nxt = {
                "date": d2, "median": st2["median"],
                "limit_up": st2["limit_up"], "limit_down": st2["limit_down"],
                "watch_n": len(rets),
                "watch_median": round(statistics.median(rets) * 100, 2) if rets else None,
                "watch_win": round(sum(1 for x in rets if x > 0) / len(rets), 3) if rets else None,
            }
        recs.append({"date": d, "verdict": verdict(st), "limit_up": st["limit_up"],
                     "limit_down": st["limit_down"], "median": st["median"],
                     "watch": watch, "next": nxt})
        streak = {c: (streak.get(c, 0) + 1 if _is_limit(r) else 0) for c, r in rows.items()}
    if n:
        recs = recs[-n:]
    return {"days": days, "records": recs, "summary": summarize(recs)}


def summarize(recs):
    hit = {"kill": [0, 0], "repair": [0, 0], "split": [0, 0]}
    wm, ww = [], []
    wby = {"kill": [], "repair": [], "split": []}   # 各档位各自的「名单次日」样本
    for r in recs:
        nb = r.get("next")
        if not nb:
            continue
        v = r["verdict"]
        if v in hit:
            ok = nb["median"] < 0 if v == "kill" else nb["median"] > 0
            hit[v][0] += 1 if ok else 0
            hit[v][1] += 1
        if nb.get("watch_median") is not None:
            wm.append(nb["watch_median"])
            ww.append(nb["watch_win"])
            if v in wby:
                wby[v].append((nb["watch_median"], nb["watch_win"]))
    tot_ok = sum(x[0] for x in hit.values())
    tot_n = sum(x[1] for x in hit.values())
    by_verdict = {}
    for k, rows in wby.items():
        if rows:
            by_verdict[k] = {
                "days": len(rows),
                "median": round(statistics.median([x[0] for x in rows]), 2),
                "win_avg": round(sum(x[1] for x in rows) / len(rows), 3),
            }
    return {
        "evaluated": sum(1 for r in recs if r.get("next")),
        "hit": {k: {"ok": v[0], "n": v[1]} for k, v in hit.items()},
        "hit_rate": round(tot_ok / tot_n, 3) if tot_n else None,
        "watch_days": len(wm),
        "watch_median": round(statistics.median(wm), 2) if wm else None,
        "watch_win_avg": round(sum(ww) / len(ww), 3) if ww else None,
        "watch_by_verdict": by_verdict,
    }


def summary_lines(n=10, watch_min_days=10):
    """给日卡用的两行：第一行判定命中（按档位），第二行名单次日表现（按档位）。

    watch_min_days：名单那行每档最少样本日数，不足的档位不展示；全不足则显式报「样本不足」。
    """
    data = build(n=n + 1)
    recs = [r for r in data["records"] if r.get("next")][-n:]
    if not recs:
        return []
    s = summarize(recs)
    parts = []
    for k in ("kill", "repair", "split"):
        ok, cnt = s["hit"][k]["ok"], s["hit"][k]["n"]
        if cnt:
            parts.append(f"{k} {ok}/{cnt}（{ok / cnt * 100:.0f}%）")
    rate = f"{s['hit_rate'] * 100:.0f}%" if s["hit_rate"] is not None else "-"
    line1 = f"回填（近 {len(recs)} 日）：判定 {rate}｜" + ("、".join(parts) if parts else "无判定样本")

    wp, small = [], []
    for k in ("kill", "repair", "split"):
        d = s["watch_by_verdict"].get(k)
        if not d:
            continue
        if d["days"] >= watch_min_days:
            wp.append(f"{k} {d['median']:+.2f}%/胜 {d['win_avg'] * 100:.0f}%（{d['days']} 日）")
        else:
            small.append(f"{k} {d['days']}")
    if wp:
        line2 = "名单次日（按判定档）：" + "、".join(wp)
    elif small:
        line2 = ("名单次日（按判定档）：样本不足（门槛 %d 日/档；当前 %s 日）"
                 % (watch_min_days, "、".join(small)))
    else:
        return [line1]
    return [line1, line2]


def summary_line(n=10):
    """兼容旧调用：两行用全角竖线拼成一行。"""
    lines = summary_lines(n)
    return "｜".join(lines) if lines else ""


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--json" in argv:
        print(json.dumps(build(), ensure_ascii=False, indent=1))
        return 0
    if "--summary" in argv:
        k = argv.index("--summary")
        n = int(argv[k + 1]) if k + 1 < len(argv) else 10
        print(summary_line(n) or "(样本不足)")
        return 0
    data = build()
    s = data["summary"]
    print(f"交易日快照 {len(data['days'])} 天：{data['days'][0]} ~ {data['days'][-1]}")
    print("日期        档位    涨停/跌停   中位      名单  次日中位  名单次日中位/胜率")
    for r in data["records"]:
        nb = r.get("next") or {}
        wm, ww = nb.get("watch_median"), nb.get("watch_win")
        nxt_s = "-" if nb.get("median") is None else "%+.2f%%" % nb["median"]
        wm_s = "-" if wm is None else "%+.2f%%" % wm
        ww_s = "-" if ww is None else "%.0f%%" % (ww * 100)
        print("%s  %-7s %3d/%-4d %+7.2f%%  %4d  %8s  %8s / %4s"
              % (r["date"], r["verdict"], r["limit_up"], r["limit_down"],
                 r["median"], len(r["watch"]), nxt_s, wm_s, ww_s))
    print("-" * 74)
    print(f"命中率 {s['hit_rate']*100:.0f}%（{s['evaluated']} 天有次日）｜"
          f"kill {s['hit']['kill']['ok']}/{s['hit']['kill']['n']}｜"
          f"repair {s['hit']['repair']['ok']}/{s['hit']['repair']['n']}｜"
          f"split {s['hit']['split']['ok']}/{s['hit']['split']['n']}")
    if s["watch_median"] is not None:
        print(f"观察名单（连板>=2）：{s['watch_days']} 个交易日有次日，"
              f"次日中位 {s['watch_median']:+.2f}%，平均胜率 {s['watch_win_avg']*100:.0f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
