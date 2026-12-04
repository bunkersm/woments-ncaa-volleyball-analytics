# DigMetrics: KenPom-style ratings for women's college volleyball

Tempo-free, opponent-adjusted team ratings for NCAA women's volleyball, published as a static website.

> **Status:** the rating engine and site work end to end, but they currently run on a **synthetic demo
> season** (fictional teams, simulated results) in `data/sample/`. Real NCAA data still needs a loader;
> see [Getting real data](#getting-real-data).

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
- `games.html`: head-to-head matchup predictor, plus a daily slate with predictions, results, upsets and a "watchability" score
- `conf.html`: conference ratings, and per-conference standings with projected final records
- `about.html`: methodology

## Quick start

```bash
pip install -r requirements.txt
python -m vbrank sample            # writes data/sample/ (synthetic season)
python -m vbrank build             # fits ratings -> site/data/*.json
python -m http.server -d site 8000 # open http://localhost:8000
python -m pytest -q
```

`build` options: `--data DIR`, `--out DIR`, `--half-life DAYS` (recency weighting).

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
Box-score columns are optional (leave blank): without them AdjPM still works, but AdjO/AdjD need kills, errors and attempts.
Add an empty file named `SAMPLE` to a data directory to show the demo banner.

## Getting real data

The next step is a loader that writes the two CSVs above for a real season. Candidate sources are the
NCAA's public scoreboard and box-score JSON (ncaa.com) and team stats pages (stats.ncaa.org).
Please respect each site's terms of use and rate limits.

## Layout

```
vbrank/        Python package: model.py (probability math), ratings.py (fits),
               build.py (JSON output), sample.py (synthetic season), data.py (CSV I/O)
site/          static site (HTML + vanilla JS, no build step); site/data/ is generated
data/sample/   synthetic demo season
tests/         pytest suite
.github/workflows/pages.yml  build + deploy to GitHub Pages on push to main
```
