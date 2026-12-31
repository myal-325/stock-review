"""到点抓一只票的实时价并推到微信。用法: python intraday_push.py sh600522 14:00"""
import sys, time, subprocess, urllib.request
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"}

def quote(code):
    url = f"https://qt.gtimg.cn/q={code}"
    raw = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=15).read().decode("gbk", "replace")
    f = raw.split('="')[1].split("~")
    return dict(name=f[1], code=f[2], now=float(f[3]), pre=float(f[4]), open=float(f[5]),
                chg=float(f[32]), high=float(f[33]), low=float(f[34]),
                amt=float(f[37]) if f[37] else 0.0, turn=f[38], t=f[30])

def render(q, when):
    amt = f"{q['amt']/10000:.2f} 亿" if q["amt"] else "-"
    return (f"【{q['code']} {q['name']}】{when}\n"
            f"现价 {q['now']:.2f}（{q['chg']:+.2f}%）\n"
            f"今开 {q['open']:.2f}｜最高 {q['high']:.2f}｜最低 {q['low']:.2f}\n"
            f"昨收 {q['pre']:.2f}｜成交额 {amt}" +
            (f"｜换手 {q['turn']}%" if q["turn"] else ""))

def main():
    code = sys.argv[1]
    hh, mm = sys.argv[2].split(":")
    target = datetime.now().replace(hour=int(hh), minute=int(mm), second=5, microsecond=0)
    wait = (target - datetime.now()).total_seconds()
    if wait > 0:
        print(f"[wait] {wait:.0f}s until {target:%H:%M:%S}", flush=True)
        time.sleep(wait)
    q = quote(code)
    text = render(q, f"{target:%H:%M}")
    print("[text]\n" + text, flush=True)
    for i in range(3):
        p = subprocess.run([sys.executable, "im_push.py", "--text", text], capture_output=True, text=True, encoding="utf-8")
        print(f"[push] attempt {i+1} exit={p.returncode} {(p.stdout or '').strip()[-200:]}", flush=True)
        if p.returncode == 0:
            return 0
        time.sleep(20)
    return 1

if __name__ == "__main__":
    sys.exit(main())
