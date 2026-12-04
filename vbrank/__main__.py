"""Command line entry point.

    python -m vbrank sample [--out data/sample] [--seed 7] [--as-of 2026-11-08]
    python -m vbrank build  [--data data/sample] [--out site/data] [--half-life 60]
"""
from __future__ import annotations

import argparse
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

    b = sub.add_parser("build", help="fit ratings and write site JSON")
    b.add_argument("--data", type=Path, default=Path("data/sample"))
    b.add_argument("--out", type=Path, default=Path("site/data"))
    b.add_argument("--half-life", type=float, default=None,
                   help="optional recency weighting half-life in days")

    args = ap.parse_args()
    if args.cmd == "sample":
        generate(args.out, seed=args.seed, season=args.season, as_of=args.as_of)
        print(f"wrote sample season to {args.out}")
    else:
        meta = build(args.data, args.out, half_life_days=args.half_life)
        print(f"rated {meta['teams']} teams from {meta['matches_played']} matches "
              f"(HCA {meta['hca_pm']:+.1f} pts/100) -> {args.out}")


if __name__ == "__main__":
    main()
