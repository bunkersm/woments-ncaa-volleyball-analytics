"""Command line entry point.

    python -m vbrank sample [--out data/sample] [--seed 7] [--as-of 2026-11-08]
    python -m vbrank fetch  [--season 2026] [--out data/ncaa/2026] [--start 2026-08-28 --end 2026-09-01]
    python -m vbrank build  [--data data/sample] [--out site/data] [--half-life 60]
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from .build import build
from .sample import generate


def main() -> None:
    ap = argparse.ArgumentParser(prog="vbrank")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("sample", help="generate a synthetic demo season")
    s.add_argument("--out", type=Path, default=Path("data/sample"))
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--season", type=int, default=2026)
    s.add_argument("--as-of", default=None, help="matches after this date are left unplayed")

    f = sub.add_parser("fetch", help="download a real season from ncaa.com")
    f.add_argument("--season", type=int, default=2026)
    f.add_argument("--out", type=Path, default=None, help="default: data/ncaa/<season>")
    f.add_argument("--cache", type=Path, default=Path("data/cache/ncaa"))
    f.add_argument("--start", type=date.fromisoformat, default=None)
    f.add_argument("--end", type=date.fromisoformat, default=None)
    f.add_argument("--delay", type=float, default=0.25, help="minimum seconds between request starts")
    f.add_argument("--workers", type=int, default=4, help="parallel requests")

    b = sub.add_parser("build", help="fit ratings and write site JSON")
    b.add_argument("--data", type=Path, default=Path("data/sample"))
    b.add_argument("--out", type=Path, default=Path("site/data"))
    b.add_argument("--half-life", type=float, default=None,
                   help="optional recency weighting half-life in days")

    args = ap.parse_args()
    if args.cmd == "sample":
        generate(args.out, seed=args.seed, season=args.season, as_of=args.as_of)
        print(f"wrote sample season to {args.out}")
    elif args.cmd == "fetch":
        from .ncaa import load_season
        out = args.out or Path(f"data/ncaa/{args.season}")
        rep = load_season(args.season, out, args.cache, start=args.start, end=args.end,
                           delay=args.delay, workers=args.workers)
        print(f"kept {rep.kept} D-I matches ({rep.no_box} without box score), {rep.scheduled} scheduled; "
              f"skipped {rep.non_d1} vs non-D-I, {rep.no_sets} without set scores, {rep.bad_sets} malformed "
              f"-> {out}")
    else:
        meta = build(args.data, args.out, half_life_days=args.half_life)
        print(f"rated {meta['teams']} teams from {meta['matches_played']} matches "
              f"(HCA {meta['hca_pm']:+.1f} pts/100) -> {args.out}")


if __name__ == "__main__":
    main()
