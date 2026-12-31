# -*- coding: utf-8 -*-
"""日卡「明日风险倍数」：2 状态 HMM 的压力态概率 → 次日杀跌概率倍数

训练数据：out/hmm_daily.csv（hist10 主板 3014 只，2015-01 ~ 最新 shard）
当日特征：data/snap/<date>.json 里主板股票（与 hist10 同口径：|chg| ≥9.8% 记涨停/跌停）
输出：一行中文，给日卡头部用
"""
import glob
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hmm_state import fit_hmm, _fb  # noqa: E402

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "out")
CSV_FULL = os.path.join(OUT, "hmm_daily_full.csv")   # 全市场 5,580 只（对齐日卡口径）
CSV_MAIN = os.path.join(OUT, "hmm_daily.csv")        # 仅主板 3,014 只（历史版本）
CSV = CSV_FULL if os.path.exists(CSV_FULL) else CSV_MAIN
SNAPDIR = os.path.join(PROJ, "data", "snap")
KILL = 40.0 if os.path.exists(CSV_FULL) else 30.0  # 杀跌日阈值：全市场口径对齐日卡 40 家
STATE_K = 3      # 状态数（全市场扫描 3 状态最优）
SMOOTH = 1       # 1=不平滑：全市场口径下平滑会把状态钉死一周（11-23 反弹仍报 1.00），不可用

# 分档（压力态概率）→ 历史次日杀跌率
BINS = [(0.0, 0.05), (0.05, 0.7), (0.7, 1.01)]
LABELS = ["低", "中", "高"]


def _is_main(code):
    if code.startswith("sh.60"):
        return True
    if code.startswith("sz.00"):
        return True
    return False


def features_from_snap(date):
    """当日特征：全市场口径；涨跌停优先用快照里的真实限价字段"""
    path = os.path.join(SNAPDIR, "%s.json" % date)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        o = json.load(f)
    full = os.path.exists(CSV_FULL)
    chgs, lu, ld = [], 0, 0
    for code, r in o["rows"].items():
        if not full and not _is_main(code):
            continue
        try:
            pre, close = float(r["preclose"]), float(r["close"])
        except (KeyError, TypeError, ValueError):
            continue
        if pre <= 0 or close <= 0:
            continue
        chg = close / pre - 1.0
        if abs(chg) > 0.31:          # 除权/脏数据
            continue
        chgs.append(chg)
        up, dn = r.get("up_limit"), r.get("down_limit")
        if up and close >= float(up) - 0.005:
            lu += 1
        elif dn and close <= float(dn) + 0.005:
            ld += 1
        elif not up and chg >= 0.098:
            lu += 1
        elif not dn and chg <= -0.098:
            ld += 1
    if len(chgs) < 500:
        return None
    a = np.array(chgs)
    return [lu, ld, float(np.median(a)) * 100.0, float((a > 0).mean()), a.size]


def load_series(upto=None):
    rows = []
    with open(CSV, encoding="utf-8") as f:
        for line in f:
            p = line.strip().split(",")
            if not p or len(p) < 6:
                continue
            if upto and p[0] > upto:
                continue
            rows.append((p[0], [float(x) for x in p[1:]]))
    return rows


def _filter_step(post_prev, z_t, model, stress):
    """正规的一步滤波：先验 = A^T @ 上期后验"""
    A, mu, var = model["A"], model["mu"], model["var"]
    prior = A.T @ post_prev
    like = np.exp(-0.5 * (np.sum(np.log(2 * np.pi * var), axis=1)
                          + np.sum((z_t[None, :] - mu) ** 2 / var, axis=1)))
    post = prior * like
    s = post.sum()
    post = post / s if s > 0 else prior
    return post


def _smooth(x, w):
    """尾部滑动平均，只用过去 w 天（不引入未来信息）"""
    if w <= 1:
        return x
    T, D = x.shape
    out = np.empty_like(x)
    cs = np.cumsum(np.vstack([np.zeros((1, D)), x]), axis=0)
    for t in range(T):
        lo = max(0, t - w + 1)
        out[t] = (cs[t + 1] - cs[lo]) / (t + 1 - lo)
    return out


def fit_and_score(rows, today):
    """rows: [(date,[lu,ld,med,upr,n]), ...]；today 为待评分当日特征（可 None）。"""
    arr = np.array([r[1] for r in rows], dtype=float)
    if today is not None:
        arr = np.vstack([arr, np.array(today, dtype=float)])
    lu, ld, med, upr = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
    raw = np.column_stack([np.log1p(lu), np.log1p(ld), med, upr])
    feats = _smooth(raw, SMOOTH)
    mu0, sd0 = feats.mean(axis=0), feats.std(axis=0)
    z = (feats - mu0) / sd0

    best = None
    for seed in range(4):
        model, gamma = fit_hmm(z[:-1], K=STATE_K, seed=seed)
        if best is None or model["ll"] > best[0]["ll"]:
            best = (model, gamma)
    model, gamma = best
    stat = np.array([model["mu"][k] * sd0 + mu0 for k in range(STATE_K)])
    stress = int(np.argmax(stat[:, 1]))
    p_hist = gamma[:, stress]
    post = _filter_step(gamma[-1], z[-1], model, stress)
    p_hist = np.append(p_hist, post[stress])

    kill = ld >= KILL
    base = kill.mean()
    nxt = kill[1:]
    rates, ns = [], []
    for lo, hi in BINS:
        m = (p_hist[:-1] >= lo) & (p_hist[:-1] < hi)
        rates.append(float(nxt[m].mean()) if m.sum() >= 10 else float("nan"))
        ns.append(int(m.sum()))
    return p_hist, p_hist[-1], rates, ns, base, stress


def _one_step(prev_z, cur_z, model, stress):
    """用最后一天的过滤分布递推今天（近似：状态先验 = A^T * 上期后验）"""
    p = model["pi"] * 1.0
    # 简化：以平稳分布为起点，只做一步
    A, mu, var = model["A"], model["mu"], model["var"]
    stat = _stationary(A)
    like = np.exp(-0.5 * (np.sum(np.log(2 * np.pi * var), axis=1)
                          + np.sum((cur_z[None, :] - mu) ** 2 / var, axis=1)))
    post = stat * like
    s = post.sum()
    post = post / s if s > 0 else stat
    return float(post[stress])


def _stationary(A):
    vals, vecs = np.linalg.eig(A.T)
    idx = int(np.argmin(np.abs(vals - 1.0)))
    v = np.real(vecs[:, idx])
    v = np.abs(v) / np.abs(v).sum()
    return v


def snap_series(after, upto):
    """把 hist10 之后的快照日也算成特征，保证序列连续"""
    out = []
    for p in sorted(glob.glob(os.path.join(SNAPDIR, "*.json"))):
        d = os.path.basename(p)[:-5]
        if d <= after or d > upto:
            continue
        f = features_from_snap(d)
        if f:
            out.append((d, f))
    return out


def line(date):
    """给日卡用：返回一句话；失败返回 None"""
    try:
        rows = load_series()
        if not rows:
            return None
        rows += snap_series(rows[-1][0], date)
        if rows[-1][0] == date:
            today = rows[-1][1]
            rows = rows[:-1]
        else:
            today = features_from_snap(date)
            if today is None:
                return None
        p_hist, p_now, rates, ns, base, stress = fit_and_score(rows, today)
        idx = len(BINS) - 1
        for i, (lo, hi) in enumerate(BINS):
            if lo <= p_now < hi:
                idx = i
                break
        rate = rates[idx]
        if not np.isfinite(rate):
            return "明日风险：压力态概率 %.2f（%s）" % (p_now, LABELS[idx])
        mult = rate / base if base > 0 else float("nan")
        return ("明日风险：压力态概率 %.2f（%s）｜同档历史次日杀跌率 %.1f%%，基准 %.1f%%，%.1f 倍"
                % (p_now, LABELS[idx], rate * 100, base * 100, mult))
    except Exception as e:  # 日卡不能因为这一行挂掉
        print("[hmm_risk] %s" % e)
        return None


def main():
    date = sys.argv[1] if len(sys.argv) > 1 else None
    if date is None:
        dates = sorted(os.path.basename(p)[:-5] for p in glob.glob(os.path.join(SNAPDIR, "*.json")))
        date = dates[-1]
    rows = load_series()
    rows += snap_series(rows[-1][0], date)
    print("序列：%d 日（%s → %s）" % (len(rows), rows[0][0], rows[-1][0]))
    today = features_from_snap(date)
    if today is None:
        print("%s 没有可用快照（或主板股票不足）" % date)
        return
    print("%s 当日特征（主板）：涨停≈%.0f 跌停≈%.0f 中位%+.2f%% 上涨占比%.0f%% 样本%.0f"
          % (date, today[0], today[1], today[2], today[3] * 100, today[4]))
    p_hist, p_now, rates, ns, base, stress = fit_and_score(rows, today)
    print("压力态 = S%d，基准次日杀跌率 %.1f%%（杀跌日=跌停≥%.0f）" % (stress, base * 100, KILL))
    for i, (lo, hi) in enumerate(BINS):
        print("  p∈[%.2f,%.2f)  n=%4d  次日杀跌率 %s"
              % (lo, hi, ns[i], ("%.1f%%" % (rates[i] * 100)) if np.isfinite(rates[i]) else "样本不足"))
    print("\n" + (line(date) or "（无输出）"))


if __name__ == "__main__":
    main()
