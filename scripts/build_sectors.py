# -*- coding: utf-8 -*-
"""抓新浪行业板块（49 个）当日涨跌，输出 data/sectors.json 供看板「板块涨跌榜」使用。

口径说明：新浪 S_Finance_bankuai_sinaindustry 为**最新收盘日**的行业平均涨跌幅
（字段: 代码,名称,家数,均价,均涨跌额,涨跌幅%,成交量,成交额,领涨股...）。
非历史接口：只在 asof 等于最新交易日时有效，否则页面应显式标注「口径日期不一致」。
"""
import json, re, sys, urllib.request, datetime, os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "data", "sectors.json")
URL = "http://money.finance.sina.com.cn/q/view/newSinaHy.php"


def fetch():
    req = urllib.request.Request(URL, headers={
        "User-Agent": "Mozilla/5.0", "Referer": "http://finance.sina.com.cn/"})
    raw = urllib.request.urlopen(req, timeout=15).read()
    txt = raw.decode("gbk", "replace")
    rows = []
    for m in re.finditer(r'"(new_[a-z0-9]+)":"([^"]+)"', txt):
        f = m.group(2).split(",")
        if len(f) < 13:
            continue
        try:
            rows.append({
                "code": f[0].strip(),
                "name": f[1].strip(),
                "n": int(f[2]),
                "chg": round(float(f[5]), 2),
                "amount_yi": round(float(f[7]) / 1e8, 1),
                "leader": f[8].strip(),
                "leader_chg": float(f[9]),
            })
        except (ValueError, IndexError):
            continue
    return rows


def main():
    rows = fetch()
    if not rows:
        print("[fail] 没解析到行业数据"); return 1
    rows.sort(key=lambda r: r["chg"], reverse=True)
    today = datetime.date.today()
    # 最近一个工作日（周末取周五）
    d = today - datetime.timedelta(days=1) if today.weekday() >= 5 else today
    while d.weekday() >= 5:
        d -= datetime.timedelta(days=1)
    data = {
        "fetched_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "close_date": d.isoformat(),
        "src": "新浪行业 · 49 个一级行业",
        "n": len(rows),
        "top": rows[:6],
        "bottom": rows[-6:][::-1],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print("[ok]", OUT, f"{len(rows)} industries close_date={data['close_date']}")
    for r in data["top"][:3]:
        print("  +", r["name"], r["chg"])
    for r in data["bottom"][:3]:
        print("  -", r["name"], r["chg"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
