"""tamir plan HOME.json [--budget 15000] [--goal money|carbon] [--grant heat_pump=7500] [--robustness N] [--out D]"""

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
    a.add_argument(
        "--grant", action="append", default=[], help="measure=amount, e.g. heat_pump=7500 (check current schemes)"
    )
    a.add_argument(
        "--robustness",
        type=int,
        default=300,
        metavar="RUNS",
        help="recompute the plan this many times under input uncertainty (0 to skip)",
    )
    a.add_argument("--out", type=Path, default=Path("out"))
    args = p.parse_args(argv)
    home = Home(**json.loads(args.home.read_text()))
    grants = {k: float(v) for k, v in (g.split("=", 1) for g in args.grant)}
    steps = plan(home, args.budget, args.goal, grants)
    args.out.mkdir(parents=True, exist_ok=True)
    text = report(home, steps, args.goal)
    if args.robustness:
        from .uncertainty import assess, markdown

        r = assess(home, args.robustness, args.goal, args.budget, grants)
        text += "\n" + markdown(r)
        unsure = [k for k in r.base_plan if r.chosen.get(k, 0) < 0.9]
        print(
            "robustness: "
            + (
                "every step holds in at least 90% of runs"
                if not unsure
                else f"check before deciding: {', '.join(unsure)}"
            )
        )
    (args.out / "plan.md").write_text(text, encoding="utf-8")
    print(f"{len(steps)} measures; written to {args.out}/plan.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
