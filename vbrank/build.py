"""Fit ratings and write the JSON files the static site reads."""
from __future__ import annotations

import csv
import json
import math
import shutil
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from . import model
from .data import Match, load_matches, load_teams, slugify
from .ratings import fit_attack, fit_points


def _rank(values: dict[str, float | None], descending: bool) -> dict[str, int]:
    items = [(t, v) for t, v in values.items() if v is not None]
    items.sort(key=lambda kv: kv[1], reverse=descending)
    return {t: i + 1 for i, (t, _) in enumerate(items)}


def _mean(xs: list[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def _point_p(r: dict[str, float], hca: float, home: str, away: str, neutral: bool) -> float:
    return model.sigmoid(r[home] - r[away] + (0.0 if neutral else hca))


def build(data_dir: Path, out_dir: Path, half_life_days: float | None = None) -> dict:
    teams_conf = load_teams(data_dir / "teams.csv")
    matches = load_matches(data_dir / "matches.csv")
    unknown = {t for m in matches for t in (m.home, m.away)} - set(teams_conf)
    if unknown:
        raise SystemExit(f"matches.csv references teams missing from teams.csv: {sorted(unknown)[:10]}")
    teams = sorted(teams_conf)
    played = [m for m in matches if m.played]
    if not played:
        raise SystemExit("no played matches found")

    pf = fit_points(teams, matches, half_life_days=half_life_days)
    af = fit_attack(teams, matches, half_life_days=half_life_days)
    r, hca = pf.rating, pf.hca

    adjpm = {t: model.point_margin_per_100(r[t]) for t in teams}

    # Per-team accumulators
    acc = {t: {"w": 0, "l": 0, "cw": 0, "cl": 0, "xw": 0.0, "opps": [], "nc_opps": [],
               "pf": 0, "pa": 0, "sw": 0, "sl": 0} for t in teams}

    games_out = []
    for m in matches:
        conf_game = teams_conf[m.home] == teams_conf[m.away]
        pp = _point_p(r, hca, m.home, m.away, m.neutral)
        outcomes = model.match_outcomes(pp)
        g = {
            "date": m.date, "home": m.home, "away": m.away, "neutral": m.neutral,
            "conf": conf_game, "played": m.played,
            **({"id": m.id} if m.id else {}), **({"venue": m.venue} if m.venue else {}),
            "p_point": round(pp, 4),
            "p_home": round(model.match_win_prob(pp), 4),
            "outcomes": {k: round(v, 4) for k, v in outcomes.items()},
        }
        if m.played:
            g["sets"] = [list(s) for s in m.sets]
            g["hs"], g["as"] = m.home_sets_won, m.away_sets_won
            g["hp"], g["ap"] = m.home_points, m.away_points
            # single-match performance on the AdjPM scale
            share = min(max(m.home_points / (m.home_points + m.away_points), 0.02), 0.98)
            side = 0.0 if m.neutral else hca
            g["perf_home"] = round(model.point_margin_per_100(model.logit(share) + r[m.away] - side), 1)
            g["perf_away"] = round(model.point_margin_per_100(-model.logit(share) + r[m.home] + side), 1)
            if m.home_box and m.away_box:
                g["box"] = {"home": m.home_box, "away": m.away_box}
            for t, o, won, sw, sl, pts_f, pts_a, xw in (
                (m.home, m.away, m.home_won, m.home_sets_won, m.away_sets_won, m.home_points, m.away_points, g["p_home"]),
                (m.away, m.home, not m.home_won, m.away_sets_won, m.home_sets_won, m.away_points, m.home_points, 1 - g["p_home"]),
            ):
                a = acc[t]
                a["w" if won else "l"] += 1
                if conf_game:
                    a["cw" if won else "cl"] += 1
                else:
                    a["nc_opps"].append(o)
                a["opps"].append(o)
                a["xw"] += xw
                a["sw"] += sw
                a["sl"] += sl
                a["pf"] += pts_f
                a["pa"] += pts_a
        games_out.append(g)

    rows = {}
    for t in teams:
        a = acc[t]
        gp = a["w"] + a["l"]
        rows[t] = {
            "team": t, "slug": slugify(t), "conf": teams_conf[t],
            "w": a["w"], "l": a["l"], "cw": a["cw"], "cl": a["cl"],
            "sw": a["sw"], "sl": a["sl"], "pf": a["pf"], "pa": a["pa"],
            "adjpm": round(adjpm[t], 2),
            "r": round(r[t], 4),
            "adj_o": round(af.adj_o[t], 4) if af else None,
            "adj_d": round(af.adj_d[t], 4) if af else None,
            "luck": round((a["w"] - a["xw"]) / gp, 3) if gp else None,
            "sos": round(_mean([adjpm[o] for o in a["opps"]]), 2) if a["opps"] else None,
            "ncsos": round(_mean([adjpm[o] for o in a["nc_opps"]]), 2) if a["nc_opps"] else None,
            "opp_o": round(_mean([af.adj_o[o] for o in a["opps"]]), 4) if (af and a["opps"]) else None,
            "opp_d": round(_mean([af.adj_d[o] for o in a["opps"]]), 4) if (af and a["opps"]) else None,
        }

    rank_spec = {"adjpm": True, "adj_o": True, "adj_d": False, "luck": True,
                 "sos": True, "ncsos": True, "opp_o": True, "opp_d": False}
    for key, desc in rank_spec.items():
        ranks = _rank({t: rows[t][key] for t in teams}, desc)
        for t in teams:
            rows[t].setdefault("rk", {})[key] = ranks.get(t)

    team_list = sorted(rows.values(), key=lambda x: x["rk"]["adjpm"])
    marker = data_dir / "SAMPLE"
    meta = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "as_of": max(m.date for m in played),
        "season": date.fromisoformat(max(m.date for m in played)).year,
        "teams": len(teams),
        "matches_played": len(played),
        "matches_scheduled": len(matches) - len(played),
        "hca_logit": round(hca, 4),
        "hca_pm": round(model.point_margin_per_100(hca), 2),
        "hit_mu": round(af.mu, 4) if af else None,
        "hit_hca": round(af.hca, 4) if af else None,
        "sample": marker.exists(),
        "sample_note": marker.read_text().strip() if marker.exists() else None,
        "source": (data_dir / "SOURCE").read_text().strip() if (data_dir / "SOURCE").exists() else None,
        "players": (data_dir / "players.csv").exists(),
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "ratings.json").write_text(json.dumps({"meta": meta, "teams": team_list}, separators=(",", ":")))
    (out_dir / "games.json").write_text(json.dumps(games_out, separators=(",", ":")))
    write_player_boxes(data_dir / "players.csv", matches, out_dir / "box")
    return meta


PLAYER_FIELDS = ("number", "name", "pos", "starter", "sets", "k", "e", "ta", "ast", "ace", "se", "sa",
                 "dig", "ra", "rerr", "bs", "ba", "berr", "pts")


def _num(v: str) -> int | float:
    x = float(v or 0)
    return int(x) if x.is_integer() else x


def write_player_boxes(players_csv: Path, matches: list[Match], box_dir: Path) -> None:
    """Split players.csv into one JSON file per date: box/<date>.json -> {cols, games: {id: {home, away}}}."""
    if box_dir.exists():
        shutil.rmtree(box_dir)
    if not players_csv.exists():
        return
    date_of = {m.id: m.date for m in matches if m.id}
    by_date: dict[str, dict] = defaultdict(lambda: defaultdict(lambda: {"home": [], "away": []}))
    with open(players_csv, newline="") as fh:
        for r in csv.DictReader(fh):
            d = date_of.get(r["id"])
            if not d:
                continue
            row = [r[f] if f in ("number", "name", "pos") else _num(r[f]) for f in PLAYER_FIELDS]
            by_date[d][r["id"]][r["side"]].append(row)
    box_dir.mkdir(parents=True, exist_ok=True)
    for d, games in by_date.items():
        (box_dir / f"{d}.json").write_text(json.dumps({"cols": PLAYER_FIELDS, "games": games}, separators=(",", ":")))
