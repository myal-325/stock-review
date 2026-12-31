import json, io, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
s = json.load(io.open("data/snap/2026-12-15.json", encoding="utf-8"))
rows = s.get("rows", {})
ch = []
lu = ld = 0
for c, r in rows.items():
    p = r.get("chg_pct")
    if p is None: continue
    ch.append(p)
    if p >= 9.8: lu += 1
    if p <= -9.8: ld += 1
ch.sort()
n = len(ch)
print("n", n, "up", sum(1 for x in ch if x > 0), "down", sum(1 for x in ch if x < 0), "flat", sum(1 for x in ch if x == 0))
print("median %.2f%%" % ch[n//2], "mean %.2f%%" % (sum(ch)/n))
print("approx limit-up(>=9.8):", lu, "limit-down(<=-9.8):", ld)
