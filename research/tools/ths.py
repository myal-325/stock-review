#!/usr/bin/env python3
"""同花顺官方数据 API（fuyao）薄封装 + 本地缓存。

用途：把「涨停池 / 跌停池 / 炸板池 / 连板天梯 / 龙虎榜」拉成结构化 JSON，
缓存到 data/ths/<date>.json，供 metrics.py / daily.py / lhb_watch.py 复用。

CLI:
  python tools/ths.py pools 2026-11-20          # 三个池子 + 连板天梯
  python tools/ths.py lhb 2026-11-20            # 龙虎榜（含游资/机构净额分解）
  python tools/ths.py diff 2026-11-20           # 与我本地口径对比炸板/跌停差异
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent.parent
CACHE = HERE / "data" / "ths"
_FUYAO_CANDIDATES = [
    os.environ.get("FUYAO_PY", ""),
    str(HERE / "vendor" / "fuyao" / "scripts" / "fuyao.py"),
    r"D:\exe\finapi\Financial-API-main\python\toolkit\fuyao\scripts\fuyao.py",
]
FUYAO_PY = pathlib.Path(next(p for p in _FUYAO_CANDIDATES if p and pathlib.Path(p).exists()))
PY = sys.executable


def _key() -> str:
    k = os.environ.get("HITHINK_FINANCE_API_KEY") or os.environ.get("FUYAO_API_KEY")
    if k:
        return k
    p = pathlib.Path.home() / ".fuyao_key"
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    raise SystemExit("no fuyao api key")


def _run(cap: str, *args: str) -> dict:
    env = dict(os.environ, HITHINK_FINANCE_API_KEY=_key(), PYTHONIOENCODING="utf-8")
    cmd = [PY, str(FUYAO_PY), "--compact", cap, *args]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    out = (p.stdout or "").strip()
    if not out:
        raise SystemExit(f"fuyao {cap} empty; stderr={(p.stderr or '')[:300]}")
    return json.loads(out)


def _date_ms(date: str) -> str:
    import datetime as dt

    d = dt.datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=dt.timezone(dt.timedelta(hours=8)))
    return str(int(d.timestamp() * 1000))


def pools(date: str) -> dict:
    ms = _date_ms(date)
    out: dict = {"date": date}
    for cap, key in (("limit-up-pool", "limit_up"), ("limit-down-pool", "limit_down"), ("limit-break-pool", "broken")):
        try:
            d = _run(cap, "--date-ms", ms, "--size", "200")
            items = d.get("item") or []
            out[key] = {
                "total": (d.get("pagination") or {}).get("total", len(items)),
                "items": [
                    {
                        "code": it.get("thscode"),
                        "name": it.get("name"),
                        "chg": it.get("price_change_ratio_pct"),
                        "last": it.get("last_price"),
                        "reason": it.get("limit_up_reason"),
                        "board": it.get("continue_day_cnt"),
                        "board_txt": it.get("continue_day_text"),
                        "open_times": it.get("open_times"),
                        "first_time": it.get("first_limit_time") or it.get("first_seal_time") or it.get("limit_up_time"),
                        "seal_money": it.get("seal_money"),
                    }
                    for it in items
                ],
            }
        except SystemExit as e:
            out[key] = {"total": None, "error": str(e), "items": []}
    try:
        out["ladder"] = _run("limit-up-ladder")
    except SystemExit as e:
        out["ladder"] = {"error": str(e)}
    return out


def lhb(date: str) -> dict:
    out: dict = {"date": date}
    for bt in ("all", "org", "hot_money"):
        try:
            out[bt] = _run("dragon-tiger-list", "--date", date, "--board-type", bt)
        except SystemExit as e:
            out[bt] = {"error": str(e)}
    return out


def cached(date: str, kind: str = "pools", refresh: bool = False) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / f"{kind}_{date}.json"
    if p.exists() and not refresh:
        return json.loads(p.read_text(encoding="utf-8"))
    d = pools(date) if kind == "pools" else lhb(date)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return d


def diff(date: str) -> dict:
    """同花顺炸板/跌停 vs 本地 metrics 口径的差异明细。"""
    th = cached(date, "pools")
    met = HERE / "out" / f"metrics_{date}.json"
    loc = json.loads(met.read_text(encoding="utf-8")) if met.exists() else {}
    th_break = {i["code"] for i in th.get("broken", {}).get("items", []) if i.get("code")}
    th_ld = {i["code"] for i in th.get("limit_down", {}).get("items", []) if i.get("code")}
    my_break = set(loc.get("broken") or [])
    my_ld = set(loc.get("limit_down") or [])
    return {
        "date": date,
        "break": {
            "ths": len(th_break),
            "local": len(my_break),
            "both": len(th_break & my_break),
            "only_local": sorted(my_break - th_break)[:20],
            "only_ths": sorted(th_break - my_break)[:20],
        },
        "limit_down": {
            "ths": len(th_ld),
            "local": len(my_ld),
            "both": len(th_ld & my_ld),
            "only_local": sorted(my_ld - th_ld)[:20],
            "only_ths": sorted(th_ld - my_ld)[:20],
        },
    }


def main() -> None:
    if len(sys.argv) < 3:
        print(__doc__)
        return
    cmd, date = sys.argv[1], sys.argv[2]
    if cmd == "pools":
        d = cached(date, "pools", refresh=True)
        print(json.dumps({k: (v.get("total") if isinstance(v, dict) else None) for k, v in d.items() if k != "ladder"},
                         ensure_ascii=False))
    elif cmd == "lhb":
        d = cached(date, "lhb", refresh=True)
        print(json.dumps({bt: d[bt].get("stock_count") if isinstance(d.get(bt), dict) else None
                          for bt in ("all", "org", "hot_money")}, ensure_ascii=False))
    elif cmd == "diff":
        print(json.dumps(diff(date), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
