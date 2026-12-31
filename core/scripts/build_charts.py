"""构建看板用的长历史图表数据（指数 / 护盘裂口 / 国家队持仓）。

一次产出 out/charts.json：
  idx   {dates[], series[{name, vals[]}]}        5 个指数收盘（5 年日频）
  gap   {daily, month, quarter}  每档 {dates[], vals[]}   护盘裂口（指数涨跌 − 个股中位）
  etf   {daily, month, quarter}  每档 {dates[], groups[{key,name,vals[]}]}
        规模估算 = 季报净资产 ÷ 季末指数 × 当日指数（份额按季报阶梯）

用法： python tools/build_charts.py [--years 5]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "out")
DB = "D:/exe/marketdb/market.duckdb"
GAP_HIST = os.path.join(ROOT, "data", "gap_hist.json")


def load_snap_medians():
    """从 data/snap/*.json 计算每日个股涨跌中位（与日卡同口径）。"""
    import glob, statistics
    out = {}
    for fp in sorted(glob.glob(os.path.join(ROOT, "data", "snap", "*.json"))):
        day = os.path.basename(fp)[:-5]
        try:
            raw = json.load(open(fp, encoding="utf-8"))
        except Exception:
            continue
        rows = raw.get("rows") or raw
        vals = []
        for r in rows.values() if isinstance(rows, dict) else rows:
            v = r.get("chg_pct")
            if v is None:
                continue
            try:
                vals.append(float(v))
            except (TypeError, ValueError):
                continue
        if len(vals) >= 200:
            out[day] = round(statistics.median(vals), 2)
    return out

IDX = [
    ("sh000001", "上证指数"),
    ("sz399001", "深证成指"),
    ("sz399006", "创业板指"),
    ("sh000688", "科创50"),
    ("sh000300", "沪深300"),
]
EXTRA = ["sh000016", "sh000905", "sh000852"]   # 分组口径用，不进指数图
GROUPS = [
    ("hs300", "沪深300", "sh000300"),
    ("sz50", "上证50", "sh000016"),
    ("zz500", "中证500", "sh000905"),
    ("zz1000", "中证1000", "sh000852"),
]


def fetch_kline(code: str, count: int = 1400) -> list[tuple[str, float]]:
    """腾讯日线（前复权），返回 [(YYYY-MM-DD, close)]。"""
    url = ("https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
           f"?param={code},day,,,{count},")
    for _ in range(4):
        try:
            raw = urllib.request.urlopen(url, timeout=20).read().decode("utf-8", "ignore")
            d = json.loads(raw)["data"][code]
            rows = d.get("qfqday") or d.get("day") or []
            out = [(r[0], float(r[2])) for r in rows if len(r) >= 3]
            if out:
                return out
        except Exception as e:
            print(f"  retry {code}: {e}", file=sys.stderr)
            time.sleep(1.5)
    return []


def bucket(rows: list[tuple[str, float]], freq: str) -> list[tuple[str, float]]:
    """按 日/月/季 取最后一个交易日。"""
    if freq == "daily":
        return rows
    key = (lambda d: d[:7]) if freq == "month" else (lambda d: f"{d[:4]}-{((int(d[5:7]) - 1) // 3) * 3 + 3:02d}")
    out, seen = [], {}
    for d, v in rows:
        k = key(d)
        if k in seen:
            out[seen[k]] = (d, v)
        else:
            seen[k] = len(out)
            out.append((d, v))
    return out


def gap_from_snapshots(idx_daily, start, computed_gap=None):
    """用 data/snap 快照 + 沪深300 日线更新护盘裂口（日/月/季）。

    服务器没有 DuckDB 时，以 data/gap_hist.json 为底追加新交易日；
    已有历史点保持不动；当月/当季点按最新快照滚动更新。
    """
    import bisect
    import glob
    import statistics

    base = computed_gap if (computed_gap and computed_gap.get("daily")) else None
    if base is None:
        try:
            base = json.load(open(GAP_HIST, encoding="utf-8"))
        except Exception:
            base = {}

    def unpack(key):
        g = base.get(key) or {}
        return {d: float(v) for d, v in zip(g.get("dates") or [], g.get("vals") or []) if v is not None}

    daily, month, quarter = unpack("daily"), unpack("month"), unpack("quarter")
    hs_rows = [(d, float(v)) for d, v in idx_daily.get("sh000300", []) if v is not None]
    hs = dict(hs_rows)
    hs_dates = [d for d, _ in hs_rows]
    if not hs_dates:
        print("  ! 无沪深300日线，护盘裂口沿用历史")
        return {"daily": {"dates": sorted(daily), "vals": [daily[d] for d in sorted(daily)]},
                "month": {"dates": sorted(month), "vals": [month[d] for d in sorted(month)]},
                "quarter": {"dates": sorted(quarter), "vals": [quarter[d] for d in sorted(quarter)]}}

    snaps = []
    for fp in sorted(glob.glob(os.path.join(ROOT, "data", "snap", "*.json"))):
        day = os.path.basename(fp)[:-5]
        if day < start or day not in hs:
            continue
        try:
            raw = json.load(open(fp, encoding="utf-8"))
        except Exception:
            continue
        rows = raw.get("rows") or raw
        vals, closes = [], {}
        it = rows.items() if isinstance(rows, dict) else ((str(r.get("code", "")), r) for r in rows)
        for code, r in it:
            v = r.get("chg_pct")
            if v is not None:
                try:
                    vals.append(float(v))
                except (TypeError, ValueError):
                    pass
            c = r.get("close")
            if c is not None:
                try:
                    c = float(c)
                    if c > 0:
                        closes[str(code)] = c
                except (TypeError, ValueError):
                    pass
        if len(vals) >= 200:
            snaps.append((day, statistics.median(vals), closes))

    # 日频：只追加历史最后一天之后的新交易日，旧点保持原口径
    last_existing = max(daily) if daily else ""
    added = 0
    for day, med, _ in snaps:
        if day <= last_existing:
            continue
        i = bisect.bisect_left(hs_dates, day)
        if i <= 0 or hs_dates[i] != day:
            continue
        ic = (hs[day] / hs[hs_dates[i - 1]] - 1) * 100
        daily[day] = round(ic - med, 2)
        added += 1

    # 月频：仅处理快照从当月首个交易日就完整覆盖的月份（如 12 月）
    mons = {}
    for day, _, closes in snaps:
        ym = day[:7]
        m = mons.setdefault(ym, {"first": {}, "last": {}, "first_date": day, "last_date": day})
        m["last_date"] = day
        for code, c in closes.items():
            m["first"].setdefault(code, c)
            m["last"][code] = c
    for ym in sorted(mons):
        m = mons[ym]
        mdays = [d for d in hs_dates if d[:7] == ym]
        if not mdays or m["first_date"] > mdays[0]:
            continue
        ratios = []
        for code, c0 in m["first"].items():
            c1 = m["last"].get(code)
            if c1 is None or c0 <= 0:
                continue
            r = c1 / c0
            if 0.6 <= r <= 1.6:
                ratios.append(r - 1)
        if len(ratios) < 200:
            continue
        med_m = statistics.median(ratios) * 100
        end_date = m["last_date"]
        if end_date not in hs:
            j = bisect.bisect_right(hs_dates, end_date) - 1
            if j < 0:
                continue
            end_date = hs_dates[j]
        prev_mdays = [d for d in hs_dates if d[:7] < ym]
        if not prev_mdays:
            continue
        ic = (hs[end_date] / hs[prev_mdays[-1]] - 1) * 100
        for d in [d for d in month if d[:7] == ym]:
            del month[d]
        month[end_date] = round(ic - med_m, 2)

    # 季频：当前季度 = 季内各月（月频 gap 反推月度中位）+ 季度指数涨跌
    def qkey(ym):
        return ym[:4] + "-" + "%02d" % (((int(ym[5:7]) - 1) // 3) * 3 + 3)

    if month:
        latest_q = qkey(max(d[:7] for d in month))
        qms = sorted({d[:7] for d in month if qkey(d[:7]) == latest_q})
        meds, q_end = {}, ""
        for ym in qms:
            dp = max(d for d in month if d[:7] == ym)
            if dp not in hs:
                continue
            prev_mdays = [d for d in hs_dates if d[:7] < ym]
            if not prev_mdays:
                continue
            meds[ym] = (hs[dp] / hs[prev_mdays[-1]] - 1) * 100 - month[dp]
            q_end = max(q_end, dp)
        if qms and len(meds) == len(qms):
            prev_qdays = [d for d in hs_dates if d[:7] < min(qms)]
            if prev_qdays and q_end in hs:
                ic_q = (hs[q_end] / hs[prev_qdays[-1]] - 1) * 100
                for d in [d for d in quarter if qkey(d[:7]) == latest_q]:
                    del quarter[d]
                quarter[q_end] = round(ic_q - sum(meds.values()), 2)

    def pack(d):
        ds = sorted(d)
        return {"dates": ds, "vals": [d[k] for k in ds]}

    out = {"daily": pack(daily), "month": pack(month), "quarter": pack(quarter)}
    print(f"  snapshot: +{added} 日 -> {len(out['daily']['dates'])} 点；月频末 {list(zip(out['month']['dates'][-2:], out['month']['vals'][-2:]))}；季频末 {list(zip(out['quarter']['dates'][-2:], out['quarter']['vals'][-2:]))}")
    return out


def duck_median(freq: str, start: str) -> list[tuple[str, float]]:
    """个股涨跌幅中位（按日/月/季），返回 [(期末日期, 中位%)]；无库时返回空。"""
    if not os.path.exists(DB):
        print(f"  ! 无 {DB}，跳过个股中位（护盘裂口留空）")
        return []
    import duckdb

    con = duckdb.connect(DB, read_only=True)
    if freq == "daily":
        q = f"""
        WITH d AS (
          SELECT date, thscode, close,
                 lag(close) OVER (PARTITION BY thscode ORDER BY date) AS pc
          FROM raw_kline_daily WHERE date >= DATE '{start}'
        ), c AS (
          SELECT date, close/pc-1 AS chg FROM d
          WHERE pc IS NOT NULL AND pc>0 AND close/pc BETWEEN 0.7 AND 1.3
        )
        SELECT strftime(date,'%Y-%m-%d') d, median(chg)*100 FROM c GROUP BY date ORDER BY date
        """
    else:
        q = f"""
        WITH m AS (
          SELECT strftime(date,'%Y-%m') AS k, thscode,
                 arg_max(close, date) AS cl, arg_min(close, date) AS op,
                 min(date) AS d0, max(date) AS d1
          FROM raw_kline_daily WHERE date >= DATE '{start}' GROUP BY k, thscode
        ), c AS (
          SELECT k, cl/op-1 AS chg, d1 FROM m
          WHERE op>0 AND cl/op BETWEEN 0.6 AND 1.6
        )
        SELECT k, strftime(max(d1),'%Y-%m-%d') d, median(chg)*100
        FROM c GROUP BY k ORDER BY k
        """
    rows = con.execute(q).fetchall()
    con.close()
    if freq == "daily":
        return [(d, float(v)) for d, v in rows]
    # 月 -> 季：按季末月聚合中位
    if freq == "month":
        return [(d, float(v)) for _, d, v in rows]
    agg: dict[str, list] = {}
    for k, d, v in rows:
        qk = f"{k[:4]}-{((int(k[5:7]) - 1) // 3) * 3 + 3:02d}"
        agg.setdefault(qk, []).append((d, float(v)))
    out = []
    for qk in sorted(agg):
        items = agg[qk]
        # 季度中位 ≈ 季度内月度中位之和（未复利，够看），key 用季末交易日
        out.append((max(d for d, _ in items), sum(v for _, v in items)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--years", type=int, default=5)
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    print("[1/4] 指数日线")
    idx_daily: dict[str, list[tuple[str, float]]] = {}
    for code, name in IDX:
        rows = fetch_kline(code)
        idx_daily[code] = rows
        print(f"  {name}: {len(rows)} 根 {rows[0][0] if rows else '-'} ~ {rows[-1][0] if rows else '-'}")

    for c in EXTRA:
        idx_daily[c] = fetch_kline(c, 700)
        print(f"  {c}: {len(idx_daily[c])} 根")

    base = idx_daily["sh000300"]
    dates = [d for d, _ in base]
    start = dates[max(0, len(dates) - args.years * 244)]

    def slice_from(rows):
        return [(d, v) for d, v in rows if d >= start]

    hold_names = ["沪深300", "上证50", "中证500", "中证1000"]
    hold_codes = {"沪深300": "sh000300", "上证50": "sh000016", "中证500": "sh000905", "中证1000": "sh000852"}
    idx_out = {"dates": [], "series": []}
    sl = {c: slice_from(r) for c, r in idx_daily.items()}
    idx_out["dates"] = [d for d, _ in sl["sh000300"]]
    pos = {d: i for i, d in enumerate(idx_out["dates"])}
    for name in hold_names:
        code = hold_codes[name]
        vals = [None] * len(idx_out["dates"])
        for d, v in sl.get(code, []):
            if d in pos:
                vals[pos[d]] = round(v, 2)
        idx_out["series"].append({"key": code, "name": name, "vals": vals})

    print("[2/4] 护盘裂口：个股涨跌中位")
    snap_med = load_snap_medians()
    gap = {"daily": None, "month": None, "quarter": None}
    for freq in ("daily", "month", "quarter"):
        med = duck_median(freq, start)
        if not med:
            continue
        idx_rows = bucket(sl["sh000300"], freq) if freq != "daily" else sl["sh000300"]
        idx_map = dict(idx_rows)
        ds, vs = [], []
        keys = [d for d, _ in idx_rows]
        for i in range(1, len(keys)):
            d0, d1 = keys[i - 1], keys[i]
            if idx_map[d1] and idx_map[d0]:
                ic = (idx_map[d1] / idx_map[d0] - 1) * 100
                ds.append(d1)
                vs.append(None)
                ds_idx = len(ds) - 1
                vs[ds_idx] = ic
        # 对齐中位（快照日优先：与日卡口径一致）
        med_map = {d: v for d, v in med}
        if freq == "daily" and snap_med:
            last_duck = max(med_map) if med_map else ""
            for d, v in snap_med.items():
                if d not in med_map or d > last_duck:
                    med_map[d] = v
        out_v = []
        for d, ic in zip(ds, vs):
            m = med_map.get(d)
            out_v.append(None if (ic is None or m is None) else round(ic - m, 2))
        while out_v and out_v[-1] is None:
            out_v.pop()
            ds.pop()
        gap[freq] = {"dates": ds, "vals": out_v}
        print(f"  {freq}: {len(ds)} 点，非空 {sum(1 for v in out_v if v is not None)}")

    # 无论有无 DuckDB，都用快照补齐/滚动更新护盘裂口（服务器无本地行情库）
    gap = gap_from_snapshots(idx_daily, start, gap)

    date_of = {d: int(time.mktime(time.strptime(d, "%Y-%m-%d"))) for d in dates}
    print("[3/4] 国家队持仓：季报规模 × 指数推算")
    import etf_history

    qs = etf_history.series()          # 合计/分组/单只（季度，亿元）
    q_dates = qs["dates"]
    gseries = {}
    for gkey, gname, _icode in GROUPS:
        gseries[gkey] = qs["groups"].get(gname) or []

    # 实测锚点：out/hs300_etf.json 里的分组规模（亿元）
    actual = {}          # (锚日期, 组名) -> 亿元
    try:
        snaps = json.load(open(os.path.join(OUT, "hs300_etf.json"), encoding="utf-8"))
        for day, rec in snaps.items():
            for gname, g in (rec.get("groups") or {}).items():
                if g.get("aum"):
                    actual[(day, gname)] = round(g["aum"] / 1e8, 1)
    except Exception as e:
        print("  实测锚点缺失:", e)

    def anchors_for(vals, qd, gname, ic_all):
        """季报点 + 实测日频点，按日期排序；同一日期以实测为准。"""
        pts = {}
        for dq, sv in zip(qd, vals):
            if sv is None:
                continue
            cand = [d for d in ic_all if d <= dq]
            if cand:
                pts[max(cand)] = float(sv)
        for (day, gname2), v in actual.items():
            if gname2 == gname and day in ic_all:
                pts[day] = v
        return sorted(pts.items())

    def est(anchor, ic_all, ds):
        """分段：段内先按指数推，再线性校正到段末真实规模（把申赎摊进段内）。"""
        if not anchor:
            return [None] * len(ds)
        out = []
        j = 0
        for d in ds:
            it = ic_all.get(d)
            if it is None:
                out.append(None)
                continue
            while j + 1 < len(anchor) and anchor[j + 1][0] <= d:
                j += 1
            d0, s0 = anchor[j]
            i0 = ic_all.get(d0)
            if not i0:
                out.append(None)
                continue
            val = s0 * it / i0
            if j + 1 < len(anchor):
                d1, s1 = anchor[j + 1]
                i1 = ic_all.get(d1)
                if i1:
                    # 段末校正：把 (真实/指数推算) 的缺口按时间比例摊开
                    gap = (s1 / (s0 * i1 / i0)) if s0 and i0 else 1.0
                    t0 = date_of[d0] if d0 in date_of else None
                    frac = 0.0
                    if t0 is not None:
                        span = (date_of[d1] - t0) or 1
                        frac = max(0.0, min(1.0, (date_of[d] - t0) / span))
                    val = val * (gap ** frac)
            out.append(round(val, 1))
        return out

    gap_hist = {}
    try:
        gap_hist = json.load(open(GAP_HIST, encoding="utf-8"))
    except Exception:
        pass

    prev_charts = {}
    try:
        prev_charts = json.load(open(os.path.join(OUT, "charts.json"), encoding="utf-8"))
    except Exception:
        pass

    etf_out = {"daily": None, "month": None, "quarter": None}
    code_group = {}
    for gkey, gname, icode in GROUPS:
        for code in (qs.get("etfs") or {}):
            code_group.setdefault(code, gkey)
    for freq in ("daily", "month", "quarter"):
        idx_rows = bucket(sl["sh000300"], freq) if freq != "daily" else sl["sh000300"]
        ds = [d for d, _ in idx_rows]
        groups = []
        for gkey, gname, icode in GROUPS:
            ic_all = dict(bucket(sl.get(icode) or [], freq)) if freq != "daily" else dict(sl.get(icode) or [])
            vals = est(anchors_for(gseries.get(gkey) or [], q_dates, gname, ic_all), ic_all, ds)
            if any(v is not None for v in vals):
                groups.append({"key": gkey, "name": gname, "vals": vals})
        etfs = {}
        if freq in ("month", "quarter"):
            for gkey, gname, icode in GROUPS:
                ic_all = dict(bucket(sl.get(icode) or [], freq))
                for code, per in (qs.get("etfs") or {}).items():
                    if code_group.get(code) != gkey:
                        continue
                    v = est(anchors_for(per, q_dates, gname, ic_all), ic_all, ds)
                    if any(x is not None for x in v):
                        etfs[code] = v
        etf_out[freq] = {"dates": ds, "groups": groups, "etfs": etfs,
                         "names": qs.get("names") or {}, "order": qs.get("order") or []}
        filled = sum(1 for g in groups for v in g["vals"] if v is not None)
        print(f"  {freq}: {len(ds)} 天 × {len(groups)} 组 × {len(etfs)} 只，有效点 {filled}")

    print("[4/4] 写 out/charts.json")
    if gap.get("daily"):
        try:
            os.makedirs(os.path.dirname(GAP_HIST), exist_ok=True)
            json.dump(gap, open(GAP_HIST, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
        except Exception as e:
            print("  ! gap_hist 写盘失败:", e)
    elif gap_hist.get("daily"):
        gap = gap_hist
        print("  (无 DuckDB，护盘裂口读 data/gap_hist.json)")
    if (not gap.get("daily")) and prev_charts.get("gap"):
        gap = prev_charts["gap"]
        print("  (无 DuckDB，护盘裂口沿用上一版)")
    payload = {
        "asof": time.strftime("%Y-%m-%d %H:%M:%S"),
        "start": start,
        "idx": idx_out,
        "gap": gap,
        "etf": etf_out,
        "etf_q": {"dates": q_dates, "groups": gseries},
    }
    path = os.path.join(OUT, "charts.json")
    json.dump(payload, open(path, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"  {path} {os.path.getsize(path)/1e6:.2f} MB")


if __name__ == "__main__":
    main()
