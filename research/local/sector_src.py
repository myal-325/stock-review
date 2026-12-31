"""板块涨跌数据源：东财（含主力净额）优先，失败自动退到新浪（无主力字段）。"""
from __future__ import annotations
import json
import time
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
      "Referer": "https://quote.eastmoney.com/center/boardlist.html"}
EM = ("https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz={pz}&po={po}&np=1"
      "&fltt=2&invt=2&fid=f3&fs={fs}&fields=f3,f12,f14,f62,f104,f105,f128")
SINA = {
    "hy": "http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php",
    "gn": "http://vip.stock.finance.sina.com.cn/q/view/newFLJK.php?param=class",
}
FS = {"hy": "m:90+t:2", "gn": "m:90+t:3"}


def _em(kind: str, po: int, pz: int = 12) -> list[dict]:
    url = EM.format(pz=pz, po=po, fs=FS[kind])
    for i in range(2):
        try:
            d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15)
                           .read().decode("utf-8", "replace"))["data"]
            rows = []
            for x in d.get("diff") or []:
                if not isinstance(x.get("f3"), (int, float)):
                    continue
                rows.append({"name": x.get("f14"), "pct": x["f3"],
                             "mf": (x.get("f62") or 0) / 1e8,
                             "lead": x.get("f128") or "-", "up": x.get("f104"), "dn": x.get("f105"),
                             "src": "东财"})
            if rows:
                return rows
        except Exception:
            time.sleep(1.0)
    raise RuntimeError("东财板块接口不可用")


def _sina(kind: str) -> list[dict]:
    raw = urllib.request.urlopen(urllib.request.Request(SINA[kind], headers=UA), timeout=15).read().decode("gbk", "replace")
    body = raw[raw.index("{"): raw.rindex("}") + 1]
    data = json.loads(body)
    rows = []
    for v in data.values():
        p = v.split(",")
        if len(p) < 6:
            continue
        try:
            rows.append({"name": p[1], "pct": float(p[5]), "mf": None,
                         "lead": p[12] if len(p) > 12 else "-",
                         "up": None, "dn": None, "src": "新浪"})
        except Exception:
            continue
    return rows


def ranking(kind: str) -> tuple[list[dict], list[dict], str]:
    """返回 (涨幅前 12, 跌幅前 6, 数据源名)。"""
    try:
        return _em(kind, 1), _em(kind, 0), "东财"
    except Exception:
        rows = _sina(kind)
        rows.sort(key=lambda x: -x["pct"])
        return rows[:12], rows[-6:], "新浪"


if __name__ == "__main__":
    for k in ("hy", "gn"):
        top, bot, src = ranking(k)
        print(f"== {k} 源={src} 共 {len(top)}+{len(bot)} ==")
        for x in top[:5]:
            print(f"  {x['name']}{x['pct']:+.2f}% 领涨 {x['lead']}")
        for x in bot[:3]:
            print(f"  {x['name']}{x['pct']:+.2f}%")
