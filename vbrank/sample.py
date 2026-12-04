"""Generate a synthetic season (fictional teams) for developing and demoing the site.

Nothing here is real data. Team names and conferences are invented.
"""
from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

from .data import Match, write_matches

CONFERENCES = ["Lakeshore", "Prairie", "Summit", "Tidewater", "Heartland",
               "Frontier", "Bayou", "Granite", "Redwood", "Keystone"]

PLACES = [
    "Ashford", "Bellmont", "Brightwater", "Cedar Hollow", "Clearbrook", "Copperton", "Crestview",
    "Dunmore", "Eastvale", "Elmhurst Bay", "Fairhaven", "Fallowmere", "Glenrock", "Greywell",
    "Harlow", "Hawthorne", "Highbridge", "Ironwood", "Juniper Falls", "Kingsbury", "Lakemont",
    "Larkspur", "Linden", "Marblehead", "Meadowlark", "Millbrook", "Northgate", "Oakridge",
    "Pinecrest", "Port Alder", "Quarry Hill", "Ravenna", "Redcliff", "Riverbend", "Rosedale",
    "Saltmarsh", "Shadow Lake", "Silverton", "Southport", "Stonebridge", "Sunvale", "Thornbury",
    "Timberline", "Valewood", "Westbrook", "Whitfield", "Willowmere", "Wrenfield", "Yarrow",
    "Zephyr Point", "Amberly", "Blackwater", "Calder", "Driftwood", "Emberton", "Foxhollow",
    "Galeston", "Halcyon", "Indigo Bay", "Jasper Ridge",
]
SUFFIXES = ["State", "University", "Tech", "College"]


def _team_names(n: int, rng: random.Random) -> list[str]:
    names = set()
    while len(names) < n:
        p = rng.choice(PLACES)
        s = rng.choice(SUFFIXES + [""] * 2)
        names.add(f"{p} {s}".strip())
    return sorted(names)


def _sim_set(p: float, target: int, rng: random.Random) -> tuple[int, int]:
    a = b = 0
    while True:
        if rng.random() < p:
            a += 1
        else:
            b += 1
        if (a >= target or b >= target) and abs(a - b) >= 2:
            return a, b


def _sim_match(p: float, rng: random.Random) -> list[tuple[int, int]]:
    sets, wa, wb = [], 0, 0
    while wa < 3 and wb < 3:
        s = _sim_set(p, 15 if wa + wb == 4 else 25, rng)
        sets.append(s)
        if s[0] > s[1]:
            wa += 1
        else:
            wb += 1
    return sets


def _round_robin(teams: list[str]) -> list[list[tuple[str, str]]]:
    t = list(teams)
    if len(t) % 2:
        t.append(None)
    n = len(t)
    rounds = []
    for r in range(n - 1):
        pairs = []
        for i in range(n // 2):
            a, b = t[i], t[n - 1 - i]
            if a and b:
                pairs.append((a, b) if r % 2 == 0 else (b, a))
        rounds.append(pairs)
        t = [t[0]] + [t[-1]] + t[1:-1]
    return rounds


def generate(out_dir: Path, seed: int = 7, season: int = 2026, as_of: str | None = None,
             teams_per_conf: int = 12) -> None:
    rng = random.Random(seed)
    as_of = as_of or f"{season}-11-08"
    names = _team_names(len(CONFERENCES) * teams_per_conf, rng)
    rng.shuffle(names)
    conf_of, strength, off, dfn = {}, {}, {}, {}
    for ci, c in enumerate(CONFERENCES):
        conf_mean = rng.gauss(0, 0.12)
        for t in names[ci * teams_per_conf:(ci + 1) * teams_per_conf]:
            conf_of[t] = c
            s = conf_mean + rng.gauss(0, 0.18)
            strength[t] = s
            off[t] = 0.18 * s + rng.gauss(0, 0.02)
            dfn[t] = -0.18 * s + rng.gauss(0, 0.02)
    hca = 0.05

    matches: list[Match] = []

    def play(d: date, h: str, a: str, neutral: bool) -> None:
        m = Match(date=d.isoformat(), home=h, away=a, neutral=neutral)
        if m.date <= as_of:
            p = 1 / (1 + math.exp(-(strength[h] - strength[a] + (0 if neutral else hca))))
            m.sets = _sim_match(p, rng)
            n_sets = len(m.sets)
            share = m.home_points / (m.home_points + m.away_points)
            for side, (att, opp, sgn) in {"home": (h, a, 1), "away": (a, h, -1)}.items():
                ta = max(20, int(rng.gauss(36 * n_sets, 6)))
                hit = (0.215 + off[att] + dfn[opp] + (0 if neutral else 0.01 * sgn)
                       + 0.35 * sgn * (share - p) + rng.gauss(0, 0.045))
                err_rate = max(0.06, rng.gauss(0.16, 0.025) - 0.15 * (hit - 0.215))
                e = int(round(ta * err_rate))
                k = max(0, int(round(hit * ta)) + e)
                box = {"k": k, "e": e, "ta": ta,
                       "ace": max(0, int(rng.gauss(1.4 * n_sets, 1.5))),
                       "se": max(0, int(rng.gauss(2.0 * n_sets, 1.5))),
                       "blk": max(0, int(rng.gauss(2.0 * n_sets, 1.5))),
                       "dig": max(0, int(rng.gauss(14 * n_sets, 4)))}
                setattr(m, f"{side}_box", box)
        matches.append(m)

    # Non-conference: four tournament weekends, three matches each.
    start = date(season, 8, 28)
    for wk in range(4):
        for day in range(3):
            d = start + timedelta(days=7 * wk + day)
            pool = list(names)
            rng.shuffle(pool)
            for i in range(0, len(pool) - 1, 2):
                h, a = pool[i], pool[i + 1]
                play(d, h, a, neutral=rng.random() < 0.4)

    # Conference: double round robin, two matches per week (Fri/Sat).
    conf_start = date(season, 9, 25)
    for c in CONFERENCES:
        members = [t for t in names if conf_of[t] == c]
        rounds = _round_robin(members)
        rounds = rounds + [[(b, a) for a, b in rd] for rd in rounds]
        for ri, rd in enumerate(rounds):
            d = conf_start + timedelta(days=7 * (ri // 2) + (ri % 2))
            for h, a in rd:
                play(d, h, a, neutral=False)

    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "teams.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "conference"])
        for t in sorted(names):
            w.writerow([t, conf_of[t]])
    write_matches(out_dir / "matches.csv", sorted(matches, key=lambda m: (m.date, m.home)))
    (out_dir / "SAMPLE").write_text(
        f"Synthetic season (seed {seed}): fictional teams and simulated results, for demo only.\n")
    with open(out_dir / "true_strength.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "logit_strength"])
        for t in sorted(names):
            w.writerow([t, round(strength[t], 4)])
