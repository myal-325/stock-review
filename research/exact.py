"""精确涨跌停判定（按交易所真实限价，而不是百分比阈值）。

百分比阈值口径会把「跌 9.4% 但没封板」算成跌停（11-13 高估 26 只），
所以统一改成：收盘价 == 涨停价/跌停价（相对误差 0.1% 容差，吃掉两位小数舍入）。
历史日没有交易所限价，用 board_pct 反推（ST 5% / 创业科创 20% / 北交所 30% / 其他 10%）。
"""
from __future__ import annotations

TOL = 0.001


def board_pct(code: str, name: str) -> float:
    """按板块返回涨停幅度。code 可能是 `sz.300750`，也可能是无点的 `sz300750`。"""
    if name and "ST" in name:
        return 0.05
    c = str(code).replace(".", "").lower()      # sz.300750 -> sz300750
    if c.startswith("sz30") or c.startswith("sh68"):
        return 0.20
    if c.startswith("bj") or c.startswith("sz43") or c.startswith("sz8"):
        return 0.30
    return 0.10


def limit_prices(preclose: float, pct: float):
    up = round(preclose * (1 + pct) + 1e-9, 2)
    dn = round(preclose * (1 - pct) + 1e-9, 2)
    return up, dn


def classify(code, name, close, high, preclose, snap=None):
    """返回 (limit_up, limit_down, break_up)。有交易所限价就用限价。"""
    if snap and snap.get("up_limit") and snap.get("down_limit"):
        up, dn = snap["up_limit"], snap["down_limit"]
    else:
        if not preclose or preclose <= 0:
            return False, False, False
        up, dn = limit_prices(preclose, board_pct(code, name))
    lu = up > 0 and close / up - 1 >= -TOL
    ld = dn > 0 and close / dn - 1 <= TOL
    br = (not lu) and up > 0 and high and high / up - 1 >= -TOL
    return lu, ld, br


def streak(series, date, code, name, snaps, limit=30):
    """从 date 往前数连续封板天数（含 date）。"""
    n = 0
    for bar in reversed(series):
        if bar[0] > date:
            continue
        lu, _, _ = classify(code, name, bar[4], bar[2], bar[5], snaps.get(bar[0], {}).get(code))
        if lu:
            n += 1
            if n >= limit:
                break
        else:
            break
    return n
