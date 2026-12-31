import sys, json, io
sys.path.insert(0, "tools")
import lhb
d = "2026-12-15"
try:
    summ, buy, sell = lhb.fetch(d)
    print("summary", type(summ), len(summ) if summ is not None else None)
    if summ: print("summ keys:", list(summ[0].keys())[:30])
    if buy: print("buy keys:", list(buy[0].keys())[:30])
    def amt(r):
        return r.get("BUY") or 0, r.get("SELL") or 0
    print("--- rows containing 安贞 ---")
    n=0
    for r in (buy or []) + (sell or []):
        dept = r.get("OPERATEDEPT_NAME") or r.get("OPERATEDEPT_NAME_NEW") or ""
        if "安贞" in str(dept):
            n+=1
            b,s = amt(r)
            print(r.get("SECURITY_CODE"), r.get("SECURITY_NAME_ABBR"), "|", dept, "| BUY", b, "SELL", s)
    print("count", n)
except Exception as e:
    print("ERR", repr(e))
