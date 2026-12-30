"""tamir plan HOME.json [--budget 15000] [--goal money|carbon] [--grant heat_pump=7500] [--out out]"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .model import Home
from .plan import plan, report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tamir", description="Home retrofit plan")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan")
    a.add_argument("home", type=Path)
    a.add_argument("--budget", type=float, default=float("inf"))
    a.add_argument("--goal", choices=("money", "carbon"), default="money")
    a.add_argument("--grant", action="append", default=[],
                   help="measure=amount, e.g. heat_pump=7500 (check current schemes)")
    a.add_argument("--out", type=Path, default=Path("out"))
    args = p.parse_args(argv)
    home = Home(**json.loads(args.home.read_text()))
    grants = {k: float(v) for k, v in (g.split("=", 1) for g in args.grant)}
    steps = plan(home, args.budget, args.goal, grants)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "plan.md").write_text(report(home, steps, args.goal), encoding="utf-8")
    print(f"{len(steps)} measures; written to {args.out}/plan.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
