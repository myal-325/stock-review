"""判断今天是否为 A 股交易日：以上证指数最新行情的时间戳为准（节假日时间戳会停在上一个交易日）。"""
from __future__ import annotations
import datetime as dt
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}


def _stamp() -> str:
    url = "https://qt.gtimg.cn/q=sh000001"
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15).read().decode("gbk", "replace")
    f = raw.split("=", 1)[1].strip('"').split("~")
    s = f[30] if len(f) > 30 else ""
    return "".join(ch for ch in s if ch.isdigit())


def check(stamp: str | None = None, today: dt.date | None = None) -> tuple[bool, str]:
    """stamp 形如 20261203150000；返回 (是否交易日, 最新行情时间)。"""
    today = today or dt.date.today()
    if stamp is None:
        try:
            stamp = _stamp()
        except Exception as e:
            return False, f"取行情失败：{e}"
    if len(stamp) < 12:
        return False, "行情时间戳异常"
    d, t = stamp[:8], stamp[8:12]
    show = f"{d[:4]}-{d[4:6]}-{d[6:]} {t[:2]}:{t[2:]}"
    if today.weekday() >= 5:
        return False, show
    if d != today.strftime("%Y%m%d"):
        return False, show
    if t < "0915":
        return False, show
    return True, show


def is_trading() -> tuple[bool, str]:
    return check()


if __name__ == "__main__":
    ok, info = is_trading()
    print(("交易日" if ok else "非交易日") + f"（最新行情 {info}）")
    raise SystemExit(0 if ok else 1)
