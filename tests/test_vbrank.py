import csv
import json
import random

import numpy as np
import pytest

from vbrank import model
from vbrank.build import build
from vbrank.sample import _sim_set, generate


def test_even_matchup_is_coin_flip():
    assert model.set_win_prob(0.5) == pytest.approx(0.5)
    assert model.match_win_prob(0.5) == pytest.approx(0.5)
    assert sum(model.match_outcomes(0.53).values()) == pytest.approx(1.0)


def test_set_prob_matches_simulation():
    rng = random.Random(1)
    p, n = 0.54, 40000
    wins = sum(1 for _ in range(n) if (lambda s: s[0] > s[1])(_sim_set(p, 25, rng)))
    assert wins / n == pytest.approx(model.set_win_prob(p), abs=0.01)


def test_match_prob_amplifies_rally_edge():
    # A small rally edge becomes a large match edge.
    assert model.match_win_prob(0.55) > 0.8
    assert model.match_win_prob(0.45) == pytest.approx(1 - model.match_win_prob(0.55))


def test_build_recovers_true_strength(tmp_path):
    data = tmp_path / "data"
    generate(data, seed=3)
    meta = build(data, tmp_path / "out")
    ratings = json.loads((tmp_path / "out" / "ratings.json").read_text())
    truth = {r["team"]: float(r["logit_strength"]) for r in csv.DictReader(open(data / "true_strength.csv"))}
    fit = {t["team"]: t["r"] for t in ratings["teams"]}
    corr = np.corrcoef([truth[t] for t in truth], [fit[t] for t in truth])[0, 1]
    assert corr > 0.95
    assert 0.0 < meta["hca_logit"] < 0.12
    assert meta["sample"] is True
    ranks = sorted(t["rk"]["adjpm"] for t in ratings["teams"])
    assert ranks == list(range(1, len(ranks) + 1))


def test_current_season_rolls_over_in_july():
    from datetime import date
    from vbrank.__main__ import current_season
    assert current_season(date(2026, 12, 5)) == 2026
    assert current_season(date(2027, 3, 1)) == 2026
    assert current_season(date(2027, 8, 1)) == 2027
