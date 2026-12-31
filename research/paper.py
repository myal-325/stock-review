"""自建模拟盘：2 万本金，按日卡同一条规则（炒股养家 S04 冰点低吸）真撮合。

撮合口径（尽量贴真实，不贴回测）
  信号 t 日收盘出 → t+1 开盘价买入（一字涨停买不到，跳过）
  持股上限 3 只，每票预算 = 当前净值 / 3（20k 本金就是 6666 一只）
  止损与持有期跟着**策略本身**走（picks.STRATS 里的 stop / hold）：
  现行配置是不设机械止损、最长持 3 日（2026-11-17 参数敏感性后定的），到持有期按收盘价卖
  买入当天不能卖（卖出在买入之前处理，天然 T+1）

费用（标准档，全市场统一）
  佣金 成交额 × 0.025%，每笔最低 5 元
  印花税 卖出 成交额 × 0.05%
  过户费 成交额 × 0.001%（沪深双向）
  没有滑点：按真实开盘价/最低价成交

用法
  python paper.py --init 20000     # 重置账户，从第一个快照开始重放
  python paper.py                  # 推进到最新快照
  python paper.py --status         # 只看账户
"""
from __future__ import annotations

import glob
import json
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import metrics as M  # noqa: E402
import picks as P  # noqa: E402
import exact  # noqa: E402

CAPITAL = 20000.0
MAX_POS = 3
COMM_RATE = 0.00025
COMM_MIN = 5.0
STAMP = 0.0005
XFER = 0.00001
STOP = 0.04      # 仅作缺省；实际按策略自己的 stop 跑（0 = 不设机械止损）
HOLD = 5         # 仅作缺省
NO_STOP_DAYS = 14  # 账户成立满 14 个自然日仍没转正（净值 ≤ 本金）就关掉止损（用户 2026-11-18 定）

DIR = os.path.join(HERE, "data", "paper")
ACCT = os.path.join(DIR, "account.json")
NAVCSV = os.path.join(DIR, "nav.csv")


def fee_buy(amount):
    return max(COMM_MIN, amount * COMM_RATE) + amount * XFER


def fee_sell(amount):
    return max(COMM_MIN, amount * COMM_RATE) + amount * STAMP + amount * XFER


def new_account(capital=CAPITAL):
    return dict(init=capital, cash=capital, positions=[], pending=[], last_date="",
                start="", day=0, closed=[])


def load():
    if not os.path.exists(ACCT):
        return new_account()
    with open(ACCT, encoding="utf-8") as f:
        return json.load(f)


def save(a):
    os.makedirs(DIR, exist_ok=True)
    with open(ACCT, "w", encoding="utf-8") as f:
        json.dump(a, f, ensure_ascii=False, indent=1)


def _equity(a, rows):
    mv = 0.0
    for p in a["positions"]:
        b = rows.get(p["code"]) or {}
        px = b.get("close") or p["entry"]
        mv += p["qty"] * px
    return a["cash"] + mv


def _close(a, p, date, fill, why):
    """按 fill 价卖出并记账。"""
    amt = p["qty"] * fill
    fee = fee_sell(amt)
    a["cash"] += amt - fee
    cost = p["qty"] * p["entry"] + p["fee"]
    pnl = amt - fee - cost
    a["closed"].append(dict(code=p["code"], name=p["name"], qty=p["qty"],
                            buy=p["buy_date"], sell=date, entry=p["entry"],
                            exit=round(fill, 2), pnl=round(pnl, 2), why=why,
                            kind="manual" if p.get("strat") == "手动" else "strat"))
    a["positions"].remove(p)
    return pnl


def buy_manual(code, qty, px, name="", date="", maxdays=5, lu_days=3):
    """手动在模拟盘里按 px 买入 qty 股；次日高开（开盘>前收）自动卖出。"""
    import datetime as _dt
    a = load()
    date = date or _dt.date.today().isoformat()
    if a["last_date"] and date <= a["last_date"]:
        date = a["last_date"]
    if any(p["code"] == code for p in a["positions"]):
        return None, "已经持有该股"
    amt = qty * px
    fee = fee_buy(amt)
    if amt + fee > a["cash"]:
        return None, f"现金不够（需要 {amt + fee:.2f}，现金 {a['cash']:.2f}）"
    a["cash"] -= amt + fee
    pos = dict(code=code, name=name or code, qty=qty, entry=round(px, 2),
               fee=round(fee, 2), stop=None, hold=1, buy_date=date, days=1,
               strat="手动", gap_exit=True, maxdays=maxdays, lu_days=lu_days)
    a["positions"].append(pos)
    save(a)
    return pos, ""


def sell_manual(code, px=None, why="手动卖出", date=""):
    """手动卖出整笔持仓（不传 px 就用实时价）。"""
    import datetime as _dt
    a = load()
    key = (code or "").replace(".", "").lower()
    pos = next((p for p in a["positions"] if p["code"].replace(".", "").lower() == key), None)
    if not pos:
        held = "、".join(f'{p["code"]}({p.get("name") or ""})' for p in a["positions"]) or "空仓"
        return None, f"没有持仓 {code}（当前持仓：{held}）"
    code = pos["code"]
    date = date or _dt.date.today().isoformat()
    if date <= (pos.get("buy_date") or ""):
        return None, "当天买入不能当天卖（T+1）"
    if px is None:
        px, _ = live_price(code.replace(".", ""))
    info = dict(code=code, name=pos.get("name"), qty=pos["qty"], px=round(px, 2), why=why)
    info["pnl"] = round(_close(a, pos, date, px, why), 2)
    save(a)
    return info, ""


def live_price(code8):
    """腾讯实时价（code8 = 600522 / 000530）。"""
    import urllib.request
    url = "https://qt.gtimg.cn/q=" + code8
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                               "Referer": "https://gu.qq.com/"})
    f = urllib.request.urlopen(req, timeout=10).read().decode("gbk", "replace")
    f = f.split("=")[1].strip('";\n').split("~")
    return float(f[3]), f[1]



def day_level(rows, pool):
    """当日档位：与 daily.judge 同一套阈值（只用宽度：封板数与跌停家数）。"""
    lu = ld = 0
    for code, b in rows.items():
        if not code.startswith(P.MAIN):
            continue
        info = pool.get(code, {})
        up, dn, _z = exact.classify(code, info.get("name", ""),
                                     b.get("close"), b.get("high"), b.get("preclose"))
        if up:
            lu += 1
        if dn:
            ld += 1
    if ld >= 40 or lu <= 20:
        return "kill", lu, ld
    if lu >= 60 and ld <= 15:
        return "repair", lu, ld
    if lu >= 45:
        return "split", lu, ld
    return "shrink", lu, ld


def step(a, date, rows, pool, series):
    """处理一个交易日：先卖、再买（昨日待买）、最后生成明日待买。"""
    started = False

    # ── 1 卖出 ─────────────────────────────────────────────
    for p in list(a["positions"]):
        p["days"] = p.get("days", 0) + 1
        b = rows.get(p["code"]) or {}
        low, op, cl = b.get("low"), b.get("open"), b.get("close")

        # 手动仓：次日高开就走（用户 2026-11-19 定）
        if p.get("gap_exit"):
            if date <= (p.get("buy_date") or ""):
                continue                        # 当天买，当天不卖
            pc = b.get("preclose")
            up, hi = b.get("up_limit"), b.get("high")
            since = p["days"] - 1          # 买入后第几个交易日（次日 = 1）
            if op is not None and pc is not None and op > pc + 1e-9:
                _close(a, p, date, op, "次日高开卖出")
                started = True
            elif (up and hi is not None and hi >= up - 0.001
                  and since <= (p.get("lu_days") or 3)):   # 3 个交易日内涨停就走
                _close(a, p, date, up, "涨停卖出")
                started = True
            elif cl is not None and p["days"] > (p.get("maxdays") or 5):
                _close(a, p, date, cl, f"没等到涨停，持满{p['days'] - 1}日离场")
                started = True
            continue

        fill = why = None
        hold = p.get("hold") or HOLD
        stop_px = p.get("stop")
        if stop_px and low is not None and low <= stop_px:
            fill = op if (op is not None and op < stop_px) else stop_px
            why = "止损" if fill >= stop_px * 0.999 else "跳空止损"
        elif cl is not None and p["days"] >= hold:
            fill, why = cl, f"持满{hold}日"
        if fill is None:
            continue
        _close(a, p, date, fill, why)
        started = True

    # ── 2 买入（昨日收盘生成的待买，今天开盘成交）────────────
    eq = _equity(a, rows)
    budget = eq / MAX_POS
    for o in a["pending"]:
        if len(a["positions"]) >= MAX_POS:
            break
        if any(p["code"] == o["code"] for p in a["positions"]):
            continue
        b = rows.get(o["code"]) or {}
        op, up = b.get("open"), b.get("up_limit")
        if not op:
            continue
        if up and op >= up - 0.001:      # 一字涨停，买不到
            continue
        cash_cap = min(a["cash"] * 0.98, budget)
        qty = int(cash_cap / op / 100) * 100
        while qty >= 100 and qty * op + fee_buy(qty * op) > a["cash"]:
            qty -= 100
        if qty < 100:
            continue
        amt = qty * op
        fee = fee_buy(amt)
        a["cash"] -= amt + fee
        sp = 0.0 if a.get("stop_off") else (o.get("stop_pct") or 0.0)
        a["positions"].append(dict(code=o["code"], name=o["name"], qty=qty,
                                   entry=round(op, 2), fee=round(fee, 2),
                                   stop=(round(op * (1 - sp), 2) if sp else None),
                                   hold=o.get("hold") or HOLD,
                                   buy_date=date, days=1, strat=o.get("strat", "")))
        started = True

    # ── 3 生成明日待买 ─────────────────────────────────────
    a["pending"] = []
    level, lu, ld = day_level(rows, pool)
    a["level"] = level
    a["level_wh"] = [lu, ld]
    try:
        pk = P.scan(date, pool, series, level=level)
    except Exception as e:            # 序列不够长（历史早期）就只记账不买
        print(f"[paper] scan {date} failed: {e}")
        pk = []
    held = {p["code"] for p in a["positions"]}
    for strat, lst, _tot in pk:
        if not strat.get("advise", True):      # 已降级的策略不再自动下单
            continue
        for x in lst:
            if x["code"] in held or any(o["code"] == x["code"] for o in a["pending"]):
                continue
            a["pending"].append(dict(code=x["code"], name=x["name"],
                                     strat=f'{strat["name"]} {strat["tag"]}',
                                     stop_pct=strat.get("stop") or 0.0,
                                     hold=strat.get("hold") or HOLD))
            if len(a["pending"]) >= MAX_POS:
                break
        break                          # 目前只有一条策略

    # ── 4 记账 ────────────────────────────────────────────
    a["day"] += 1
    a["last_date"] = date
    a["start"] = a["start"] or date
    nav = _equity(a, rows)
    mv = nav - a["cash"]
    os.makedirs(DIR, exist_ok=True)
    with open(NAVCSV, "a", encoding="utf-8") as f:
        f.write(f"{date},{nav:.2f},{a['cash']:.2f},{mv:.2f},{len(a['positions'])}\n")

    # ── 5 止损开关：两周没转正就取消止损（用户 2026-11-18 定）──
    if not a.get("stop_off") and a.get("start"):
        try:
            import datetime as _dt
            d0 = _dt.date.fromisoformat(a["start"])
            d1 = _dt.date.fromisoformat(date)
            if (d1 - d0).days >= NO_STOP_DAYS and nav <= a["init"]:
                a["stop_off"] = date
                cleared = 0
                for p in a["positions"]:
                    if p.get("stop"):
                        p["stop"] = None
                        cleared += 1
                print(f"[paper] {date} 满 {(d1 - d0).days} 天仍未转正（净值 {nav:.2f} ≤ 本金 "
                      f"{a['init']:.0f}）→ 关闭止损，清掉 {cleared} 只持仓的止损价")
        except ValueError:
            pass


def advance(upto=None, verbose=False):
    a = load()
    snaps = M.load_snapshots(upto=upto)
    if not snaps:
        return a
    todo = [d for d in sorted(snaps) if d > (a["last_date"] or "")]
    if not todo:
        return a
    pool = M.load_pool()
    hist = M.load_history()
    full = M.merge_all(hist, snaps, max(todo))
    for d in todo:
        series = {c: [r for r in rows if r[0] <= d] for c, rows in full.items()}
        step(a, d, snaps[d], pool, series)
        if verbose:
            nav = _equity(a, snaps[d])
            print(f"[paper] {d} nav={nav:.2f} pos={len(a['positions'])} cash={a['cash']:.2f}")
    save(a)
    return a


def _last_nav():
    if not os.path.exists(NAVCSV):
        return None
    with open(NAVCSV, encoding="utf-8") as f:
        lines = [x.strip() for x in f if x.strip()]
    if not lines:
        return None
    d, nav, cash, mv, n = lines[-1].split(",")
    return dict(date=d, nav=float(nav), cash=float(cash), mv=float(mv), n=int(n))


def _stop_txt(p):
    px = p.get("stop")
    return "止损 %.2f" % px if px else "无止损"


def report():
    """给日卡用的一小段：总净值 + 策略仓/手动仓分开算。"""
    a = load()
    if not a["last_date"]:
        return ["", "▍模拟账户", "  还没开始记账（python paper.py --init 20000）"]
    last = _last_nav() or {}
    snaps = M.load_snapshots(upto=a["last_date"])
    rows = snaps.get(a["last_date"]) or {}
    nav = last.get("nav") or _equity(a, rows)
    cash = a["cash"]
    ret = nav / a["init"] - 1

    # 盘中手动仓还没收盘结算：用实时价，不拿上一个交易日的收盘价冒充
    intraday = any(p["buy_date"] > (a["last_date"] or "") for p in a["positions"])
    live = {}
    if intraday:
        for p in a["positions"]:
            try:
                live[p["code"]], _nm = live_price(p["code"].replace(".", ""))
            except Exception:
                pass

    def _px(p):
        if p["code"] in live:
            return live[p["code"]]
        b = rows.get(p["code"]) or {}
        return b.get("close") or p["entry"]

    def _mv(lst):
        return sum(p["qty"] * _px(p) for p in lst)

    def _closed(kind):
        return [c for c in a["closed"] if c.get("kind", "strat") == kind]

    def _line(name, lst, closed):
        mv = _mv(lst)
        win = sum(1 for c in closed if c["pnl"] > 0)
        pnl = sum(c["pnl"] for c in closed)
        wr = (win / len(closed) * 100) if closed else 0.0
        return ("  · %s：持仓 %d 只 市值 %.2f｜已平仓 %d 笔 %d胜%d负 %+.2f（胜率 %.0f%%）"
                % (name, len(lst), mv, len(closed), win, len(closed) - win, pnl, wr))

    if intraday:                       # 盘中：净值也要按实时价重算，不能报昨天的
        nav = cash + _mv(a["positions"])
        ret = nav / a["init"] - 1

    strat_pos = [p for p in a["positions"] if p.get("strat") != "手动"]
    man_pos = [p for p in a["positions"] if p.get("strat") == "手动"]

    L = ["", "▍模拟账户（%.0f 元本金 · 含费）" % a["init"]]
    L.append("  总净值 %.2f（%+.2f%%）%s｜现金 %.2f｜持仓 %d/%d 只"
             % (nav, ret * 100, "（盘中，按实时价）" if intraday else "",
                cash, len(a["positions"]), MAX_POS))
    if a.get("stop_off"):
        L.append("  止损：已关闭（%s 起，账户满 %d 天仍没转正）"
                 % (a["stop_off"], NO_STOP_DAYS))
    _adv = any(st.get("advise", True) for st in P.STRATS)
    lv = a.get("level")
    if not lv and rows:
        try:
            lv, _lu, _ld = day_level(rows, M.load_pool())
        except Exception:
            lv = None
    _label = ("策略仓（S20 自动·只在修复档开）" if _adv
              else "策略仓（S04 已降级·只平不新开）")
    if _adv and lv and lv != "repair":
        _label += "｜今天 %s 档，不加仓" % {"kill": "杀跌", "shrink": "收缩",
                                          "split": "分歧", "repair": "修复"}.get(lv, lv)
    L.append(_line(_label, strat_pos, _closed("strat")))
    L.append(_line("手动仓", man_pos, _closed("manual")))

    today = [c for c in a["closed"] if c["sell"] == a["last_date"]]
    buys = [p for p in a["positions"] if p["buy_date"] == a["last_date"]]
    bits = []
    if buys:
        bits.append("买 %d" % len(buys))
    if today:
        bits.append("卖 %d" % len(today))
    L.append("  今日：%s" % ("、".join(bits) if bits else "无操作"))
    for p in buys:
        L.append("   · 买%s %s %d 股 @%.2f（%s）"
                 % ("[手动]" if p.get("strat") == "手动" else "",
                    p["name"], p["qty"], p["entry"], _stop_txt(p)))
    for c in today:
        L.append("   · 卖%s %s %d 股 @%.2f → %+.2f（%s）"
                 % ("[手动]" if c.get("kind") == "manual" else "",
                    c["name"], c["qty"], c["exit"], c["pnl"], c["why"]))
    for p in a["positions"]:
        px = _px(p)
        tag = "[手动] " if p.get("strat") == "手动" else ""
        rule = ("高开→09:40 按卖一价卖；没高开→3 日内涨停就卖，否则持满 5 日"
                if p.get("gap_exit") else _stop_txt(p))
        L.append("   持 %s%s %d 股 @%.2f → %.2f（%+.1f%%，第 %d 日，%s）"
                 % (tag, p["name"], p["qty"], p["entry"], px,
                    (px / p["entry"] - 1) * 100, p["days"], rule))
    return L


def main():
    args = sys.argv[1:]
    if "--init" in args:
        i = args.index("--init")
        cap = float(args[i + 1]) if i + 1 < len(args) and not args[i + 1].startswith("-") else CAPITAL
        if os.path.exists(NAVCSV):
            os.remove(NAVCSV)
        save(new_account(cap))
        print(f"[paper] 账户重置为 {cap:.0f} 元")
    if "--buy" in args:
        i = args.index("--buy")
        code = args[i + 1]
        qty = int(args[i + 2])
        if "." not in code:
            code = ("sh." if code[0] == "6" else "sz.") + code
        px = None
        if "--px" in args:
            px = float(args[args.index("--px") + 1])
        name = ""
        if px is None:
            px, name = live_price(code.replace(".", ""))
        pos, err = buy_manual(code, qty, px, name,
                             maxdays=int(args[args.index("--maxdays") + 1])
                             if "--maxdays" in args else 5)
        if not pos:
            print(f"[paper] 买入失败：{err}")
            return 1
        acct = load()
        print(f"[paper] 手动买入 {pos['name']} {qty} 股 @{pos['entry']:.2f}"
              f"（成交额 {qty * pos['entry']:.2f}，费用 {pos['fee']:.2f}，"
              f"现金剩 {acct['cash']:.2f}）→ 次日若高开（开盘>今收）自动卖出，"
              f"最长持 {pos['maxdays']} 日")
        return 0
    if "--sell" in args:
        i = args.index("--sell")
        code = args[i + 1]
        if "." not in code:
            code = ("sh." if code[0] == "6" else "sz.") + code
        px = float(args[args.index("--px") + 1]) if "--px" in args else None
        why = args[args.index("--why") + 1] if "--why" in args else "手动卖出"
        r, err = sell_manual(code, px, why)
        if not r:
            print(f"[paper] 卖出失败：{err}")
            return 1
        print(f"[paper] 卖出 {r['name']} {r['qty']} 股 @{r['px']:.2f}"
              f" → 盈亏 {r['pnl']:+.2f}（{r['why']}）")
        return 0
    if "--status" in args:
        print("\n".join(report()))
        return 0
    a = advance(verbose=True)
    if "--init" in args:
        return 0
    if a["last_date"]:
        print("\n".join(report()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
