"""Opponent- and venue-adjusted team ratings.

Two models are fit, both by penalised (ridge) regression so that teams with few
games get pulled toward average instead of exploding:

1. Point model (the headline rating, analogous to KenPom's AdjEM).
   For each match, home points ~ Binomial(total rallies, p) with
       logit(p) = r_home - r_away + HCA * (not neutral)
   Fit with iteratively reweighted least squares. r is centred on the average
   team, then reported as AdjPM = expected point margin per 100 rallies vs an
   average D-I team on a neutral floor.

2. Attack model (AdjO / AdjD, analogous to adjusted offensive/defensive efficiency).
   Each team-match hitting percentage (K-E)/TA, weighted by attempts:
       hit% = mu + O_attacker + D_defender + HCA_hit * side
   AdjO = mu + O (hitting % vs an average defence), AdjD = mu + D
   (hitting % allowed to an average offence; lower is better).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np

from .data import Match


@dataclass
class PointFit:
    rating: dict[str, float]  # logit strength, centred at 0
    hca: float                # logit home-court advantage


@dataclass
class AttackFit:
    adj_o: dict[str, float]
    adj_d: dict[str, float]
    mu: float
    hca: float


def _recency_weights(matches: list[Match], half_life_days: float | None) -> np.ndarray:
    if not half_life_days:
        return np.ones(len(matches))
    last = max(date.fromisoformat(m.date) for m in matches)
    ages = np.array([(last - date.fromisoformat(m.date)).days for m in matches], dtype=float)
    return 0.5 ** (ages / half_life_days)


def fit_points(
    teams: list[str],
    matches: list[Match],
    ridge: float = 400.0,
    half_life_days: float | None = None,
    iters: int = 25,
) -> PointFit:
    """`ridge` is roughly 'how many rallies of average play' each team starts with."""
    played = [m for m in matches if m.played]
    idx = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    n_obs = len(played)
    X = np.zeros((n_obs, T + 1))
    y = np.zeros(n_obs)
    n = np.zeros(n_obs)
    for k, m in enumerate(played):
        X[k, idx[m.home]] = 1.0
        X[k, idx[m.away]] = -1.0
        X[k, T] = 0.0 if m.neutral else 1.0
        n[k] = m.home_points + m.away_points
        y[k] = m.home_points / n[k]
    rw = _recency_weights(played, half_life_days)

    beta = np.zeros(T + 1)
    penalty = np.full(T + 1, ridge * 0.25)  # 0.25 = p(1-p) at p=.5, scales ridge to rallies
    penalty[T] = 1e-6                        # leave HCA unpenalised
    for _ in range(iters):
        eta = X @ beta
        p = 1.0 / (1.0 + np.exp(-eta))
        w = n * p * (1 - p) * rw
        z = eta + (y - p) / (p * (1 - p))
        A = X.T @ (X * w[:, None]) + np.diag(penalty)
        b = X.T @ (w * z)
        new = np.linalg.solve(A, b)
        if np.max(np.abs(new - beta)) < 1e-9:
            beta = new
            break
        beta = new
    r = beta[:T] - beta[:T].mean()
    return PointFit(rating={t: float(r[i]) for t, i in idx.items()}, hca=float(beta[T]))


def fit_attack(
    teams: list[str],
    matches: list[Match],
    ridge: float = 300.0,
    half_life_days: float | None = None,
) -> AttackFit | None:
    """`ridge` is in attack attempts of shrinkage toward average."""
    rows = []
    rw_all = _recency_weights([m for m in matches if m.played], half_life_days)
    played = [m for m in matches if m.played]
    for m, rw in zip(played, rw_all):
        if not (m.home_box and m.away_box):
            continue
        side = 0.0 if m.neutral else 1.0
        for att, dfn, box, s in ((m.home, m.away, m.home_box, side), (m.away, m.home, m.away_box, -side)):
            if box["ta"] <= 0:
                continue
            rows.append((att, dfn, (box["k"] - box["e"]) / box["ta"], box["ta"] * rw, s))
    if not rows:
        return None
    idx = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    # columns: mu, O[0..T), D[0..T), hca
    X = np.zeros((len(rows), 2 * T + 2))
    y = np.zeros(len(rows))
    w = np.zeros(len(rows))
    for k, (att, dfn, hit, wt, s) in enumerate(rows):
        X[k, 0] = 1.0
        X[k, 1 + idx[att]] = 1.0
        X[k, 1 + T + idx[dfn]] = 1.0
        X[k, 2 * T + 1] = s
        y[k] = hit
        w[k] = wt
    penalty = np.full(2 * T + 2, float(ridge))
    penalty[0] = penalty[-1] = 1e-6
    A = X.T @ (X * w[:, None]) + np.diag(penalty)
    beta = np.linalg.solve(A, X.T @ (w * y))
    o = beta[1 : 1 + T]
    d = beta[1 + T : 1 + 2 * T]
    mu = beta[0] + o.mean() + d.mean()
    o -= o.mean()
    d -= d.mean()
    return AttackFit(
        adj_o={t: float(mu + o[i]) for t, i in idx.items()},
        adj_d={t: float(mu + d[i]) for t, i in idx.items()},
        mu=float(mu),
        hca=float(beta[-1]),
    )
