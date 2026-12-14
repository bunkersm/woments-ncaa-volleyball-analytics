"""Loader for NCAA women's volleyball results from ncaa.com's data service.

ncaa.com's scoreboard and game pages read from a GraphQL service at
sdataprod.ncaa.com using persisted queries (a query name plus a sha256 hash).
This module makes the same requests those pages make:

  GetContests_web                                -> the matches on one date
  GetGamecenterGameById_web                      -> set scores, venue, divisions
  NCAA_GetGamecenterTeamStatsVolleyballById_web  -> team box score
  NCAA_GetGamecenterBoxscoreVolleyballById_web   -> player box score

The service is undocumented and can change without notice. Hashes are
re-discovered from the live ncaa.com pages if the built-in ones stop working.
Every response for a finished match is cached on disk, so re-runs only fetch
new matches. Requests are rate limited; please keep it that way.
"""
from __future__ import annotations

import csv
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .data import Match, write_matches

GQL = "https://sdataprod.ncaa.com/"
SITE = "https://www.ncaa.com"
UA = "Mozilla/5.0 (compatible; vbrank volleyball ratings)"

Q_CONTESTS = "GetContests_web"
Q_GAME = "GetGamecenterGameById_web"
Q_STATS = "NCAA_GetGamecenterTeamStatsVolleyballById_web"
Q_BOX = "NCAA_GetGamecenterBoxscoreVolleyballById_web"

# Hashes observed on ncaa.com in December 2026. Refreshed automatically if rejected.
DEFAULT_HASHES = {
    Q_CONTESTS: "4bcb5e6432fa9da365c0c19af01b1f9015cc7eb5c21e7af2dba308784a166df7",
    Q_GAME: "2c2e7edcfaa2d5b13f0f52b5bb0cd33e4d5c851f43f16042a521c09ce49f04b6",
    Q_STATS: "9b4d5dcdc81e3df6a8388700f2d54c43a4cf9680ee85eab5b89e4c0e17bedbb2",
    Q_BOX: "4320484382257c2a7ac3be318db2dee09a7fb74029448825c285d5dbdda365ae",
}

CONFERENCE_NAMES = {
    "acc": "ACC", "america-east": "America East", "american": "American", "asun": "ASUN",
    "atlantic-10": "Atlantic 10", "big-12": "Big 12", "big-east": "Big East", "big-sky": "Big Sky",
    "big-south": "Big South", "big-ten": "Big Ten", "big-west": "Big West", "caa": "CAA",
    "cusa": "Conference USA", "horizon": "Horizon", "ivy-league": "Ivy League", "maac": "MAAC",
    "metro": "MAAC", "mac": "MAC", "meac": "MEAC", "mvc": "Missouri Valley", "mountain-west": "Mountain West",
    "nec": "NEC", "ovc": "OVC", "pac-12": "Pac-12", "patriot": "Patriot", "sec": "SEC", "socon": "SoCon",
    "southland": "Southland", "swac": "SWAC", "summit-league": "Summit League", "sun-belt": "Sun Belt",
    "wac": "WAC", "wcc": "WCC", "uac-": "UAC", "uac": "UAC", "dii-independent": "Independent",
    "di-independent": "Independent", "independent": "Independent",
}


def conference_name(seo: str) -> str:
    seo = seo or ""
    return CONFERENCE_NAMES.get(seo) or seo.replace("-", " ").title().strip() or "Independent"


class PersistedQueryError(RuntimeError):
    pass


class Client:
    def __init__(self, cache_dir: Path, delay: float = 0.25, verbose: bool = True):
        self.cache_dir = cache_dir
        self.delay = delay
        self.verbose = verbose
        self.hashes = dict(DEFAULT_HASHES)
        self._last = 0.0
        self._lock = threading.Lock()
        self.requests = 0
        self.retries = 0
        self.refreshed: set[str] = set()

    # ---- HTTP ----
    def _throttle(self) -> None:
        # Requests may run on several threads; space their *starts* at least `delay` apart.
        with self._lock:
            now = time.monotonic()
            start = max(now, self._last + self.delay)
            self._last = start
        if start > now:
            time.sleep(start - now)

    def _get(self, url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json, text/html"})
        for attempt in range(5):
            self._throttle()
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    self.requests += 1
                    return r.read()
            except urllib.error.HTTPError as e:
                # 4xx other than "too many requests" won't get better by retrying.
                if e.code < 500 and e.code != 429:
                    raise
                err = e
            except (OSError, http.client.HTTPException) as e:
                # Timeouts, dropped or reset connections, truncated responses.
                err = e
            self.retries += 1
            if self.verbose:
                print(f"  retrying after {type(err).__name__} (attempt {attempt + 1})", flush=True)
            time.sleep(2 ** attempt * 2)
        raise RuntimeError(f"giving up on {url}: {err}")

    def query(self, name: str, variables: dict) -> dict:
        def url() -> str:
            ext = json.dumps({"persistedQuery": {"version": 1, "sha256Hash": self.hashes[name]}}, separators=(",", ":"))
            qs = urllib.parse.urlencode({"meta": name, "extensions": ext,
                                         "variables": json.dumps(variables, separators=(",", ":"))})
            return f"{GQL}?{qs}"

        for _ in range(2):
            body = json.loads(self._get(url()))
            errs = body.get("errors") or []
            if any("PersistedQueryNotFound" in json.dumps(e) for e in errs):
                if name in self.refreshed:
                    raise PersistedQueryError(f"{name}: hash rejected even after refreshing from ncaa.com")
                self.refresh_hashes(variables.get("id") or variables.get("contestId"))
                self.refreshed.add(name)
                continue
            if errs and not body.get("data"):
                raise RuntimeError(f"{name} {variables}: {errs}")
            return body["data"]
        raise PersistedQueryError(name)

    def refresh_hashes(self, game_id: str | None = None) -> None:
        """Re-read persisted-query hashes from the live ncaa.com pages."""
        found = {}
        pages = [f"{SITE}/game/{game_id}/team-stats"] if game_id else [f"{SITE}/scoreboard/volleyball-women/d1"]
        for page in pages:
            html = urllib.parse.unquote(self._get(page).decode("utf-8", "replace"))
            html = html.replace("\\/", "/").replace("\\u0026", "&")
            for name, h in re.findall(r'"((?:NCAA_)?Get\w+_web)":"([0-9a-f]{64})"', html):
                found[name] = h
            for name, h in re.findall(r'meta=((?:NCAA_)?Get\w+_web)&extensions=\{"persistedQuery":\{"version":1,"sha256Hash":"([0-9a-f]{64})"', html):
                found[name] = h
        if self.verbose:
            print(f"  refreshed {len(found)} query hashes from ncaa.com")
        self.hashes.update({k: v for k, v in found.items() if k in self.hashes})

    # ---- cached fetchers ----
    def _cached(self, kind: str, key: str, fetch, keep) -> dict:
        path = self.cache_dir / kind / f"{key}.json"
        if path.exists():
            return json.loads(path.read_text())
        data = fetch()
        if keep(data):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data, separators=(",", ":")))
        return data

    def contests(self, season: int, d: date) -> list[dict]:
        def fetch():
            return self.query(Q_CONTESTS, {"sportCode": "WVB", "division": 1, "seasonYear": season,
                                           "contestDate": d.strftime("%m/%d/%Y")})
        # Only cache days in the past whose matches are all settled.
        settled = lambda data: d < date.today() - timedelta(days=2) and all(
            c.get("gameState") in ("F", "C", "X") or c.get("statusCodeDisplay") in ("final", "canceled", "postponed")
            for c in data.get("contests") or [])
        return self._cached("contests", d.isoformat(), fetch, settled).get("contests") or []

    def game(self, contest_id: str) -> dict:
        fetch = lambda: self.query(Q_GAME, {"id": str(contest_id), "week": None, "staticTestEnv": None})
        final = lambda data: (data.get("contests") or [{}])[0].get("gameState") == "F"
        return (self._cached("game", str(contest_id), fetch, final).get("contests") or [{}])[0]

    def team_stats(self, contest_id: str) -> dict:
        fetch = lambda: self.query(Q_STATS, {"contestId": str(contest_id), "staticTestEnv": None})
        final = lambda data: (data.get("boxscore") or {}).get("status") == "F"
        return self._cached("stats", str(contest_id), fetch, final).get("boxscore") or {}

    def player_box(self, contest_id: str) -> dict:
        fetch = lambda: self.query(Q_BOX, {"contestId": str(contest_id), "staticTestEnv": None})
        final = lambda data: (data.get("boxscore") or {}).get("status") == "F"
        return self._cached("box", str(contest_id), fetch, final).get("boxscore") or {}


# ---- parsing ----
def _int(v) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


EXTRA_SOURCE = {"pts": "points", "ast": "assists", "sa": "serveAttempts", "ra": "receptionAttempts",
                "rerr": "receptionErrors", "bs": "blockSolos", "ba": "blockAssists", "berr": "blockingErrors"}
PLAYER_COLS = ("k", "e", "ta", "ast", "ace", "se", "sa", "dig", "ra", "rerr", "bs", "ba", "berr", "pts")
PLAYER_SOURCE = {"k": "kills", "e": "attackErrors", "ta": "attackAttempts", "ace": "serviceAces",
                 "se": "serviceErrors", "dig": "digs", **EXTRA_SOURCE}


def parse_players(box: dict) -> dict[str, list[dict]]:
    """Player lines by side: {"home": [...], "away": [...]}. Only players who appeared."""
    home_ids = {str(t.get("teamId")): bool(t.get("isHome")) for t in box.get("teams") or []}
    out: dict[str, list[dict]] = {}
    for tb in box.get("teamBoxscore") or []:
        side = home_ids.get(str(tb.get("teamId")))
        if side is None:
            continue
        rows = []
        for p in tb.get("playerStats") or []:
            if p.get("participated") is False:
                continue
            row = {"number": p.get("number") if p.get("number") is not None else "",
                   "name": " ".join(x for x in (p.get("firstName"), p.get("lastName")) if x).strip(),
                   "pos": p.get("position") or "", "starter": int(bool(p.get("starter"))),
                   "sets": _int(p.get("gamesPlayed")) or 0}
            for k in PLAYER_COLS:
                row[k] = _int(p.get(PLAYER_SOURCE[k])) or 0
            try:  # player points count half a point per block assist
                row["pts"] = round(float(p.get("points")), 1)
            except (TypeError, ValueError):
                pass
            if row["name"]:
                rows.append(row)
        out["home" if side else "away"] = rows
    return out if len(out) == 2 else {}


def parse_box(stats: dict) -> dict[str, dict[str, int]]:
    """Return {"home": box, "away": box} in the vbrank box format, or {} if incomplete."""
    home_ids = {str(t.get("teamId")): bool(t.get("isHome")) for t in stats.get("teams") or []}
    out = {}
    for tb in stats.get("teamBoxscore") or []:
        s = tb.get("teamStats") or {}
        box = {"k": _int(s.get("kills")), "e": _int(s.get("attackErrors")), "ta": _int(s.get("attackAttempts")),
               "ace": _int(s.get("serviceAces")), "se": _int(s.get("serviceErrors")),
               "blk": _int(s.get("totalBlocks")), "dig": _int(s.get("digs"))}
        if any(v is None for v in box.values()) or not box["ta"]:
            return {}
        for k, src in EXTRA_SOURCE.items():
            v = _int(s.get(src))
            if v is not None:
                box[k] = v
        side = home_ids.get(str(tb.get("teamId")))
        if side is None:
            return {}
        out["home" if side else "away"] = box
    return out if len(out) == 2 else {}


def parse_sets(game: dict) -> list[tuple[int, int]]:
    sets = []
    for ls in sorted(game.get("linescores") or [], key=lambda x: _int(x.get("period")) or 0):
        h, a = _int(ls.get("home")), _int(ls.get("visit"))
        if h is None or a is None or (h == 0 and a == 0):
            continue
        sets.append((h, a))
    return sets


@dataclass
class LoadReport:
    days: int = 0
    finals: int = 0
    kept: int = 0
    scheduled: int = 0
    non_d1: int = 0
    no_sets: int = 0
    no_box: int = 0
    no_players: int = 0
    bad_sets: int = 0


def load_season(season: int, out_dir: Path, cache_dir: Path, start: date | None = None,
                end: date | None = None, delay: float = 0.25, workers: int = 4,
                players: bool = True, verbose: bool = True) -> LoadReport:
    client = Client(cache_dir, delay=delay, verbose=verbose)
    start = start or date(season, 8, 15)
    end = end or min(date(season, 12, 31), date.today() + timedelta(days=10))
    rep = LoadReport()

    raw = []  # (date, contest, game|None, box, players)
    d = start
    while d <= end:
        contests = client.contests(season, d)
        rep.days += 1
        finals = [c for c in contests if c.get("gameState") == "F"]
        n_final = len(finals)
        fetch = lambda c: (client.game(c["contestId"]), parse_box(client.team_stats(c["contestId"])),
                           parse_players(client.player_box(c["contestId"])) if players else {})
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for c, (g, box, pl) in zip(finals, pool.map(fetch, finals)):
                raw.append((d, c, g, box, pl))
        for c in contests:
            if c.get("gameState") in ("P", "pre", None, ""):
                raw.append((d, c, None, {}, {}))
        if verbose and contests:
            print(f"  {d}: {len(contests)} matches ({n_final} final) · {client.requests} requests so far", flush=True)
        d += timedelta(days=1)

    # Which teams are Division I? The gamecenter record carries each team's division.
    division = {}
    names: dict[str, Counter] = defaultdict(Counter)
    confs: dict[str, Counter] = defaultdict(Counter)
    for _, c, g, _, _ in raw:
        for t in c.get("teams") or []:
            names[t["seoname"]][t.get("nameShort") or t["seoname"]] += 1
            if t.get("conferenceSeo"):
                confs[t["seoname"]][t["conferenceSeo"]] += 1
        for t in (g or {}).get("teams") or []:
            if t.get("division") is not None:
                division[t["seoname"]] = int(t["division"])
    d1 = {s for s, div in division.items() if div == 1}

    display = {}
    used = Counter()
    for seo in d1:
        nm = names[seo].most_common(1)[0][0]
        display[seo] = nm
        used[nm] += 1
    for seo in d1:
        if used[display[seo]] > 1:
            display[seo] = f"{display[seo]} ({seo})"

    # Home venue = the city a team most often hosts in; used to flag neutral sites.
    host_city: dict[str, Counter] = defaultdict(Counter)
    for _, c, g, _, _ in raw:
        if not g:
            continue
        loc = g.get("location") or {}
        home = next((t["seoname"] for t in g.get("teams") or [] if t.get("isHome")), None)
        if home and loc.get("city"):
            host_city[home][(loc.get("city"), loc.get("stateUsps"))] += 1

    matches: list[Match] = []
    player_rows: list[list] = []
    for d, c, g, box, pl in raw:
        teams = c.get("teams") or []
        home = next((t for t in teams if t.get("isHome")), None)
        away = next((t for t in teams if not t.get("isHome")), None)
        if not home or not away:
            continue
        hs, as_ = home["seoname"], away["seoname"]
        if g is None:
            if hs in d1 and as_ in d1:
                matches.append(Match(date=d.isoformat(), home=display[hs], away=display[as_], neutral=False))
                rep.scheduled += 1
            continue
        rep.finals += 1
        if hs not in d1 or as_ not in d1:
            rep.non_d1 += 1
            continue
        sets = parse_sets(g)
        if not sets:
            rep.no_sets += 1
            continue
        hw = sum(1 for h, a in sets if h > a)
        aw = len(sets) - hw
        if max(hw, aw) != 3 or (home.get("isWinner") and hw != 3):
            rep.bad_sets += 1
            continue
        loc = g.get("location") or {}
        city = (loc.get("city"), loc.get("stateUsps"))
        usual = host_city[hs].most_common(1)[0][0] if host_city[hs] else None
        neutral = bool(loc.get("city")) and usual is not None and city != usual
        if not box:
            rep.no_box += 1
        cid = str(c["contestId"])
        venue = ", ".join(x for x in (loc.get("venue"), loc.get("city"), loc.get("stateUsps")) if x)
        matches.append(Match(date=d.isoformat(), home=display[hs], away=display[as_], neutral=neutral,
                             sets=sets, home_box=box.get("home"), away_box=box.get("away"),
                             id=cid, venue=venue))
        if pl:
            for side in ("home", "away"):
                for r in pl[side]:
                    player_rows.append([cid, side] + [r[k] for k in ("number", "name", "pos", "starter", "sets")]
                                       + [r[k] for k in PLAYER_COLS])
        elif players:
            rep.no_players += 1
        rep.kept += 1

    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "teams.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["team", "conference"])
        for seo in sorted(d1, key=lambda s: display[s]):
            conf = conference_name(confs[seo].most_common(1)[0][0]) if confs[seo] else "Independent"
            w.writerow([display[seo], conf])
    write_matches(out_dir / "matches.csv", sorted(matches, key=lambda m: (m.date, m.home)))
    if players:
        with open(out_dir / "players.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "side", "number", "name", "pos", "starter", "sets", *PLAYER_COLS])
            w.writerows(player_rows)
    (out_dir / "SAMPLE").unlink(missing_ok=True)
    (out_dir / "SOURCE").write_text(
        f"Results and box scores from ncaa.com, retrieved {date.today().isoformat()}. "
        "Division I matches only.\n")
    if verbose:
        print(f"  {client.requests} requests made, {client.retries} retried")
    return rep
