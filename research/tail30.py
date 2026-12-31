# -*- coding: utf-8 -*-
"""真·尾盘抢筹：30分钟K线（腾讯 mkline m30，320根≈40个交易日）
tail_share = 14:30-15:00 成交量 / 全天成交量
tail_ret   = (收盘 - 14:30那根开盘) / 14:30那根开盘
"""
import json, urllib.request, statistics as st, sys, os
from concurrent.futures import ThreadPoolExecutor
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def fetch(code8):
    u=f"https://ifzq.gtimg.cn/appstock/app/kline/mkline?param={code8},m30,,640"
    try:
        r=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0","Referer":"https://gu.qq.com/"})
        d=json.loads(urllib.request.urlopen(r,timeout=25).read().decode("utf-8"))
        node=d["data"].get(code8)
        arr=node.get("m30") if node else None
        return code8,arr
    except Exception as e:
        return code8,None

def build(arr):
    """→ list of (date, o,h,l,c, vol, tail_open, tail_vol)"""
    by={}
    for x in arr:
        dt=x[0]; date=dt[:8]
        o,c,h,l,v=float(x[1]),float(x[2]),float(x[3]),float(x[4]),float(x[5])
        by.setdefault(date,[]).append((dt,o,c,h,l,v))
    out=[]
    for date,bars in sorted(by.items()):
        bars.sort()
        if len(bars)<6: continue
        o=bars[0][1]; c=bars[-1][2]; h=max(b[3] for b in bars); l=min(b[4] for b in bars)
        vol=sum(b[5] for b in bars)
        to=sum(b[5] for b in bars[:-1])
        tail_open=bars[-1][1]; tail_vol=bars[-1][5]
        out.append((date,o,h,l,c,vol,to,tail_open,tail_vol,len(bars)))
    return out

if __name__=="__main__":
    snap=json.load(open("data/snap/2026-11-19.json",encoding="utf-8"))["rows"]
    main=[(c,v) for c,v in snap.items() if c[:5] in ("sh.60","sz.00")]
    main.sort(key=lambda kv:-(kv[1]["amount_wan"] or 0))
    codes=[c.replace(".","") for c,_ in main[:2000]]
    print("target",len(codes))
    res={}
    with ThreadPoolExecutor(max_workers=10) as ex:
        for i,(code,arr) in enumerate(ex.map(fetch,codes)):
            if arr: res[code]=build(arr)
            if (i+1)%300==0: print("fetched",i+1)
    json.dump({k:v for k,v in res.items()},open("data/m30_80d.json","w",encoding="utf-8"))
    print("ok",len(res))
