"""Volleyball scoring math: rally -> set -> match probabilities.

Under rally scoring every rally produces a point, so a matchup can be summarised
by p = probability that team A wins a rally. Treating rallies as independent
(ignoring who serves) gives exact set and match probabilities via a small DP.
"""
from __future__ import annotations

import math
from functools import lru_cache


def sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def logit(p: float) -> float:
    return math.log(p / (1.0 - p))


def point_margin_per_100(logit_diff: float) -> float:
    """Expected point margin per 100 rallies for a given logit-strength edge."""
    return 100.0 * (2.0 * sigmoid(logit_diff) - 1.0)


@lru_cache(maxsize=4096)
def _set_win(p: float, target: int) -> float:
    q = 1.0 - p
    # P(reaching score a-b) for a, b < target via DP; then finish.
    reach = [[0.0] * (target + 1) for _ in range(target + 1)]
    reach[0][0] = 1.0
    win = 0.0
    for a in range(target):
        for b in range(target):
            r = reach[a][b]
            if r == 0.0:
                continue
            if a == target - 1 and b == target - 1:
                # Deuce: must win by two. P(win from tie) = p^2 / (p^2 + q^2)
                win += r * (p * p) / (p * p + q * q)
                continue
            # A wins the rally
            if a + 1 == target:
                win += r * p
            else:
                reach[a + 1][b] += r * p
            # B wins the rally
            if b + 1 < target:
                reach[a][b + 1] += r * q
    return win


def set_win_prob(p: float, target: int = 25) -> float:
    """P(team A wins a set to `target`, win by 2) given rally-win prob p."""
    p = min(max(p, 1e-9), 1 - 1e-9)
    return _set_win(round(p, 6), target)


def match_outcomes(p: float) -> dict[str, float]:
    """Distribution of best-of-five results from team A's perspective.

    Sets 1-4 are played to 25, the deciding fifth set to 15.
    Returns keys "3-0","3-1","3-2","2-3","1-3","0-3".
    """
    s = set_win_prob(p, 25)
    s5 = set_win_prob(p, 15)
    t = 1.0 - s
    out = {
        "3-0": s ** 3,
        "3-1": 3 * s ** 3 * t,
        "0-3": t ** 3,
        "1-3": 3 * t ** 3 * s,
    }
    two_two = 6 * s * s * t * t
    out["3-2"] = two_two * s5
    out["2-3"] = two_two * (1.0 - s5)
    return {k: out[k] for k in ("3-0", "3-1", "3-2", "2-3", "1-3", "0-3")}


def match_win_prob(p: float) -> float:
    o = match_outcomes(p)
    return o["3-0"] + o["3-1"] + o["3-2"]
