import urllib.request, json, time, sys
U="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
HOSTS=["push2his.eastmoney.com","92.push2his.eastmoney.com","45.push2his.eastmoney.com"]
def kl(secid, tries=8):
    last=None
    for t in range(tries):
        host=HOSTS[t%len(HOSTS)]
        url=("https://%s/api/qt/stock/kline/get?secid=%s&klt=101&fqt=1&lmt=40&end=20500101"
             "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57" % (host,secid))
        try:
            req=urllib.request.Request(url,headers={"User-Agent":U,"Referer":"https://quote.eastmoney.com/"})
            d=json.load(urllib.request.urlopen(req,timeout=12))["data"]
            return d["name"], [(p.split(",")[0], float(p.split(",")[2])) for p in d["klines"]]
        except Exception as e:
            last=e; time.sleep(1.2+0.6*t)
    raise last
res={}
for secid in ["1.000001","1.000300","0.399001","0.399006"]:
    name,k=kl(secid)
    downs=0
    for i in range(len(k)-1,0,-1):
        if k[i][1] < k[i-1][1]-1e-9: downs+=1
        else: break
    res[name]=dict(secid=secid,downs=downs,tail=k[-8:])
    print(f"{name:8s} 连续下跌 {downs} 天 | 最后 {k[-1][0]} 收 {k[-1][1]:.2f}")
    for dt,c in k[-6:]:
        print(f"    {dt} {c:9.2f}")
json.dump(res,open("data/idx.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
