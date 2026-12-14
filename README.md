# DigMetrics: KenPom-style ratings for women's college volleyball

Tempo-free, opponent-adjusted team ratings for NCAA women's volleyball, published as a static website.

Ratings are built from real Division I results and box scores pulled from ncaa.com (`data/ncaa/<season>/`).
A synthetic demo season (`data/sample/`) is kept for development and tests.

## What it computes

| Metric | Meaning |
| --- | --- |
| **AdjPM** | Headline rating: expected point margin per 100 rallies vs an average D-I team on a neutral floor. Fit with rally-weighted logistic regression on point share, adjusted for opponent and home court. |
| **AdjO / AdjD** | Adjusted hitting % for / against, from a weighted linear model on `(K-E)/TA`. |
| **Luck** | Actual win% minus expected win% from match-level predictions. |
| **SOS / OppO / OppD / NCSOS** | Average opponent AdjPM, AdjO, AdjD; non-conference SOS. |
| **Predictions** | Rally-win probability → exact set probability (25 and 15, win by 2) → best-of-five result distribution. |

Full write-up: `site/about.html`.

## Site pages

- `index.html`: sortable ratings table with conference filter and search
- `team.html?t=<slug>`: rating cards, match-by-match performance chart, schedule with results and projections
- `games.html`: the daily slate ranked by excitement, with predictions, results, Upset and Thriller tags, plus a head-to-head predictor
- `matchup.html?away=<slug>&home=<slug>`: compare any two teams: prediction, metrics side by side, form, common opponents
- `recap.html?id=<ncaa id>`: match recap: line score, team stats, top performers, player box scores
- `conf.html`: conference ratings, and per-conference standings with projected final records
- `about.html`: methodology

## Quick start

```bash
pip install -r requirements.txt
python -m vbrank fetch --season 2026                  # real data -> data/ncaa/2026/
python -m vbrank build --data data/ncaa/2026          # fits ratings -> site/data/*.json
python -m http.server -d site 8000                    # open http://localhost:8000
python -m pytest -q
```

To try things without network access, use `python -m vbrank sample` and build from `data/sample` instead.

`build` options: `--data DIR` (default `latest`, the newest season in `data/ncaa/`), `--out DIR`, `--half-life DAYS` (recency weighting).
`fetch` defaults to the current season (the calendar year from July on).

## Input format

Two CSVs in one directory.

`teams.csv`
```
team,conference
Nebraska,Big Ten
```

`matches.csv`: one row per match; `sets` is from the **home** (first-listed) team's side, empty if not yet played.
```
date,home,away,neutral,sets,home_k,home_e,home_ta,home_ace,home_se,home_blk,home_dig,away_k,away_e,away_ta,away_ace,away_se,away_blk,away_dig
2026-09-05,Team A,Team B,0,25-21 22-25 25-18 25-23,58,16,143,3,9,6,56,41,24,144,5,8,8,56
```
Optional extra columns: `id` (ncaa.com match id), `venue`, and per-team `home_`/`away_` `pts` (rally points won),
`ast`, `sa` (serve attempts), `ra` (reception attempts), `rerr` (reception errors), `bs`, `ba` (block solos and assists), `berr`.

`players.csv` (optional): one row per player per match, keyed by `id` and `side` (`home`/`away`), with
`number, name, pos, starter, sets, k, e, ta, ast, ace, se, sa, dig, ra, rerr, bs, ba, berr, pts`. The build splits it
into `site/data/box/<date>.json` for the match recap pages.

Box-score columns are optional (leave blank): without them AdjPM still works, but AdjO/AdjD need kills, errors and attempts.
Add an empty file named `SAMPLE` to a data directory to show the demo banner.

## Getting real data

`python -m vbrank fetch` downloads a season from the GraphQL service behind ncaa.com's scoreboard
and game pages (sdataprod.ncaa.com). For each date it asks for that day's matches, then for each finished match
it asks for the set scores, venue, team box score and player box score (skip players with `--no-players`).

- **Caching:** every finished match is cached under `data/cache/ncaa/` (git-ignored), so re-running only fetches
  new matches. A full season from scratch is about 14,000 requests, roughly an hour; a daily update takes seconds.
- **Politeness:** at most 4 requests in flight and request starts spaced 0.25 s apart (`--workers`, `--delay`).
- **Division I only:** matches against non-D-I opponents are dropped, using each team's division from the game record.
- **Neutral sites:** ncaa.com doesn't flag them, so a match counts as neutral when it is played away from the listed
  home team's usual home city.
- **Fragility:** the service is undocumented and can change. Its queries are identified by hashes; if ncaa.com
  redeploys and the built-in hashes stop working, the loader re-reads them from the live pages automatically. If the
  response format itself changes, `vbrank/ncaa.py` will need updating.
- Check ncaa.com's terms of use before publishing or redistributing the data.

Partial ranges: `--start 2026-09-01 --end 2026-09-07`. Other options: `--out`, `--cache`.

## Automatic daily updates

`.github/workflows/update.yml` runs every day at 11:43 UTC from August through December (and on demand from the
Actions tab, optionally for a specific season). It restores the download cache, fetches new results, rebuilds the
ratings, and commits `data/ncaa/` and `site/data/` back to the branch it runs on, but only if results actually changed.
Scheduled runs use the repository's default branch.

The first run has no cache, so it downloads the whole season (about 50 minutes); later runs take a minute or two.
GitHub drops caches unused for 7 days, so the first run of a new season starts from scratch.

To publish the site automatically:

1. Settings → Pages → Source: **GitHub Actions**.
2. Settings → Secrets and variables → Actions → Variables: add `DEPLOY_PAGES` = `true`.

After that, each update that changes results also redeploys the site. Until then the update still commits data
but skips deploying. You can deploy by hand any time with the "Build and deploy site" workflow.

## Layout

```
vbrank/        Python package: model.py (probability math), ratings.py (fits),
               build.py (JSON output), ncaa.py (ncaa.com loader), sample.py (synthetic season),
               data.py (CSV I/O)
data/ncaa/     real seasons (teams.csv + matches.csv), committed so the site builds without fetching
site/          static site (HTML + vanilla JS, no build step); site/data/ is generated
data/sample/   synthetic demo season
tests/         pytest suite
.github/workflows/update.yml daily fetch + rebuild + commit (and deploy, once enabled)
.github/workflows/pages.yml  build + deploy to GitHub Pages
```
