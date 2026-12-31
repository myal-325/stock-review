"""盘后复盘网页看板 + 实时大盘。

用法：
  python tools/web_dash.py                # 监听 0.0.0.0:8899，手机同 WiFi 也能看
  python tools/web_dash.py --port 9000
  python tools/web_dash.py --host 127.0.0.1   # 只给本机看

页面：
  /              看板（实时指数 + 市场宽度 + 最新复盘卡 + 历史卡列表）
  /api/live      实时数据（JSON）
  /api/cards     历史卡列表
  /api/card?date=2026-11-27   某天卡的正文

特点：只用标准库；指数 5 秒刷一次，市场宽度 30 秒一次（5224 只 0.7 秒，走 fetch_snap）。
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import socket
import statistics
import requests
import sys
import threading
import time
import urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import fetch_snap  # noqa: E402

INDEX_CODES = "sh000001,sz399001,bj899050,sz399006,sh000688,sh000300"
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}

STATE = {
    "indices": [],
    "breadth": {},
    "etf": None,
    "updated": None,
    "breadth_at": None,
    "err": "",
}
LOCK = threading.Lock()
_CACHE = {"pool": None}


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def fetch_indices():
    url = "https://qt.gtimg.cn/q=" + INDEX_CODES
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=10).read().decode("gbk", "ignore")
    out = []
    for line in raw.split(";"):
        line = line.strip()
        if not line.startswith("v_") or '="' not in line:
            continue
        f = line.split('="', 1)[1].rstrip('"').split("~")
        if len(f) < 38:
            continue
        try:
            out.append({
                "name": f[1], "code": f[2], "price": float(f[3]), "pre": float(f[4]),
                "chg": float(f[32]), "amount_yi": round(float(f[37]) / 1e4, 1),
            })
        except ValueError:
            continue
    return out


_PREV = {}


def _prev_amount(today):
    """上一个有快照的交易日：返回 (日期, 成交额亿元)。"""
    if today in _PREV:
        return _PREV[today]
    files = sorted(glob.glob(os.path.join(ROOT, "data", "snap", "*.json")))
    days = [os.path.basename(f)[:10] for f in files]
    # 以「当前数据日」为基准：盘后/次日凌晨时 today 可能已跨日，
    # 若最新快照日早于 today，就把它当作当前日，再取它之前的一天
    cur = max([d for d in days if d <= today], default=today)
    prev = [f for f, d in zip(files, days) if d < cur]
    _PREV.setdefault("_cur", {})[today] = cur
    if not prev:
        _PREV[today] = (None, None)
        return _PREV[today]
    path = prev[-1]
    day = os.path.basename(path)[:10]
    try:
        rows = json.load(open(path, encoding="utf-8")).get("rows", {})
        amt = round(sum((v or {}).get("amount_wan") or 0 for v in rows.values()) / 1e4, 0)
    except Exception:
        amt = None
    _PREV[today] = (day, amt)
    return _PREV[today]


def _latest_snap_date():
    import os, glob
    fs = sorted(glob.glob(os.path.join(os.path.dirname(HERE), "data", "snap", "*.json")))
    return os.path.basename(fs[-1])[:-5] if fs else None


def market_breadth():
    if _CACHE["pool"] is None:
        _CACHE["pool"] = [p["code"] for p in fetch_snap.load_pool()]
    codes = _CACHE["pool"]
    snap = fetch_snap.grab(codes)
    if not snap:
        return {}
    chgs, up, down, flat = [], 0, 0, 0
    lu = ld = br = 0
    for v in snap.values():
        c = v["chg_pct"]
        chgs.append(c)
        if c > 0:
            up += 1
        elif c < 0:
            down += 1
        else:
            flat += 1
        zt, dt, hi, close = v.get("up_limit"), v.get("down_limit"), v.get("high"), v["close"]
        if zt and close >= zt - 0.001:
            lu += 1
        elif dt and close <= dt + 0.001:
            ld += 1
        if zt and hi and hi >= zt - 0.001 and close < zt - 0.001:
            br += 1
    amount = round(sum(v.get("amount_wan") or 0 for v in snap.values()) / 1e4, 0)
    # 与日卡同口径：优先用 metrics.compute 的涨停/跌停/炸板（按日缓存，避免每 30 秒重算）
    try:
        _day = _latest_snap_date()
        if _day and _CACHE.get("res_date") != _day:
            import metrics as _m
            _pool = _m.load_pool() if hasattr(_m, "load_pool") else fetch_snap.load_pool()
            _CACHE["res"] = _m.compute(_day, _pool, _m.load_history(), _m.load_snapshots(upto=_day))
            _CACHE["res_date"] = _day
        _r = _CACHE.get("res") or {}
        if _r.get("limit_up") is not None:
            lu, ld = int(_r["limit_up"]), int(_r["limit_down"])
            br = int(_r.get("broken") or br)
    except BaseException as _e:
        print("[breadth] metrics fallback:", repr(_e)[:160])
    prev_day, prev_amt = _prev_amount(time.strftime("%Y-%m-%d"))
    # 若当前数据日本身就是 prev_day（说明跨日），再往前推一天
    if prev_day and prev_day >= time.strftime("%Y-%m-%d"):
        prev_day, prev_amt = None, None
    chg = round((amount / prev_amt - 1) * 100, 1) if prev_amt else None
    return {
        "n": len(chgs), "up": up, "down": down, "flat": flat,
        "median": round(statistics.median(chgs), 2),
        "lu": lu, "ld": ld, "br": br,
        "amount_yi": amount,
        "amount_prev_yi": prev_amt, "amount_prev_date": prev_day, "amount_chg": chg,
        "at": time.strftime("%H:%M:%S"),
    }


def load_etf():
    p = os.path.join(ROOT, "out", "hs300_etf.json")
    if not os.path.exists(p):
        return None
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return None
    if isinstance(d, dict) and "history" in d:
        d = d["history"]
    if isinstance(d, list) and d:
        last = d[-1]
        return {"date": last.get("date"), "aum_yi": round(last.get("aum", 0) / 1e8), "ratio": last.get("ratio")}
    return None


ETF_NAMES_PATH = os.path.join(ROOT, "out", "etf_names.json")
_ETF_NAMES = {}


def etf_names(codes):
    """用腾讯行情补 ETF 名称（一次批量，缓存在 out/etf_names.json）。"""
    global _ETF_NAMES
    if not _ETF_NAMES and os.path.exists(ETF_NAMES_PATH):
        try:
            _ETF_NAMES = json.load(open(ETF_NAMES_PATH, encoding="utf-8"))
        except Exception:
            _ETF_NAMES = {}
    missing = [c for c in codes if c not in _ETF_NAMES]
    if missing:
        q = ",".join(("sh" if c.startswith("5") else "sz") + c for c in missing)
        try:
            raw = requests.get("https://qt.gtimg.cn/q=" + q, timeout=8)
            text = raw.content.decode("gbk", "ignore")
            for line in text.split(";"):
                if "=" not in line:
                    continue
                body = line.split("=", 1)[1].strip().strip('"')
                f = body.split("~")
                if len(f) > 3 and f[2]:
                    _ETF_NAMES[f[2]] = f[1]
            json.dump(_ETF_NAMES, open(ETF_NAMES_PATH, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass
    return _ETF_NAMES


def etf_series():
    """国家队持仓历史：按日期升序，给图表用。"""
    p = os.path.join(ROOT, "out", "hs300_etf.json")
    if not os.path.exists(p):
        return {"dates": [], "total": [], "ratio": [], "groups": {}, "gratio": {}, "etfs": {}, "names": {}}
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception:
        return {"dates": [], "total": [], "ratio": [], "groups": {}, "gratio": {}, "etfs": {}, "names": {}}
    dates = sorted(d)
    total, ratio, groups, etfs, gratio = [], [], {}, {}, {}
    for day in dates:
        v = d[day]
        total.append(round((v.get("aum") or 0) / 1e8, 1))
        ratio.append(round((v.get("ratio") or 0) * 100, 3))
        for gname, gv in (v.get("groups") or {}).items():
            groups.setdefault(gname, []).append(round((gv.get("aum") or 0) / 1e8, 1))
            gratio.setdefault(gname, []).append(round((gv.get("ratio") or 0) * 100, 3))
        for code, amt in (v.get("etfs") or {}).items():
            etfs.setdefault(code, {})
            etfs[code][day] = round((amt or 0) / 1e8, 1)
    # 每个 code 补齐成等长数组（缺的那天用 None）
    rows = {}
    for code, m in etfs.items():
        rows[code] = [m.get(day) for day in dates]
    latest = dates[-1] if dates else None
    codes = sorted(rows, key=lambda c: -(rows[c][-1] or 0)) if dates else []
    return {
        "dates": dates,
        "total": total,
        "ratio": ratio,
        "groups": groups,
        "gratio": gratio,
        "etfs": {c: rows[c] for c in codes},
        "order": codes,
        "names": etf_names(codes) if codes else {},
        "latest": latest,
    }


def poll_indices(stop):
    while not stop.is_set():
        try:
            idx = fetch_indices()
            with LOCK:
                STATE["indices"] = idx
                STATE["updated"] = now()
                STATE["err"] = ""
        except Exception as exc:
            with LOCK:
                STATE["err"] = f"indices: {exc}"
        stop.wait(5)


def poll_breadth(stop):
    while not stop.is_set():
        try:
            b = market_breadth()
            with LOCK:
                STATE["breadth"] = b
                STATE["breadth_at"] = now()
                STATE["etf"] = load_etf()
        except Exception as exc:
            with LOCK:
                STATE["err"] = f"breadth: {exc}"
        # 盘中 30 秒，其余 10 分钟
        hhmm = time.strftime("%H:%M")
        busy = "09:15" <= hhmm <= "15:05"
        stop.wait(30 if busy else 600)


def list_cards():
    items = []
    for p in sorted(glob.glob(os.path.join(ROOT, "out", "daily_*.txt")), reverse=True):
        items.append(os.path.basename(p)[6:-4])
    return items


PAGE = r"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>盘后看板</title>
<style>
:root{
  --bg:#f2f3f5; --panel:#ffffff; --line:#e4e6ea; --line2:#d3d7dd; --card:#ffffff;
  --fg:#15181d; --mut:#646b74; --dim:#838a94; --body:#3a4048;
  --up:#d13a30; --down:#0d8a4f; --gold:#9a6b00; --r:12px;
  --shadow:0 1px 2px rgba(16,24,40,.05),0 1px 3px rgba(16,24,40,.06);
}
*{box-sizing:border-box}
html{overflow-x:hidden;-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--fg);
  font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Hiragino Sans GB","Microsoft YaHei",sans-serif;
  font-feature-settings:"tnum" 1,"lnum" 1;-webkit-font-smoothing:antialiased}
::selection{background:#dbeafe;color:#111}
:focus-visible{outline:2px solid #2563eb;outline-offset:2px}
*{scrollbar-width:thin;scrollbar-color:#c8ccd2 transparent}
*::-webkit-scrollbar{width:10px;height:10px}
*::-webkit-scrollbar-thumb{background:#c8ccd2;border-radius:99px;border:3px solid var(--bg)}
*::-webkit-scrollbar-thumb:hover{background:#aab0b8}
.topbar{position:sticky;top:0;z-index:20;background:rgba(255,255,255,.86);backdrop-filter:saturate(180%) blur(10px);
  border-bottom:1px solid var(--line)}
.topbar .inner{max-width:1480px;margin:0 auto;padding:12px 20px;display:flex;align-items:center;gap:16px}
.brand{display:flex;align-items:baseline;gap:12px;min-width:0}
.brand h1{margin:0;font-size:16.5px;font-weight:650;letter-spacing:-.01em}
.hd-sub{display:flex;align-items:center;gap:10px;color:var(--mut);font-size:12px;white-space:nowrap}
.topright{margin-left:auto;display:flex;align-items:center;gap:10px}
.chip{display:inline-flex;align-items:center;gap:7px;height:30px;padding:0 12px;border-radius:999px;
  background:#fff;border:1px solid var(--line);font-size:12.5px;font-weight:600;color:var(--fg);
  box-shadow:var(--shadow);font-variant-numeric:tabular-nums}
.chip.state{color:#8a5a00;background:#fff8e6;border-color:#f0dfae}
.wb{max-width:1480px;margin:0 auto;padding:16px 20px 60px;display:grid;grid-template-columns:minmax(0,1fr) 300px;gap:14px;align-items:start}
.col{display:flex;flex-direction:column;gap:14px;min-width:0}
.rail{display:flex;flex-direction:column;gap:14px;position:sticky;top:66px}
.card{overflow:visible;background:var(--panel);border:1px solid var(--line);border-radius:var(--r);box-shadow:var(--shadow)}
.railcard{padding:14px 16px}
.rt{font-size:12px;color:var(--mut);margin-bottom:8px}
.selwrap{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--mut)}
select#sel{appearance:none;background:#fff;border:1px solid var(--line);border-radius:9px;color:var(--fg);
  font:inherit;font-size:13px;font-weight:600;padding:7px 30px 7px 11px;width:100%;
  background-image:url("data:image/svg+xml;charset=utf8,%3Csvg xmlns='http://www.w3.org/2000/svg' width='10' height='6'%3E%3Cpath d='M1 1l4 4 4-4' stroke='%23646b74' stroke-width='1.4' fill='none'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:right 11px center}
.rhint{margin-top:10px;font-size:11.5px;color:var(--dim);line-height:1.5}
@media(max-width:1180px){.wb{grid-template-columns:minmax(0,1fr)}.rail{position:static;flex-direction:row;flex-wrap:wrap}.railcard{flex:1 1 220px}.chead{flex-wrap:wrap;gap:6px}.cctl{flex-wrap:wrap;gap:6px}.elegend{flex-wrap:wrap;height:auto;white-space:normal}.two{grid-template-columns:minmax(0,1fr)}}

.hd{display:flex;align-items:flex-end;justify-content:space-between;gap:24px;flex-wrap:wrap;margin-bottom:20px}
.hd h1{margin:0;font-size:21px;font-weight:600;letter-spacing:-.02em}
.hd-sub{display:flex;align-items:center;gap:10px;margin-top:7px;color:var(--mut);font-size:12px}
.phase{display:inline-flex;align-items:center;gap:6px;color:var(--fg);font-weight:500}
.phase i{width:6px;height:6px;border-radius:50%;background:var(--dim);display:inline-block}
.phase.live i{background:var(--down);animation:pulse 2.4s ease-out infinite}
@keyframes pulse{0%{box-shadow:0 0 0 0 rgba(47,211,154,.5)}70%{box-shadow:0 0 0 7px rgba(47,211,154,0)}100%{box-shadow:0 0 0 0 rgba(47,211,154,0)}}
.verdicts{display:flex;gap:26px}
.vk{display:block;font-size:10.5px;letter-spacing:.1em;color:var(--mut)}
.vv{display:block;font-size:15px;font-weight:600;margin-top:3px;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.vv.state{color:var(--gold)}

.strip{display:grid;grid-template-columns:repeat(5,1fr);background:var(--panel);overflow:hidden}
.q{padding:15px 16px 14px;border-left:1px solid var(--line);min-width:0}
.q:first-child{border-left:0}
.q .n{font-size:11px;letter-spacing:.09em;color:var(--mut);white-space:nowrap}
.q .p{font-size:25px;line-height:1.1;font-weight:600;letter-spacing:-.025em;margin-top:8px}
.q .d{display:flex;gap:10px;margin-top:6px;font-size:12px;color:var(--mut);white-space:nowrap}
.q .d .c{font-weight:600;font-variant-numeric:tabular-nums}
.q .d .t{margin-left:auto;color:var(--mut)}
.up{color:var(--up)}.down{color:var(--down)}

.brd{display:grid;grid-template-columns:1.5fr 1fr 1.5fr 1fr;background:var(--panel);overflow:hidden}
.b{padding:15px 16px 14px;border-left:1px solid var(--line);min-width:0}
.b:first-child{border-left:0}
.b .k{font-size:11px;letter-spacing:.09em;color:var(--mut)}
.b .v{font-size:19px;font-weight:600;margin-top:7px;letter-spacing:-.01em;font-variant-numeric:tabular-nums}
.b .v .sep{color:var(--dim);font-weight:400;margin:0 7px}
.b .v .m{color:var(--mut);font-weight:400}
.b .d{display:flex;align-items:baseline;gap:10px;margin-top:6px;font-size:12.5px;font-variant-numeric:tabular-nums}
.b .d .c{font-weight:600}
.b .d .t{color:var(--mut);margin-left:auto}
.etfsec{padding:14px 16px 12px}
.ehead{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.ehead h2{font-size:15px;font-weight:600;letter-spacing:.01em;margin:0}
.econtrols{margin-left:auto;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:7px;overflow:hidden}
.seg button{appearance:none;background:transparent;border:0;color:var(--mut);font:inherit;font-size:12.5px;padding:5px 10px;cursor:pointer}
.seg button+button{border-left:1px solid var(--line)}
.seg button.on{background:#eef2ff;color:#1e3a8a;font-weight:600}
.seg button:hover{color:var(--fg)}
.esel{background:#fff;color:var(--fg);border:1px solid var(--line);border-radius:7px;padding:5px 8px;font:inherit;font-size:12.5px;max-width:230px}
.echart{margin-top:12px}
.echart svg{display:block;width:100%;height:auto}
.esmall{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));margin-top:4px}
.esm{border:1px solid var(--line);border-radius:10px;padding:10px 12px 4px;background:#fbfcfd}
.esmh{display:flex;align-items:baseline;gap:8px;font-size:12px;color:var(--mut)}
.esmh b{color:var(--fg);font-size:14px;font-variant-numeric:tabular-nums}
.esmh .dd{margin-left:auto;font-variant-numeric:tabular-nums}
.esm svg{display:block;width:100%;height:auto}
.egrid{stroke:#eceef1;stroke-width:1}
.etick{fill:var(--dim);font-size:11px;font-variant-numeric:tabular-nums}
.elegend{display:flex;gap:16px;flex-wrap:wrap;margin:2px 0 12px 56px;font-size:12px;color:var(--mut)}
.elegend i{display:inline-block;width:9px;height:2px;border-radius:2px;margin-right:6px;vertical-align:middle}
.elast{font-variant-numeric:tabular-nums;color:var(--fg);font-weight:600}
.watch{display:grid;gap:10px;grid-template-columns:repeat(auto-fit,minmax(288px,1fr));margin:2px 0 4px}
.wcard{border:1px solid var(--line);border-radius:8px;padding:12px 14px 13px;background:var(--panel)}
.wcard header{display:flex;align-items:baseline;gap:8px}
.wcard .wn{font-size:14.5px;font-weight:600}
.wcard .wc{font-size:12px;color:var(--mut);font-variant-numeric:tabular-nums}
.wcard .wm{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.wcard .wt2{font-size:11.5px;color:var(--mut);border:1px solid var(--line);border-radius:4px;padding:1px 6px}
.wcard .wl{margin-top:8px;font-size:13px;line-height:1.65}
.wcard .wk{display:inline-block;min-width:44px;color:var(--dim);font-size:11.5px;margin-right:6px}

.bar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin:22px 0 12px}
.selwrap{display:flex;align-items:center;gap:9px;color:var(--mut);font-size:12px}
select{appearance:none;background:var(--panel);color:var(--fg);border:1px solid var(--line2);border-radius:5px;
  padding:6px 30px 6px 10px;font:inherit;font-size:13px;cursor:pointer;
  background-image:linear-gradient(45deg,transparent 50%,var(--mut) 50%),linear-gradient(135deg,var(--mut) 50%,transparent 50%);
  background-position:calc(100% - 15px) 50%,calc(100% - 10px) 50%;background-size:5px 5px,5px 5px;background-repeat:no-repeat}
select:hover{border-color:rgba(255,255,255,.24)}
.hint{color:var(--mut);font-size:11.5px}

.doc{padding:22px 26px 28px}
.dhead{display:flex;justify-content:space-between;align-items:baseline;gap:16px;
  font-size:11.5px;letter-spacing:.09em;color:var(--mut);padding-bottom:14px;border-bottom:1px solid var(--line);margin-bottom:20px}
.docwrap{display:grid;grid-template-columns:minmax(0,1fr);gap:0}
.main{min-width:0}
.main h2{font-size:15.5px;font-weight:600;letter-spacing:-.01em;margin:30px 0 14px;padding-top:20px;border-top:1px solid var(--line)}
.main h2:first-child{margin-top:0;padding-top:0;border-top:0}
.main p{margin:0 0 9px;color:var(--body);max-width:74ch}
.main p.lead{color:var(--fg);font-size:14.5px;font-weight:500}.main .kv{display:grid;grid-template-columns:104px 96px minmax(0,1fr);gap:0 12px;align-items:baseline;
  margin:0 0 10px;max-width:76ch;font-variant-numeric:tabular-nums}
.main .kv .lab{color:var(--mut);font-size:12.5px;letter-spacing:.02em}
.main .kv .val{font-weight:600;font-size:14.5px}
.main .kv .note{color:var(--dim);font-size:12.5px;line-height:1.55}
@media(max-width:620px){.main .kv{grid-template-columns:1fr;gap:2px}
  .main .kv .note{margin-top:1px}}
.main ul{margin:0 0 4px;padding:0}
.main li{list-style:none;position:relative;padding-left:15px;margin:0 0 8px;color:var(--body);max-width:76ch}
.main li:before{content:"";position:absolute;left:1px;top:.72em;width:4px;height:4px;border-radius:50%;background:var(--dim)}
.main b{font-weight:600;font-variant-numeric:tabular-nums}
.main b.up{color:var(--up)}.main b.down{color:var(--down)}
.empty{color:var(--dim)}

.doc .aside{display:none}
.aside{position:sticky;top:24px;border-left:1px solid var(--line);padding-left:22px}
.aside .at{font-size:10.5px;letter-spacing:.1em;color:var(--mut);margin-bottom:14px}
.arow{margin-bottom:16px}
.arow .ak{font-size:10.5px;letter-spacing:.08em;color:var(--mut)}
.arow .av{font-size:14px;margin-top:3px;font-variant-numeric:tabular-nums;line-height:1.45}

@media(max-width:980px){
  .docwrap{grid-template-columns:minmax(0,1fr)}
  .aside{display:none}
}
@media(max-width:880px){
  .strip{grid-template-columns:repeat(2,1fr)}
  .q{border-left:0;border-top:1px solid var(--line)}
  .q:nth-child(-n+2){border-top:0}
  .q:nth-child(even){border-left:1px solid var(--line)}
  .brd{grid-template-columns:1fr 1fr}
  .b{border-left:0;border-top:1px solid var(--line)}
  .b:nth-child(-n+2){border-top:0}
  .b:nth-child(even){border-left:1px solid var(--line)}
  .doc{padding:20px 18px 26px}
  .hd{gap:14px}
  .q .p{font-size:22px}
  .q:last-child:nth-child(odd){grid-column:span 2}
}
@media(max-width:720px){
  .topbar{position:static}
  .topbar .inner{flex-wrap:wrap;row-gap:6px;padding:10px 14px}
  .brand{flex-basis:100%}
  .topright{margin-left:0;flex-basis:100%}
  .chip{max-width:100%;overflow:hidden;text-overflow:ellipsis}
  .wb{padding:12px 14px 40px;gap:10px}
  .col{gap:10px}
  .q .p{font-size:19px}
  .doc{padding:16px 16px 22px}
  .econtrols{flex-wrap:wrap;gap:6px}
  .seg button{padding:0 8px;font-size:11.5px}
}

.chead{display:flex;align-items:center;gap:10px;justify-content:space-between;flex-wrap:wrap;margin:0 0 8px;min-height:24px}
.chead h2{margin:0;font-size:13px;font-weight:650;letter-spacing:.02em;display:flex;align-items:center;gap:6px;line-height:20px;min-height:20px}
.cctl{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.cnote{font-size:11.5px;color:var(--dim)}
.cwrap{position:relative;margin-top:4px}
.zctl{display:flex;gap:4px}
.zctl button{width:26px;height:24px;border:1px solid var(--line);background:rgba(255,255,255,.92);color:var(--mut);border-radius:6px;font:inherit;font-size:13px;line-height:1;cursor:pointer;display:flex;align-items:center;justify-content:center}
.zctl button:hover{background:#fff;color:var(--fg)}
.elegend{display:flex;gap:14px;flex-wrap:nowrap;overflow:hidden;white-space:nowrap;font-size:12px;color:var(--mut);margin:0 0 4px 4px;height:18px;line-height:18px}
.mkt{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:1px;background:var(--line);border-top:1px solid var(--line);margin-top:10px;border-radius:0 0 var(--r) var(--r);overflow:hidden}
.mt{background:var(--panel);padding:12px 14px 14px;min-width:0}
.mt.wide{grid-column:span 2}
.mt .duo{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.mt .mni{display:flex;align-items:baseline;gap:6px;margin-top:2px}
.mt .mni em{font-style:normal;font-size:11px;color:var(--mut);white-space:nowrap}
.mt .mni b{font-size:23px;font-weight:600;font-variant-numeric:tabular-nums;letter-spacing:-.01em}
.mt .duo .ma{margin-top:2px}
.mt .mk{font-size:12px;color:var(--mut)}
.mt .mv{font-size:24px;font-weight:600;font-variant-numeric:tabular-nums;letter-spacing:-.01em;margin-top:2px}
.mt .mc{font-size:12.5px;margin-top:2px;font-variant-numeric:tabular-nums}
.mt .ma{font-size:11.5px;color:var(--dim);margin-top:2px;font-variant-numeric:tabular-nums}
.mt .mrow{display:flex;align-items:baseline;gap:7px;font-size:14px;font-variant-numeric:tabular-nums;margin-top:6px}
.mt .mrow em{font-style:normal;font-size:11.5px;color:var(--mut);min-width:44px}
.mt .mrow b{font-size:19px;font-weight:600}
.mt .mrow .ma{margin:0;font-size:11px}
.mt .sub{font-size:11px;color:var(--mut);margin-top:4px;font-variant-numeric:tabular-nums}
@media(max-width:900px){
  .mkt{grid-template-columns:repeat(2,minmax(0,1fr))}
  .mt.wide{grid-column:span 2;order:9}
  .wb{grid-template-columns:minmax(0,1fr)}
  .rail{position:static;order:-1;flex-direction:row;flex-wrap:wrap;gap:10px}
  .railcard{flex:1 1 100%}
  .railcard:nth-child(2){display:none}
}
.htot{font-size:13px;font-weight:600;color:var(--gold)}
.cwrap svg{display:block;width:100%;height:auto}
.info{display:inline-grid;place-items:center;width:15px;height:15px;border-radius:50%;border:1px solid var(--line2);
  color:var(--mut);font-size:10px;font-style:normal;cursor:help;position:relative;user-select:none}
.info:after{content:attr(data-tip);position:fixed;left:var(--tippx,-9999px);top:var(--tippy,-9999px);width:var(--tipw,260px);transform:none;
  width:min(250px,calc(100vw - 44px));padding:9px 11px;border-radius:8px;background:#1f2328;color:#fff;font-size:11.5px;line-height:1.55;
  text-align:left;z-index:30;box-shadow:0 8px 24px rgba(0,0,0,.18);opacity:0;pointer-events:none;transition:opacity .12s,transform .12s}
.info:hover:after,.info:focus:after{opacity:1;transform:translateY(0)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:1100px){.two{grid-template-columns:1fr}}
.ilive{display:flex;gap:18px;flex-wrap:wrap;font-variant-numeric:tabular-nums;margin:2px 0 4px}
.ilive .q{display:flex;align-items:baseline;gap:6px;border:0;padding:0}
.ilive .q .k{font-size:11.5px;color:var(--mut)}
.ilive .q .p{font-size:15px;font-weight:600}
.ilive .q .c{font-size:11.5px}
.ctip{position:absolute;pointer-events:none;background:#1f2328;color:#fff;border-radius:8px;padding:6px 9px;
  font-size:11.5px;line-height:1.6;white-space:nowrap;transform:translate(-50%,-112%);opacity:0;transition:opacity .1s;z-index:40;
  font-variant-numeric:tabular-nums}
.ctip.on{opacity:1}
.cxline{stroke:#b9c0c9;stroke-dasharray:3 3;stroke-width:1}
.zdash{stroke:#d9dde3;stroke-dasharray:4 4;stroke-width:1}
.ilive .qi{display:inline-flex;align-items:baseline;gap:6px}
.ilive .qi em{font-style:normal;font-size:11.5px;color:var(--mut)}
.ilive .qi b{font-size:15px;font-weight:600;font-variant-numeric:tabular-nums}
.ilive .qi i{font-style:normal;font-size:11.5px}
@media(max-width:1180px){
  .two{grid-template-columns:minmax(0,1fr)}
  .card{min-width:0}
  .chead{flex-wrap:wrap;gap:6px}
  .chead .cctl{flex-wrap:wrap;gap:6px;min-width:0}
  .chead .seg{flex-wrap:wrap}
  .elegend{flex-wrap:wrap;height:auto;white-space:normal;overflow:visible}
}
.two > .card{padding:14px 16px 12px;display:flex;flex-direction:column}
.two > .card .cwrap{margin-top:auto}
@media(max-width:1180px){
  .mt{padding:10px 12px 12px}
  .mt .mv{font-size:21px}
  .mt .duo .mv{font-size:20px}
  .mt .ma{font-size:10.5px;line-height:1.5}
  .mt .mc{font-size:12px}
}
@media(max-width:900px){
  .main .kv{grid-template-columns:84px minmax(0,1fr)}
  .main .kv .note{grid-column:1/-1}
}
</style></head><body>
<div class="topbar"><div class="inner">
  <div class="brand">
    <h1>盘后看板</h1>
    <div class="hd-sub">
      <span class="phase" id="phase"><i></i><span>—</span></span>
      <span id="stamp">—</span>
    </div>
  </div>
  <div class="topright">
    <span class="chip state" id="vstate">—</span>
  </div>
</div></div>

<div class="wb">
<main class="col">
<section class="card mktsec">
  <div class="chead">
    <h2>今日大盘</h2>
    <div class="cctl"><span class="cnote" id="mktnote">腾讯快照 · 5 秒刷新</span></div>
  </div>
  <div class="mkt" id="mkt"></div>
</section>

<section class="card brd" id="breadth"></section>

<div class="two">
  <section class="card etfsec">
    <div class="chead">
      <h2>国家队持仓 <span class="htot" id="etfTotal">—</span><i class="info" tabindex="0" data-tip="四宽基（沪深300 / 上证50 / 中证500 / 中证1000）场内 ETF 规模合计，单位亿元。规模按基金季报净资产，用对应指数在季内涨跌推算到每日，所以曲线是阶梯 + 日频波动。纵轴是绝对规模（亿元），悬停可看逐点数值。">i</i></h2>
      <div class="cctl">
        <div class="seg" id="eview"><button data-v="groups" class="on">分组</button><button data-v="etf">单只</button></div>
        <select id="ecode" class="esel" hidden></select>
        <div class="seg" id="efreq"><button data-r="daily" class="on">日</button><button data-r="month">月</button><button data-r="quarter">季</button></div>
        <div class="zctl"><button data-z="in" data-k="etf" title="放大">＋</button><button data-z="out" data-k="etf" title="缩小">－</button></div>
      </div>
    </div>
    <div class="cwrap" id="echart"></div>
  </section>

  <section class="card gapsec">
    <div class="chead">
      <h2>护盘裂口<i class="info" tabindex="0" data-tip="沪深300 当日涨跌 % 减去全市场个股涨跌中位数（pp）。为正说明指数被权重股托住、个股更弱；为负说明个股强于指数。数值越大，护盘痕迹越重。">i</i></h2>
      <div class="cctl">
        <div class="seg" id="gfreq"><button data-f="daily" class="on">日</button><button data-f="month">月</button><button data-f="quarter">季</button></div>
        <div class="zctl"><button data-z="in" data-k="gap" title="放大">＋</button><button data-z="out" data-k="gap" title="缩小">－</button></div>
      </div>
    </div>
    <div class="cwrap" id="gapchart"></div>
  </section>
</div>

<article class="card doc" id="card"><div class="empty">加载中…</div></article>
</main>
<aside class="rail">
  <section class="card railcard">
    <div class="rt">复盘日期</div>
    <label class="selwrap" for="sel"><select id="sel"></select></label>
    <div class="rhint" id="hint">腾讯行情快照 · 5 秒刷新</div>
  </section>
  <section class="card railcard" id="railread" hidden></section>
</aside>
</div>
<script>
const NUM="+−-.0-9";
const fmt=(v,s="")=>v==null?"-":(v>0?"+":"")+v+s;
function isLive(){
  const d=new Date(),m=d.getHours()*60+d.getMinutes(),w=d.getDay();
  return w>=1&&w<=5&&((m>=570&&m<=690)||(m>=780&&m<=900));
}
function clock(){
  const d=new Date(),p=document.getElementById('phase');
  p.className='phase'+(isLive()?' live':'');
  p.lastElementChild.textContent=isLive()?'盘中':'盘后';
  document.getElementById('stamp').textContent=
    d.toLocaleDateString('zh-CN',{month:'2-digit',day:'2-digit'})+' '+
    d.toLocaleTimeString('zh-CN',{hour12:false});
}
async function tick(){
  try{
    const d=await (await fetch('/api/live')).json();
    const byCode={}; (d.indices||[]).forEach(i=>byCode[i.code]=i);
    const one=i=>{
      if(!i) return '<div class="mv">—</div>';
      const k=i.chg>=0?'up':'down';
      return '<div class="mv '+k+'">'+i.price.toFixed(2)+'</div>'+
        '<div class="mc '+k+'">'+fmt(i.chg,'%')+'　'+(i.price-i.pre>=0?'+':'')+(i.price-i.pre).toFixed(2)+' 点</div>'+
        '<div class="ma">前值 '+i.pre.toFixed(2)+'　成交 '+i.amount_yi.toFixed(0)+' 亿</div>';
    };
    const mk=(lab,body)=>'<div class="mt"><div class="mk">'+lab+'</div>'+body+'</div>';
    const mini=(lab,i)=>{
      if(!i) return '<div><div class="mni"><em>'+lab+'</em><b>—</b></div></div>';
      const k=i.chg>=0?'up':'down';
      return '<div><div class="mni"><em>'+lab+'</em><b class="'+k+'">'+i.price.toFixed(2)+'</b></div>'+
        '<div class="mc '+k+'">'+fmt(i.chg,'%')+'　'+(i.price-i.pre>=0?'+':'')+(i.price-i.pre).toFixed(2)+' 点</div>'+
        '<div class="ma">前值 '+i.pre.toFixed(2)+'　成交 '+i.amount_yi.toFixed(0)+' 亿</div></div>';
    };
    const cyb=byCode['399006'], kc=byCode['000688'];
    document.getElementById('mkt').innerHTML=[
      mk('上证', one(byCode['000001'])),
      mk('深证', one(byCode['399001'])),
      mk('北证', one(byCode['899050'])),
      '<div class="mt wide"><div class="mk">两创</div><div class="duo">'+mini('创业板指',cyb)+mini('科创50',kc)+'</div></div>',
      mk('沪深300', one(byCode['000300']))
    ].join('');
    const b=d.breadth||{};
    if(b.n){
      const mc=b.median>=0?'up':'down';
      document.getElementById('breadth').innerHTML=
        '<div class="b"><div class="k">涨 / 跌 / 平</div><div class="v"><span class="up">'+b.up+'</span><span class="sep">/</span><span class="down">'+b.down+'</span><span class="sep">/</span><span class="m">'+b.flat+'</span></div></div>'+
        '<div class="b"><div class="k">个股中位</div><div class="v '+mc+'">'+fmt(b.median,'%')+'</div></div>'+
        '<div class="b"><div class="k">涨停 / 跌停 / 炸板</div><div class="v"><span class="up">'+b.lu+'</span><span class="sep">/</span><span class="down">'+b.ld+'</span><span class="sep">/</span><span class="m">'+b.br+'</span></div></div>'+
        '<div class="b"><div class="k">两市成交</div><div class="v">'+b.amount_yi.toFixed(0)+' 亿</div>'+
        (b.amount_prev_yi?('<div class="d"><span class="c '+(b.amount_chg>=0?'up':'down')+'">'+fmt(b.amount_chg,'%')+'</span>'+
          '<span class="t">前日 '+b.amount_prev_yi.toFixed(0)+' 亿</span></div>'):'')+'</div>';
    }
    if(d.err) document.getElementById('hint').textContent='宽度数据异常：'+d.err;
  }catch(e){
    document.getElementById('hint').textContent='连接失败，5 秒后重试';
  }
}
function esc(s){return s.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
// 只有百分比/pp 上色，其余数字保持中性加粗
function inline(s){
  return esc(s).replace(/([+\-−]\d+(?:\.\d+)?\s?(?:%|pp))/g,m=>{
    const neg=/^[−\-]/.test(m);
    return '<b class="'+(neg?'down':'up')+'">'+m+'</b>';
  }).replace(/(\d+(?:\.\d+)?\s?亿)|(\d+\s?家)/g,m=>'<b>'+m+'</b>');
}
function wcard(it){
  const meta=(it.meta||[]).map(m=>'<span class="wt2">'+inline(m)+'</span>').join('');
  const ls=(it.lines||[]).map(([k,v])=>'<div class="wl"><span class="wk">'+k+'</span>'+inline(v)+'</div>').join('');
  const head=(it.name&&it.name!==it.code)
    ? '<span class="wn">'+inline(it.name)+'（'+it.code+'）</span>'
    : '<span class="wn">'+it.code+'</span>';
  return '<article class="wcard"><header>'+head+'</header><div class="wm">'+meta+'</div>'+ls+'</article>';
}
function section(items){
  let h='',body=[],inList=false,watchOpen=false;
  for(const it of items){
    if(it.type==='watch'){
      if(!watchOpen){body.push('<div class="watch">');watchOpen=true;}
      body.push(wcard(it));continue;}
    if(watchOpen){body.push('</div>');watchOpen=false;}
    if(it.type==='h'){h='<h2>'+inline(it.text)+'</h2>';continue;}
    if(it.type==='li'){if(!inList){body.push('<ul>');inList=true;}body.push('<li>'+inline(it.text)+'</li>');continue;}
    if(it.type==='row'){
      if(inList){body.push('</ul>');inList=false;}
      body.push('<div class="kv"><span class="lab">'+inline(it.lab)+'</span><span class="val">'+inline(it.val)+'</span><span class="note">（'+inline(it.note)+'）'+(it.tail?' '+inline(it.tail):'')+'</span></div>');
      continue;}
    if(inList){body.push('</ul>');inList=false;}
    body.push('<p'+(it.text.startsWith('判定')?' class="lead"':'')+'>'+inline(it.text)+'</p>');
  }
  if(inList) body.push('</ul>');
  if(watchOpen) body.push('</div>');
  return h+body.join('');
}
function aside(text){
  const pick=(re)=>{const m=text.match(re);return m?m[1].trim():null;};
  const rows=[
    ['判定', pick(/判定[：:]\s*([^｜|\n]+)/)],
    ['护盘裂口', pick(/护盘裂口\s*([+\-−]?[\d.]+\s?pp)/)],
    ['明日风险', pick(/压力态概率\s*([\d.]+)/)],
    ['最高连板', pick(/最高\s*(\d+)\s*板/)],
    ['晋级率', pick(/晋级率\s*([\d.]+)/)]
  ].filter(r=>r[1]);
  if(!rows.length) return '';
  return '<aside class="aside"><div class="at">关键读数</div>'+
    rows.map(r=>'<div class="arow"><div class="ak">'+r[0]+'</div><div class="av">'+inline(r[1])+'</div></div>').join('')+
    '</aside>';
}
function renderDoc(text){
  const lines=text.split('\n');
  let head='',out=[],sec=[],watchMode=false,skipMode=false;
  for(const raw of lines){
    const line=raw.replace(/\s+$/,'');
    if(!line.trim()) continue;
    let m;
    if((m=line.match(/^【(.+)】/))){head=m[1];continue;}
    if(/^[▍■]/.test(line)){
      if(sec.length){out.push(section(sec));sec=[];}
      const title=line.replace(/^[▍■]\s*/,'');
      watchMode=/观察名单/.test(title);
      skipMode=/^模拟/.test(title);
      if(skipMode) continue;
      sec.push({type:'h',text:title});
      continue;
    }
    if(skipMode) continue;
    if(watchMode){
      const wm=line.match(/^\d+\.\s*(.*?)\s*((?:sh|sz|bj)?\d{6})（(.+)）\s*$/);
      if(wm){const code6=wm[2].slice(-6);
        sec.push({type:'watch',name:(wm[1]||'').trim()||code6,code:code6,meta:wm[3].split('｜'),lines:[]});continue;}
      const wl=line.match(/^\s*(看|只观察)[：:]\s*(.+)$/);
      if(wl&&sec.length&&sec[sec.length-1].type==='watch'){sec[sec.length-1].lines.push([wl[1],wl[2]]);continue;}
    }
    const rm=line.match(/^([\u4e00-\u9fa5A-Za-z]{2,10})\s+([+\-−]?\d[\d.,]*\s?(?:%|pp|亿|倍|板))（([^）]+)）\s*(.*)$/);
    if(rm){sec.push({type:'row',lab:rm[1],val:rm[2],note:rm[3],tail:rm[4]});continue;}
    if(/^[·\-]\s+/.test(line)){sec.push({type:'li',text:line.replace(/^[·\-]\s+/,'')});continue;}
    sec.push({type:'p',text:line});
  }
  if(sec.length) out.push(section(sec));
  document.getElementById('card').innerHTML=
    '<div class="dhead"><span>'+(head||'盘后复盘')+'</span><span>同花顺 / 本地双口径</span></div>'+
    '<div class="docwrap"><div class="main">'+out.join('')+'</div>'+aside(text)+'</div>';
  const rr=document.getElementById('railread'), aa=document.querySelector('#card .aside');
  if(rr){ if(aa&&aa.innerHTML.trim()){ rr.innerHTML=aa.innerHTML; rr.hidden=false; } else { rr.hidden=true; } }
}
async function loadCards(){
  const d=await (await fetch('/api/cards')).json();
  const sel=document.getElementById('sel');
  sel.innerHTML=d.map(x=>'<option>'+x+'</option>').join('');
  if(d.length) showCard(d[0]);
  sel.onchange=()=>showCard(sel.value);
}
async function showCard(date){
  const t=await (await fetch('/api/card?date='+encodeURIComponent(date))).text();
  renderDoc(t);
  const m=t.match(/判定[：:]\s*([^｜|\n]+)/);
  document.getElementById('vstate').textContent=m?m[1].trim():'—';
}
const EC={view:'total',metric:'aum',range:0,freq:'q',code:null,data:null};
function syncSeg(){
  const set=(id,attr,val)=>{const el=document.getElementById(id); if(!el) return;
    el.querySelectorAll('button').forEach(b=>b.classList.toggle('on',b.getAttribute(attr)===String(val)));};
  set('eview','data-v',EC.view); set('emetric','data-m',EC.metric);
  set('erange','data-r',EC.freq==='q'?'q':String(EC.range));
}
(function(){const q=new URLSearchParams(location.search);
  if(q.get('v')) EC.view=q.get('v');
  if(q.get('m')) EC.metric=q.get('m');
  if(q.get('r')) EC.range=q.get('r');
  if(q.get('f')) EC.freq=q.get('f');})();

const PAL=['#2563eb','#e11d48','#0d9488','#7c3aed','#c2410c','#0891b2'];
const DATA={idx:null,gap:null,etf:null};
const VIEW={idx:{a:0,b:0},gap:{a:0,b:0},etf:{a:0,b:0}};
const FQ={gap:'daily',etf:'daily'};
const EV={view:'groups',code:null};

let SPAN_DAYS=0;
function labDate(d,f){
  if(f==='quarter') return d.slice(0,4)+'Q'+(Math.floor((+d.slice(5,7)-1)/3)+1);
  if(f==='month') return d.slice(2,4)+'/'+d.slice(5,7);
  if(SPAN_DAYS>400) return d.slice(2,4)+'/'+d.slice(5,7);
  return d.slice(5);
}
function nice(v,u){
  const a=Math.abs(v);
  let t;
  if(v===0) t='0';
  else if(a>=100) t=Math.round(v).toLocaleString();
  else if(a>=10) t=v.toFixed(1);
  else t=v.toFixed(2);
  return t+(u||'');
}
function setWin(key,n){
  const st=VIEW[key];
  if(!n){st.a=0;st.b=0;return;}
  if(st.b<=st.a||st.b>n-1){st.b=n-1;st.a=Math.max(0,n-5);}
}
function zoom(key,dir,n){
  const st=VIEW[key];let span=st.b-st.a+1;
  const min=Math.min(3,n);
  let next=dir==='in'?Math.max(min,Math.round(span/1.6)):Math.min(n,Math.round(span*1.6));
  const mid=Math.round((st.a+st.b)/2);
  let a=mid-Math.floor(next/2), b=a+next-1;
  if(a<0){a=0;b=next-1;}
  if(b>n-1){b=n-1;a=Math.max(0,b-next+1);}
  st.a=a;st.b=b;
}

/* 通用折线图：5 个时间刻度、5 档纵轴、悬停十字线 + 提示、滚轮缩放 */
function chart(key,boxId,cfg){
  const box=document.getElementById(boxId);
  const dates=cfg.dates||[];
  const n=dates.length;
  if(!n){box.innerHTML='<div class="hint">暂无数据</div>';return;}
  setWin(key,n);
  const st=VIEW[key];
  const a=Math.max(0,Math.min(st.a,n-2)), b=Math.min(n-1,Math.max(st.b,a+1));
  const series=(cfg.series||[]).map(s=>({...s,vals:(s.vals||[]).slice(a,b+1).map(v=>(v==null||isNaN(v))?0:v)}));
  const W=760,H=cfg.h||240,L=64,R=34,T=10,B=28;
  let lo=Infinity,hi=-Infinity;
  series.forEach(s=>s.vals.forEach(v=>{if(v!=null&&!isNaN(v)){if(v<lo)lo=v;if(v>hi)hi=v;}}));
  if(!isFinite(lo)){box.innerHTML='<div class="hint">这一段没有数据</div>';return;}
  if(hi-lo<1e-9){const m=Math.abs(lo)||1;hi+=m*.02;lo-=m*.02;}
  const pad=(hi-lo)*0.10;hi+=pad;lo-=pad;
  if(cfg.zero){if(lo>0)lo=0;if(hi<0)hi=0;}
  const allMin=Math.min(...[].concat(...series.map(s=>s.vals.filter(v=>v!=null))));
  if(allMin>=0&&lo<0) lo=0;
  const nn=b-a+1;
  SPAN_DAYS=Math.round((new Date(dates[b])-new Date(dates[a]))/86400000);
  const X=i=>L+(nn===1?(W-L-R)/2:i*(W-L-R)/(nn-1));
  const Y=v=>T+(hi-v)/(hi-lo)*(H-T-B);
  let g='';
  for(let k=0;k<=4;k++){
    const v=lo+(hi-lo)*k/4, yy=Y(v);
    g+='<line class="egrid" x1="'+L+'" x2="'+(W-R)+'" y1="'+yy.toFixed(1)+'" y2="'+yy.toFixed(1)+'"/>';
    g+='<text class="etick" x="'+(L-8)+'" y="'+(yy+4).toFixed(1)+'" text-anchor="end">'+nice(v,cfg.unit)+'</text>';
  }
  if(cfg.zero){const zy=Y(0);g+='<line class="zdash" x1="'+L+'" x2="'+(W-R)+'" y1="'+zy.toFixed(1)+'" y2="'+zy.toFixed(1)+'"/>';}
  if(cfg.base100&&lo<100&&hi>100){const by=Y(100);g+='<line class="zdash" x1="'+L+'" x2="'+(W-R)+'" y1="'+by.toFixed(1)+'" y2="'+by.toFixed(1)+'"/>';}
  const NT=Math.min(5,nn);
  for(let k=0;k<NT;k++){
    const i=Math.round(a+(b-a)*k/Math.max(1,NT-1));
    const anch=k===0?'start':(k===NT-1?'end':'middle');
    g+='<text class="etick" x="'+X(i-a).toFixed(1)+'" y="'+(H-B+17)+'" text-anchor="'+anch+'">'+labDate(dates[i],cfg.freq)+'</text>';
  }
  const base=Y(cfg.zero?0:lo);
  series.forEach(s=>{
    let d='',first=-1;
    s.vals.forEach((v,i)=>{
      if(v==null||isNaN(v))return;
      if(first<0)first=i;
      d+=(d?'L':'M')+X(i).toFixed(1)+' '+Y(v).toFixed(1);
    });
    if(!d)return;
    if(cfg.fill){
      const lastI=s.vals.length-1;
      let lastV=null;
      for(let i=lastI;i>=0;i--){if(s.vals[i]!=null){lastV=i;break;}}
      if(lastV!=null) d+='L'+X(lastV).toFixed(1)+' '+base.toFixed(1)+'L'+X(first).toFixed(1)+' '+base.toFixed(1)+'Z';
      g+='<path d="'+d+'" fill="'+s.color+'" opacity="0.10" stroke="none"/>';
      d='';first=-1;
      s.vals.forEach((v,i)=>{if(v==null||isNaN(v))return;if(first<0)first=i;d+=(d?'L':'M')+X(i).toFixed(1)+' '+Y(v).toFixed(1);});
    }
    g+='<path d="'+d+'" fill="none" stroke="'+s.color+'" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"/>';
    const li=series[0].vals.length-1;
    let lastIdx=-1;for(let i=s.vals.length-1;i>=0;i--){if(s.vals[i]!=null){lastIdx=i;break;}}
    if(lastIdx>=0) g+='<circle cx="'+X(lastIdx).toFixed(1)+'" cy="'+Y(s.vals[lastIdx]).toFixed(1)+'" r="2.8" fill="'+s.color+'"/>';
  });
  g+='<line class="cxline" x1="0" x2="0" y1="'+T+'" y2="'+(H-B)+'" style="display:none"/>';
  let legend='';
  if(series.length>1){
    legend='<div class="elegend">'+series.map(s=>{
      let li=-1;for(let i=s.vals.length-1;i>=0;i--){if(s.vals[i]!=null){li=i;break;}}
      if(li<0) return '';
      const v=s.vals[li];
      const txt=fmt(v,'%');
      return '<span><i style="background:'+s.color+'"></i>'+s.name+' <b>'+txt+'</b></span>';
    }).join('')+'</div>';
  }
  box.innerHTML=legend+'<svg viewBox="0 0 '+W+' '+H+'" role="img">'+g+
    '<rect id="hit_'+key+'" x="'+L+'" y="'+T+'" width="'+(W-L-R)+'" height="'+(H-T-B)+'" fill="transparent"/></svg>'+
    '<div class="ctip" id="tip_'+key+'"></div>';
  /* 悬停 */
  const svg=box.querySelector('svg'), tip=document.getElementById('tip_'+key),
        cx=svg.querySelector('.cxline'), hit=document.getElementById('hit_'+key);
  function move(ev){
    const r=svg.getBoundingClientRect();
    const px=(ev.clientX-r.left)/r.width*W;
    let i=Math.round((px-L)/((W-L-R)/Math.max(1,nn-1)));
    i=Math.max(0,Math.min(nn-1,i));
    const xi=X(i);
    cx.setAttribute('x1',xi);cx.setAttribute('x2',xi);cx.style.display='';
    const di=a+i;
    let rows='<b>'+dates[di]+'</b>';
    series.forEach(s=>{
      const v=s.vals[i];
      const rv=(s.raw&&s.raw[a+i]!=null)?s.raw[a+i]:null;
      const txt=v==null?'—':(rv!=null?nice(rv,cfg.rawUnit||'亿')+' · '+v.toFixed(1)+'%':nice(v,cfg.unit));
      rows+='<div style="margin-top:2px"><i style="display:inline-block;width:7px;height:7px;border-radius:2px;background:'+s.color+';margin-right:6px"></i>'+
        s.name+' '+txt+'</div>';
    });
    tip.innerHTML=rows;tip.classList.add('on');
    const leftPct=Math.max(8,Math.min(92,(xi/W)*100));
    tip.style.left=leftPct+'%';
    tip.style.top='8px';
    tip.style.transform='translate(-50%,0)';
  }

  hit.addEventListener('mousemove',move);
  hit.addEventListener('mouseleave',()=>{tip.classList.remove('on');cx.style.display='none';});
  /* 滚轮缩放：监听只绑一次（box 复用，重复 addEventListener 会累积→卡死），
     并用 requestAnimationFrame 合并同帧内的多次 wheel，避免触控板连发把主线程打满 */
  box._cfg=cfg; box._chartKey=key; (VIEW[key]=VIEW[key]||{}).n=n;
  if(!box._wheelBound){
    box._wheelBound=true;
    box.addEventListener('wheel',e=>{
      const c=box._cfg; if(!c) return;
      const nn2=(c.dates||[]).length;
      if(nn2<4) return;
      if(Math.abs(e.deltaY)<1) return;
      const st=VIEW[box._chartKey]||{};
      const span=(st.b-st.a)+1;
      const dir=e.deltaY<0?'in':'out';
      if(dir==='in'&&span<=3) return;
      if(dir==='out'&&span>=nn2) return;
      e.preventDefault();
      zoom(box._chartKey,dir,nn2);
      if(box._raf) cancelAnimationFrame(box._raf);
      box._raf=requestAnimationFrame(()=>{box._raf=0;drawChartByKey(box._chartKey);});
    },{passive:false});
  }
  return {a,b};
}

function idxCfg(){
  const d=DATA.idx; if(!d) return null;
  const {a,b}=VIEW.idx;
  const a0=Math.max(0,a||0), b0=Math.min(d.dates.length-1,(b==null?d.dates.length-1:b));
  const want=['沪深300','上证50','中证500','中证1000'];
  const series=d.series.filter(s=>want.includes(s.name)).map((s,i)=>{
    let base=null;
    for(let k=a0;k<=b0;k++){if(s.vals[k]!=null){base=s.vals[k];break;}}
    if(!base) base=1;
    return {name:s.name,color:PAL[i%PAL.length],raw:s.vals,
            vals:s.vals.map(v=>v==null?null:+((v/base-1)*100).toFixed(2))};
  });
  return {dates:d.dates,series:series,freq:'daily',unit:'%',zero:true,h:230,rawUnit:'点'};
}

function gapData(){
  const f=FQ.gap, d=DATA.gap; if(!d) return null;
  const src=d[f]||d.daily;
  return {dates:src.dates,series:[{name:'护盘裂口',color:'#c2410c',vals:src.vals}],freq:f,unit:'pp',zero:true,fill:true,h:230};
}
function drawGap(){const c=gapData();if(c)chart('gap','gapchart',c);}

function etfData(){
  const d=DATA.etf; if(!d) return null;
  const f=FQ.etf;
  const src=(f==='daily')&&EV.view==='etf'?null:d[f];
  if(!src){return null;}
  if(EV.view==='etf'){
    const vals=(src.etfs||{})[EV.code]||[];
    const nm=(src.names&&src.names[EV.code])||EV.code;
    const {a,b}=VIEW.etf; const a0=Math.max(0,a||0), b0=Math.min(src.dates.length-1,(b==null?src.dates.length-1:b));
    let base=null; for(let k=a0;k<=b0;k++){if(vals[k]!=null){base=vals[k];break;}}
    if(!base) base=1;
    return {dates:src.dates,series:[{name:nm,color:'#2563eb',raw:vals,vals:vals.map(v=>v==null?null:+((v/base-1)*100).toFixed(2))}],freq:f,unit:'%',zero:true,fill:true,h:230,rawUnit:'亿'};
  }
  const groups=src.groups||[];
  const {a,b}=VIEW.etf;
  const a0=Math.max(0,a||0), b0=Math.min(src.dates.length-1,(b==null?src.dates.length-1:b));
  const series=groups.map((g,i)=>{
    let base=null;
    for(let k=a0;k<=b0;k++){if(g.vals[k]!=null){base=g.vals[k];break;}}
    if(!base) base=1;
    return {name:g.name,color:PAL[i%PAL.length],raw:g.vals,
            vals:g.vals.map(v=>v==null?null:+((v/base-1)*100).toFixed(2))};
  });
  return {dates:src.dates,series:series,freq:f,unit:'%',zero:true,h:230,rawUnit:'亿'};
}
function etfTotal(){
  const el=document.getElementById('etfTotal'); if(!el) return;
  const d=DATA.etf; if(!d||!d.daily){el.textContent='—';return;}
  const gs=d.daily.groups||[];
  let sum=0,ok=false;
  gs.forEach(g=>{for(let i=g.vals.length-1;i>=0;i--){if(g.vals[i]!=null){sum+=g.vals[i];ok=true;break;}}});
  el.textContent=ok?(Math.round(sum).toLocaleString()+' 亿'):'—';
}
function drawEtf(){
  const c=etfData();
  const box=document.getElementById('echart');
  if(!c){box.innerHTML='<div class="hint">日频只有分组口径；「单只」请切到月 / 季</div>';return;}
  chart('etf','echart',c);
  const sel=document.getElementById('ecode');
  const src=DATA.etf&&DATA.etf[FQ.etf];
  if(src&&src.etfs){
    const order=(src.order||Object.keys(src.etfs));
    if(!EV.code&&order.length)EV.code=order[0];
    sel.innerHTML=order.map(c2=>{const nm=(src.names&&src.names[c2])||'';
      return '<option value="'+c2+'"'+(c2===EV.code?' selected':'')+'>'+(nm?nm+' ':'')+c2+'</option>';}).join('');
  }
  sel.hidden=EV.view!=='etf';
}

async function loadCharts(){
  try{
    const d=await (await fetch('/api/charts')).json();
    DATA.idx=d.idx;DATA.gap=d.gap;DATA.etf=d.etf;
    const n=d.idx.dates.length;
    VIEW.idx.a=0;VIEW.idx.b=n-1;
    const gn=(d.gap.daily||{}).dates.length||0;VIEW.gap.a=Math.max(0,gn-5);VIEW.gap.b=gn-1;
    const en=((d.etf.daily||{}).dates||[]).length||0;VIEW.etf.a=Math.max(0,en-5);VIEW.etf.b=en-1;
    try{drawIdx()}catch(e){console.warn('idx',e)}
    try{drawGap()}catch(e){console.warn('gap',e)}
    try{drawEtf()}catch(e){console.warn('etf',e)}
    try{etfTotal()}catch(e){}
  }catch(e){console.warn(e);}
}
function zoomBinding(id,key,redraw){
  document.getElementById(id).addEventListener('click',e=>{
    const b=e.target.closest('button');if(!b)return;
    [...e.currentTarget.children].forEach(x=>x.classList.toggle('on',x===b));
    const n=key==='idx'?DATA.idx.dates.length:(key==='gap'?DATA.gap[FQ.gap].dates.length:((DATA.etf[FQ.etf]||{}).dates||[]).length);
    zoom(key,b.dataset.z,n);redraw();
    if(b.dataset.z!=='all')[...e.currentTarget.children].forEach(x=>x.classList.remove('on'));
  });
}
function drawIdx(){
  const c=idxCfg(); if(!c){document.getElementById('ichart').innerHTML='';return;}
  chart('idx','ichart',c);
  const nt=document.getElementById('idxnote'); if(nt) nt.textContent='近 5 年 · 累计涨跌 %';
}

document.addEventListener('click', function(e){
  var b = e.target.closest && e.target.closest('[data-z][data-k]');
  if(!b) return;
  e.preventDefault();
  var k = b.dataset.k, st = VIEW[k] || {};
  var n = st.n || 0;
  if(!n) return;
  zoom(k, b.dataset.z, n);
  drawChartByKey(k);
});
function drawChartByKey(key){
  if(key==='idx') drawIdx();
  else if(key==='gap') drawGap();
  else if(key==='etf') drawEtf();
}
document.getElementById('gfreq').addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  [...e.currentTarget.children].forEach(x=>x.classList.toggle('on',x===b));
  FQ.gap=b.dataset.f;const n=DATA.gap[FQ.gap].dates.length;VIEW.gap.a=Math.max(0,n-5);VIEW.gap.b=n-1;drawGap();
});
document.getElementById('efreq').addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  [...e.currentTarget.children].forEach(x=>x.classList.toggle('on',x===b));
  FQ.etf=b.dataset.r;
  const src=DATA.etf[FQ.etf]||{};const n=(src.dates||[]).length;
  VIEW.etf.a=Math.max(0,n-5);VIEW.etf.b=n-1;drawEtf();
});
document.getElementById('eview').addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b)return;
  [...e.currentTarget.children].forEach(x=>x.classList.toggle('on',x===b));
  EV.view=b.dataset.v;drawEtf();
});
document.getElementById('ecode').addEventListener('change',e=>{EV.code=e.target.value;drawEtf();});
clock(); loadCards(); tick(); loadCharts();
setInterval(tick,5000); setInterval(clock,1000);


(function(){
  function place(el){
    var r = el.getBoundingClientRect();
    var w = Math.min(260, window.innerWidth - 32);
    var cx = r.left + r.width / 2;
    var left = Math.max(12, Math.min(cx - w / 2, window.innerWidth - 12 - w));
    el.style.setProperty('--tipw', w + 'px');
    el.style.setProperty('--tippx', left + 'px');
    el.style.setProperty('--tippy', (r.bottom + 8) + 'px');
  }
  var handler = function(e){ var t = e.target; var el = t && t.closest ? t.closest('.info') : null; if(el) place(el); };
  ['pointerenter','focusin','touchstart','click'].forEach(function(ev){
    document.addEventListener(ev, handler, true);
  });
  window.addEventListener('resize', function(){ var el=document.querySelector('.info:hover'); if(el) place(el); });
})();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="text/plain; charset=utf-8"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/api/live":
            with LOCK:
                d = dict(STATE)
            return self._send(200, json.dumps(d, ensure_ascii=False), "application/json; charset=utf-8")
        if u.path == "/api/etf":
            q = parse_qs(u.query)
            if (q.get("freq") or [""])[0] == "q":
                try:
                    import etf_history
                    payload = etf_history.series()
                except Exception as e:  # 拉不到就退回日频
                    payload = {"error": str(e), **etf_series()}
            else:
                payload = etf_series()
            return self._send(200, json.dumps(payload, ensure_ascii=False),
                              "application/json; charset=utf-8")
        if u.path == "/api/charts":
            fp = os.path.join(ROOT, "out", "charts.json")
            if not os.path.exists(fp):
                return self._send(404, "charts.json missing")
            with open(fp, encoding="utf-8") as f:
                return self._send(200, f.read(), "application/json; charset=utf-8")
        if u.path == "/api/cards":
            return self._send(200, json.dumps(list_cards()), "application/json; charset=utf-8")
        if u.path == "/api/card":
            date = (parse_qs(u.query).get("date") or [""])[0]
            if not date.replace("-", "").isdigit():
                return self._send(400, "bad date")
            p = os.path.join(ROOT, "out", f"daily_{date}.txt")
            if not os.path.exists(p):
                return self._send(404, "not found")
            return self._send(200, open(p, encoding="utf-8").read(), "text/plain; charset=utf-8")
        self._send(404, "not found")


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8899)
    a = ap.parse_args()

    stop = threading.Event()
    threading.Thread(target=poll_indices, args=(stop,), daemon=True).start()
    threading.Thread(target=poll_breadth, args=(stop,), daemon=True).start()

    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    print(f"[dash] 本机   http://127.0.0.1:{a.port}/")
    if a.host == "0.0.0.0":
        print(f"[dash] 局域网 http://{lan_ip()}:{a.port}/")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        stop.set()
        srv.shutdown()


if __name__ == "__main__":
    main()
