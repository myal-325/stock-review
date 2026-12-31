import sys, json, io
sys.path.insert(0, "tools")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
s = json.load(io.open("data/snap/2026-12-15.json", encoding="utf-8"))
rows = s.get("rows", {})
codes = ["002642","000158","002685","002086","600410","600797","688981","002371","002242","002031","000572","600673","300045","600839","000062","002291"]
print("snap date", s.get("date"), "rows", len(rows))
for c in codes:
    r = rows.get("sz."+c) or rows.get("sh."+c)
    if r:
        print(f"{c} {r.get('name','')} close {r.get('close')} chg {r.get('chg_pct')}% pre {r.get('preclose')} amt {r.get('amount_wan')} turn {r.get('turnover')}")
    else:
        print(c, "no row")
