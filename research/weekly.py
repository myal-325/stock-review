"""周日 12:00：本周复盘 + 下周计划 + 周一观察名单（一条推送，只出读数不给指令）。

用法：
  python weekly.py                      # 用最新快照所在周
  python weekly.py --date 2026-11-13 --no-push   # 以该日所在周为对象
输出：out/weekly_<周五日期>.txt
"""
from __future__ import annotations

import datetime as dt
import glob
import json
import os
import subprocess
import time
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import daily  # noqa: E402
import exact  # noqa: E402
from metrics import load_pool, load_history, load_snapshots, merge_all, compute, OUT, SNAPDIR  # noqa: E402
from engine_run import load_hs300  # noqa: E402

POS = daily.POS


def week_of(date_str):
    d = dt.date.fromisoformat(date_str)
    mon = d - dt.timedelta(days=d.weekday())
    fri = mon + dt.timedelta(days=4)
    return mon, fri


LEVEL_NAME = daily.LEVEL_NAME


def main():
    args = sys.argv[1:]
    files = sorted(os.path.basename(p)[:10] for p in glob.glob(os.path.join(SNAPDIR, "*.json")))
    ref = args[args.index("--date") + 1] if "--date" in args else (files[-1] if files else None)
    if not ref:
        raise SystemExit("no snapshot")
    push = "--no-push" not in args

    mon, fri = week_of(ref)
    days = [d for d in files if mon.isoformat() <= d <= fri.isoformat()]
    if not days:
        raise SystemExit(f"本周 {mon}~{fri} 没有快照数据")

    pool = load_pool()
    hist = load_history()
    snaps = load_snapshots(upto=fri.isoformat())
    series = merge_all(hist, snaps, fri.isoformat())
    hsr = load_hs300()
    _pn = {str(k).replace(".", ""): v for k, v in pool.items()}  # 池键有小数点，series/chg 键无

    dres = [(d, compute(d, pool, hist, snaps)) for d in days]

    # 周收益（各股 周一昨收 → 周五收盘）
    chg = {}
    for code, rows in series.items():
        inweek = [r for r in rows if days[0] <= r[0] <= days[-1]]
        if len(inweek) < len(days) or inweek[0][5] <= 0:
            continue
        chg[code] = inweek[-1][4] / inweek[0][5] - 1.0
    vals = sorted(chg.values())
    med = vals[len(vals) // 2] * 100 if vals else 0.0
    up = sum(1 for v in vals if v > 0.0001)
    down = sum(1 for v in vals if v < -0.0001)

    sec = {}
    for code, v in chg.items():
        s = _pn.get(code, {}).get("industry", "?")
        sec.setdefault(s, []).append(v)
    sec_avg = {s: (sum(v) / len(v), len(v)) for s, v in sec.items() if len(v) >= 10}
    best = sorted(sec_avg.items(), key=lambda kv: -kv[1][0])[:3]
    worst = sorted(sec_avg.items(), key=lambda kv: kv[1][0])[:3]
    top = sorted(chg.items(), key=lambda kv: -kv[1])[:4]
    bottom = sorted(chg.items(), key=lambda kv: kv[1])[:3]

    cov = [d for d in days if d in hsr]
    idx_sum = sum(hsr[d] for d in cov) * 100 if cov else None
    lu_seq = [r["limit_up"] for _, r in dres]
    ld_seq = [r["limit_down"] for _, r in dres]
    br_seq = [r["broken"] for _, r in dres]
    mb_seq = [r["max_board"] for _, r in dres]
    main_seq = [r["sectors"][0][0][:10] if r["sectors"] else "-" for _, r in dres]
    last = dres[-1][1]

    level, label = daily.judge(last)
    pos = POS["up"] if level == "repair" else POS["base"] if level in ("split", "shrink") else POS["cold"]

    watch = daily.observe(last, pool, series, level)

    L = []
    A = L.append
    A(f"【本周复盘 + 下周计划（{days[0][5:]}~{days[-1][5:]}）】")
    A("")
    A("▍一周数据")
    idx_txt = " ".join("{:+.2f}".format(hsr[d] * 100) for d in cov)
    A(f'沪深300 本周 {"{:+.2f}%".format(idx_sum) if idx_sum is not None else "-"}' +
      (f'（{idx_txt}）' if idx_txt else ''))
    A(f'个股 {len(vals)} 只：涨 {up} / 跌 {down}，中位 {med:+.2f}%')
    A(f'封板涨停 {"→".join(map(str, lu_seq))}｜跌停 {"→".join(map(str, ld_seq))}｜'
      f'炸板 {"→".join(map(str, br_seq))}｜最高板 {"→".join(map(str, mb_seq))}')
    A(f'主线切换：{" / ".join(main_seq)}')
    A("强：" + "、".join(f'{s[:8]} {v*100:+.1f}%' for s, (v, _) in best))
    A("弱：" + "、".join(f'{s[:8]} {v*100:+.1f}%' for s, (v, _) in worst))
    A("涨幅榜：" + "、".join(f'{_pn.get(c, {}).get("name", c)} {v*100:+.1f}%' for c, v in top))
    A("跌幅榜：" + "、".join(f'{_pn.get(c, {}).get("name", c)} {v*100:+.1f}%' for c, v in bottom))
    A("")
    A("▍本周怎么收的")
    A(f'周五判定：{label}')
    A(f'周五梯队：' + "｜".join(f'{k}板 ' + "、".join(x["name"] for x in last["ladder"][k][:4])
                              for k in sorted(last["ladder"], key=lambda x: -int(x))[:3]))
    A(f'炸板率 {last["fry_rate"]:.2f}，晋级率 {last["promote_rate"] if last["promote_rate"] is not None else "-"}，'
      f'跌停 {last["limit_down"]} 家')
    A(f'主线板块：' + "、".join(f'{s[:10]}({n}只)' for s, n in last["sectors"][:3]))
    A("")
    A("▍下周三种走法（按概率排）")
    A(f'A 修复（30%）：周一竞价跌停 <10 且涨停 >50 → 情绪二次启动，若你要做，风险预算上限可放到单票 12% / 总仓 40%')
    A(f'B 磨底（45%）：涨停 25~50、跌停 10~30 之间反复 → 风险预算上限单票 8% / 总仓 24%')
    A(f'C 继续杀（25%）：跌停再上 40 家或最高标断板 → 空仓，等跌停家数连续两日降到 15 以下再回来')
    A(f'当前对应：{LEVEL_NAME[level]} → 风险预算上限 {pos["txt"]}')
    A("")
    A("▍周一观察名单（只看不开单）")
    if not watch:
        A("· 周五没有连板≥2 的封板股，高度断档，周一没有观察对象")
    for i, c in enumerate(watch, 1):
        A(f'{i}. {c["name"]} {c["code"]}（{c["board"]}板｜收 {c["close"]:.2f}｜成交 {c["amount"]:.1f} 亿｜'
          f'{c["industry"][:10]}｜{"主线" if c["hot"] else "非主线"}）')
        A(f'   看：周一能否 {c["board"]+1} 板（封板价 {c["zt"]:.2f}）；断板=本轮高度归零')
        A(f'   不买：{c["why"]}')
    A("")
    A("▍周一到周五的节奏")
    A("· 每个交易日 15:30 发「当日复盘 + 观察名单」，用当天收盘数据重算，不提前拍")
    A("· 周日只给周一卡；周二到周五的卡必须等前一天数据")
    A("")
    try:
        import paper as paper_mod
        paper_mod.advance(days[-1])
        L.extend(paper_mod.report())
        A("")
    except Exception as e:
        print(f"[paper] {e}")
    A("▍口径与局限")
    A("· 封板 = 收盘价等于交易所涨停价（腾讯快照 47/48 字段），不是 ±9.5% 阈值")
    A("· 本卡不给买点/止损/仓位指令：打板接力规则在 2024-01~2026-11、1189 笔样本上期望 +0.33%/笔、"
      "t=0.68、中位 −2.93%；连板 1/2/3 板期望无差别；2026 年的正收益在样本外无法复现")
    A("· 周内每天的卡等当天收盘数据，不提前拍价位")
    text = "\n".join(L)

    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, f"weekly_{days[-1]}.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)
    print(f"\n[saved] {path} ({len(text)} chars)")
    if push:
        for i in range(3):
            r = subprocess.run([sys.executable, "im_push.py", "--file", path], cwd=HERE)
            print(f"[push] attempt {i + 1} exit={r.returncode}")
            if r.returncode == 0:
                return 0
            if i < 2:
                time.sleep(15)
        qdir = os.path.join(OUT, "pending")
        os.makedirs(qdir, exist_ok=True)
        with open(os.path.join(qdir, f"{days[-1]}.txt"), "w", encoding="utf-8") as f:
            f.write(text)
        print(f"[queued] 推送失败，周卡已存 out/pending/{days[-1]}.txt；等微信收到新消息后 python resend.py 补发")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
