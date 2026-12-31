import sys, io, json
sys.path.insert(0, "tools")
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
import lhb
d = "2026-12-15"
summ, buy, sell = lhb.fetch(d)
for kw in ("紫阳", "彩田", "知春", "安贞"):
    hits = []
    for r in (buy or []) + (sell or []):
        dept = str(r.get("OPERATEDEPT_NAME") or "")
        if kw in dept:
            hits.append((r.get("SECURITY_CODE"), dept, r.get("BUY"), r.get("SELL")))
    print("==", kw, len(hits))
    for h in hits[:10]: print("  ", h)
