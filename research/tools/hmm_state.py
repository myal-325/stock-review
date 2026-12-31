# -*- coding: utf-8 -*-
"""3 状态高斯 HMM vs 日卡四档规则：一致性 / 领先性对比

数据：data/hist10/shard_*.jsonl（主板 3014 只，2015-01 ~ 2026-11）
特征：涨停数、跌停数、个股中位涨幅、上涨占比
模型：对角协方差高斯 HMM，Baum-Welch（多次重启取最优），log 空间前向-后向
评估：样本外（2022 起）压力态概率对「杀跌日」的预警提前量
"""
import glob
import json
import os
import sys

import numpy as np

PROJ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(PROJ, "out")


# 1) 由十年日线聚合出每日宽度读数 -------------------------------------------
def build_daily():
    cache = os.path.join(OUT, "hmm_daily.csv")
    if os.path.exists(cache):
        rows = [l.strip().split(",") for l in open(cache, encoding="utf-8") if l.strip()]
        dates = [r[0] for r in rows]
        arr = np.array([[float(x) for x in r[1:]] for r in rows])
        return dates, arr  # cols: lu, ld, med, upr, n

    per_day = {}
    for path in sorted(glob.glob(os.path.join(PROJ, "data", "hist10", "shard_*.jsonl"))):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                o = json.loads(line)
                for r in o["rows"]:
                    try:
                        d, close, pre = r[0], float(r[4]), float(r[5])
                    except (ValueError, IndexError):
                        continue
                    if pre <= 0 or close <= 0:
                        continue
                    chg = close / pre - 1.0
                    rec = per_day.get(d)
                    if rec is None:
                        rec = per_day[d] = [[], 0, 0]
                    rec[0].append(chg)
                    if chg >= 0.098:
                        rec[1] += 1
                    elif chg <= -0.098:
                        rec[2] += 1

    dates, rows = [], []
    for d in sorted(per_day):
        chgs, lu, ld = per_day[d]
        a = np.array(chgs, dtype=np.float64)
        if a.size < 500:
            continue
        dates.append(d)
        rows.append([lu, ld, float(np.median(a)) * 100.0, float((a > 0).mean()), a.size])
    arr = np.array(rows, dtype=np.float64)
    os.makedirs(OUT, exist_ok=True)
    with open(cache, "w", encoding="utf-8") as f:
        for d, r in zip(dates, arr):
            f.write("%s,%.6f,%.6f,%.6f,%.6f,%.0f\n" % (d, r[0], r[1], r[2], r[3], r[4]))
    return dates, arr


# 2) 高斯 HMM：Baum-Welch（缩放版）-----------------------------------------
def _emission(x, mu, var):
    # x: (T,D)  mu/var: (K,D) -> (T,K)
    d = x.shape[1]
    return np.exp(-0.5 * (np.sum(np.log(2 * np.pi * var), axis=1)[None, :]
                          + np.sum((x[:, None, :] - mu[None, :, :]) ** 2 / var[None, :, :], axis=2)))


def _fb(x, pi, A, mu, var):
    T = x.shape[0]
    K = pi.size
    B = _emission(x, mu, var) + 1e-300
    alpha = np.zeros((T, K))
    c = np.zeros(T)
    alpha[0] = pi * B[0]
    c[0] = alpha[0].sum()
    alpha[0] /= c[0]
    for t in range(1, T):
        alpha[t] = (alpha[t - 1] @ A) * B[t]
        c[t] = alpha[t].sum()
        if c[t] <= 0:
            c[t] = 1e-300
        alpha[t] /= c[t]
    beta = np.ones((T, K))
    for t in range(T - 2, -1, -1):
        beta[t] = (A @ (B[t + 1] * beta[t + 1])) / c[t + 1]
    gamma = alpha * beta
    gamma /= gamma.sum(axis=1, keepdims=True)
    ll = np.log(c).sum()
    return gamma, alpha, beta, B, c, ll


def fit_hmm(x, K=3, seed=0, iters=160, var_floor=1e-2):
    rng = np.random.default_rng(seed)
    T, D = x.shape
    # 初始化：按第一主成分分位切三段
    order = np.argsort(x[:, 0] + 0.5 * x[:, 1])
    seg = np.array_split(order, K)
    mu = np.array([x[s].mean(axis=0) for s in seg])
    var = np.array([x[s].var(axis=0) for s in seg]) + var_floor
    pi = np.full(K, 1.0 / K)
    A = np.full((K, K), 0.9 / (K - 1))
    np.fill_diagonal(A, 0.1)
    A += rng.normal(0, 0.001, A.shape).clip(min=0)
    A /= A.sum(axis=1, keepdims=True)

    prev = -np.inf
    for _ in range(iters):
        gamma, alpha, beta, B, c, ll = _fb(x, pi, A, mu, var)
        if ll - prev < 1e-5 and _ > 10:
            break
        prev = ll
        # xi
        xi_sum = np.zeros((K, K))
        for t in range(T - 1):
            m = (alpha[t][:, None] * A) * (B[t + 1] * beta[t + 1])[None, :]
            s = m.sum()
            if s > 0:
                xi_sum += m / s
        pi = gamma[0] / gamma[0].sum()
        A = xi_sum / xi_sum.sum(axis=1, keepdims=True)
        A = np.clip(A, 1e-6, None)
        A /= A.sum(axis=1, keepdims=True)
        w = gamma.sum(axis=0)
        mu = (gamma.T @ x) / w[:, None]
        var = np.array([(gamma[:, k][:, None] * (x - mu[k]) ** 2).sum(axis=0) / w[k] for k in range(K)])
        var = np.clip(var, var_floor, None)
    return dict(pi=pi, A=A, mu=mu, var=var, ll=ll), gamma


def main():
    dates, arr = build_daily()
    lu, ld, med, upr, n = arr.T
    print("样本：%d 个交易日  %s → %s" % (len(dates), dates[0], dates[-1]))
    print("涨停 中位%.0f  P90=%.0f  P99=%.0f" % (np.median(lu), np.percentile(lu, 90), np.percentile(lu, 99)))
    print("跌停 中位%.0f  P90=%.0f  P99=%.0f" % (np.median(ld), np.percentile(ld, 90), np.percentile(ld, 99)))

    feats = np.column_stack([np.log1p(lu), np.log1p(ld), med, upr])
    names = ["log 涨停", "log 跌停", "中位涨幅", "上涨占比"]

    # 训练/测试切分
    cut = 2022
    idx_tr = np.array([i for i, d in enumerate(dates) if int(d[:4]) < cut])
    idx_te = np.array([i for i, d in enumerate(dates) if int(d[:4]) >= cut])
    mu0, sd0 = feats[idx_tr].mean(axis=0), feats[idx_tr].std(axis=0)
    z = (feats - mu0) / sd0

    best = None
    for seed in range(6):
        model, gamma = fit_hmm(z[idx_tr], K=3, seed=seed)
        if best is None or model["ll"] > best[0]["ll"]:
            best = (model, gamma, seed)
    model, gamma_tr, seed = best
    print("\n最优 seed=%d  训练 loglik=%.1f" % (seed, model["ll"]))

    # 用训练参数在测试集上前向-后向（不重估参数）
    gamma_te, *_ , ll_te = _fb(z[idx_te], model["pi"], model["A"], model["mu"], model["var"])
    print("测试集 loglik=%.1f  平均每期 %.3f" % (ll_te, ll_te / len(idx_te)))

    # 状态画像（还原到原始量纲）
    K = 3
    print("\n状态画像（训练集）：")
    for k in range(K):
        m = model["mu"][k] * sd0 + mu0
        occ = gamma_tr[:, k].mean()
        dur = 1.0 / max(1e-6, 1 - model["A"][k, k])
        print("  S%d 占 %.1f%%  平均停留 %.1f 日  涨停≈%.0f 跌停≈%.0f 中位≈%+.2f%% 上涨占比≈%.0f%%"
              % (k, occ * 100, dur, np.expm1(m[0]), np.expm1(m[1]), m[2], m[3] * 100))
    print("\n转移矩阵：")
    for k in range(K):
        print("  S%d → " % k + "  ".join("%.3f" % v for v in model["A"][k]))

    # 压力态 = 跌停数最高（还原量纲后）
    raw_mu = np.array([model["mu"][k] * sd0 + mu0 for k in range(K)])
    stress = int(np.argmax(raw_mu[:, 1]))
    print("\n压力态 = S%d（跌停数最高）" % stress)

    # 杀跌日（本数据集口径）：跌停家数 >= 30
    kill = ld >= 30
    print("\n杀跌日（跌停≥30）：%d 天，占 %.1f%%" % (kill.sum(), kill.mean() * 100))

    def stats(gamma_all, idx, label):
        p = gamma_all[:, stress]
        km = kill[idx]
        print("\n[%s] 压力态概率 P(stress)：" % label)
        print("  杀跌日均值 %.2f   非杀跌日均值 %.2f" % (p[km].mean(), p[~km].mean()))
        for thr in (0.5, 0.6, 0.7, 0.8):
            alarm = p >= thr
            print("  阈值 %.2f：杀跌日当天命中 %.0f%%，非杀跌日误报 %.1f%%"
                  % (thr, alarm[km].mean() * 100, alarm[~km].mean() * 100))
        return p

    p_te = stats(gamma_te, idx_te, "样本外 2022-2026")

    # 提前量：每个杀跌「开始日」（前一日非杀跌）前 N 日是否已报警
    print("\n[提前量] 杀跌起始日之前是否已亮灯（样本外，阈值 0.6）：")
    alarm = p_te >= 0.6
    kull = kill[idx_te]
    starts = [i for i in range(1, len(kull)) if kull[i] and not kull[i - 1]]
    for lead in (0, 1, 2, 3, 5):
        hit = 0
        for s in starts:
            lo = max(0, s - lead)
            if alarm[lo:s + 1].any():
                hit += 1
        print("  提前 %d 日窗口内亮灯：%d/%d = %.0f%%" % (lead, hit, len(starts), 100.0 * hit / max(1, len(starts))))

    # 与硬规则的一致性：硬规则当天判定的「杀跌」与 HMM 当天亮灯
    hard = ld >= 30
    agree = ((hard[idx_te]) & (alarm)).sum()
    print("\n样本外一致性：硬规则杀跌 %d 天，其中 HMM 同时亮灯 %d 天（%.0f%%）"
          % (hard[idx_te].sum(), agree, 100.0 * agree / max(1, hard[idx_te].sum())))

    # 存结果
    res = dict(dates=dates, lu=lu.tolist(), ld=ld.tolist(), med=med.tolist(),
               upr=upr.tolist(), p_stress=[None] * len(dates), stress=stress)
    for i, g in zip(idx_tr, gamma_tr):
        res["p_stress"][i] = float(g[stress])
    for i, g in zip(idx_te, gamma_te):
        res["p_stress"][i] = float(g[stress])
    with open(os.path.join(OUT, "hmm_state.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False)
    print("\n已存 out/hmm_state.json")


if __name__ == "__main__":
    main()
