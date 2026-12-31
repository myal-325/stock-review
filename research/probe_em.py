import json, time, urllib.request, urllib.parse, sys

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36",
      "Referer": "https://quote.eastmoney.com/"}

FS = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
FIELDS = "f2,f3,f4,f5,f6,f8,f9,f12,f13,f14,f15,f16,f17,f18,f20,f21,f62"

def fetch(pn, pz):
    q = dict(pn=pn, pz=pz, po=1, np=1, fltt=2, invt=2, fid="f3", fs=FS, fields=FIELDS,
             ut="bd1d9ddb04089700cf9c27f6f7426281", _=int(time.time() * 1000))
    url = "https://push2.eastmoney.com/api/qt/clist/get?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))

t0 = time.time()
first = fetch(1, 100)
d = first.get("data") or {}
print("total =", d.get("total"), "diff type =", type(d.get("diff")).__name__)
diff = d.get("diff") or []
print("got", len(diff), "rows in", round(time.time() - t0, 2), "s")
if diff:
    print("sample:", json.dumps(diff[0], ensure_ascii=False))
print("rc =", first.get("rc"), "keys:", list(first.keys()))
