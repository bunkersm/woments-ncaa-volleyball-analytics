"""Loading the two input CSVs (teams + matches).

teams.csv   : team, conference
matches.csv : date, home, away, neutral, sets, plus optional box-score columns
              home_k, home_e, home_ta, home_ace, home_se, home_blk, home_dig
              away_k, away_e, away_ta, away_ace, away_se, away_blk, away_dig

Optional per-team extras (same home_/away_ prefixes): pts, ast, sa (serve attempts),
ra (reception attempts), rerr (reception errors), bs (block solos), ba (block assists),
berr (blocking errors). Optional match columns: id (ncaa.com contest id), venue.

`sets` holds space-separated set scores from the HOME team's perspective,
e.g. "25-21 22-25 25-18 25-23". An empty `sets` means the match is scheduled
but not yet played. For neutral-site matches "home" is just the listed first team.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

BOX_FIELDS = ("k", "e", "ta", "ace", "se", "blk", "dig")
BOX_EXTRA = ("pts", "ast", "sa", "ra", "rerr", "bs", "ba", "berr")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@dataclass
class Match:
    date: str
    home: str
    away: str
    neutral: bool
    sets: list[tuple[int, int]] = field(default_factory=list)
    home_box: dict[str, int] | None = None
    away_box: dict[str, int] | None = None
    id: str = ""
    venue: str = ""

    @property
    def played(self) -> bool:
        return bool(self.sets)

    @property
    def home_points(self) -> int:
        return sum(h for h, _ in self.sets)

    @property
    def away_points(self) -> int:
        return sum(a for _, a in self.sets)

    @property
    def home_sets_won(self) -> int:
        return sum(1 for h, a in self.sets if h > a)

    @property
    def away_sets_won(self) -> int:
        return sum(1 for h, a in self.sets if a > h)

    @property
    def home_won(self) -> bool:
        return self.home_sets_won > self.away_sets_won


def _parse_sets(s: str) -> list[tuple[int, int]]:
    out = []
    for part in s.split():
        h, a = part.split("-")
        out.append((int(h), int(a)))
    return out


def _parse_box(row: dict[str, str], side: str) -> dict[str, int] | None:
    vals = {}
    for f in BOX_FIELDS:
        v = (row.get(f"{side}_{f}") or "").strip()
        if v == "":
            return None
        vals[f] = int(v)
    for f in BOX_EXTRA:
        v = (row.get(f"{side}_{f}") or "").strip()
        if v != "":
            vals[f] = int(v)
    return vals


def load_teams(path: Path) -> dict[str, str]:
    with open(path, newline="") as fh:
        return {r["team"].strip(): r["conference"].strip() for r in csv.DictReader(fh)}


def load_matches(path: Path) -> list[Match]:
    matches = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh):
            sets = _parse_sets(r.get("sets", "") or "")
            matches.append(
                Match(
                    date=r["date"].strip(),
                    home=r["home"].strip(),
                    away=r["away"].strip(),
                    neutral=(r.get("neutral", "0").strip() in ("1", "true", "True", "Y")),
                    sets=sets,
                    home_box=_parse_box(r, "home") if sets else None,
                    away_box=_parse_box(r, "away") if sets else None,
                    id=(r.get("id") or "").strip(),
                    venue=(r.get("venue") or "").strip(),
                )
            )
    matches.sort(key=lambda m: m.date)
    return matches


def write_matches(path: Path, matches: list[Match]) -> None:
    cols = ["date", "home", "away", "neutral", "sets"]
    cols += [f"home_{f}" for f in BOX_FIELDS] + [f"away_{f}" for f in BOX_FIELDS]
    cols += ["id", "venue"] + [f"{side}_{f}" for side in ("home", "away") for f in BOX_EXTRA]
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(cols)
        for m in matches:
            row = [m.date, m.home, m.away, int(m.neutral), " ".join(f"{h}-{a}" for h, a in m.sets)]
            for box in (m.home_box, m.away_box):
                row += [box[f] if box else "" for f in BOX_FIELDS]
            row += [m.id, m.venue]
            for box in (m.home_box, m.away_box):
                row += [box.get(f, "") if box else "" for f in BOX_EXTRA]
            w.writerow(row)
