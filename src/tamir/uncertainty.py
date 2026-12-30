"""How much should you trust the plan? The same plan, recomputed under plausible errors in every input.

A survey never knows a home's U-values, air-tightness or future prices exactly. Each run draws every uncertain input
from a range around its default and plans again. Reported:

* how often each measure is chosen, and how often it is the first step;
* the 5th-95th percentile of the yearly bill saving and payback of the whole plan.

A measure chosen in 95% of runs is a safe recommendation; one chosen in 55% depends on numbers the survey should
pin down first. The ranges are deliberately wide and are themselves inputs (``RANGES``).
"""

from __future__ import annotations

import random
from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass

from . import model
from .model import Home, annual
from .plan import plan

# (relative half-width) of a uniform multiplier around each default
RANGES = {
    "u_values": 0.25,  # in-situ U-values differ from book values by this much or more
    "air_changes": 0.35,  # without a blower-door test
    "degree_days": 0.10,  # a mild or cold year
    "prices": 0.30,  # tariffs over a measure's life
    "costs": 0.30,  # installer quotes
    "heat_pump_scop": 0.17,  # seasonal COP 2.5-3.5 around 3.0
}


@dataclass
class Robustness:
    runs: int
    chosen: dict[str, float]  # measure -> share of runs in which it is in the plan
    first: dict[str, float]  # measure -> share of runs in which it is the first step
    saving_gbp: tuple[float, float, float]  # 5th, 50th, 95th percentile of the yearly bill saving
    payback_years: tuple[float, float, float]
    base_plan: list[str]


@contextmanager
def _perturbed(rng: random.Random):
    """Temporarily replaces the shared defaults with one random draw (restored afterwards, even on error)."""
    saved = deepcopy(model.DEFAULTS)
    d = model.DEFAULTS

    def m(key):
        return 1 + rng.uniform(-RANGES[key], RANGES[key])

    try:
        for group in d["u_values"].values():
            for k in group:
                group[k] *= m("u_values")
        for k in d["degree_days"]:
            d["degree_days"][k] *= m("degree_days")
        f = m("prices")
        for k in d["prices"]:
            d["prices"][k] *= f * (1 + rng.uniform(-0.1, 0.1))  # prices move together, not quite in step
        for spec in d["measures"].values():
            c = m("costs")
            for k in ("fixed", "per_m2"):
                if k in spec:
                    spec[k] *= c
        d["heating"]["heat_pump"]["efficiency"] *= m("heat_pump_scop")
        yield
    finally:
        d.clear()
        d.update(saved)


def assess(
    home: Home,
    runs: int = 300,
    goal: str = "money",
    budget: float = float("inf"),
    grants: dict | None = None,
    seed: int = 0,
) -> Robustness:
    rng = random.Random(seed)
    base = [s.measure for s in plan(home, budget, goal, grants)]
    chosen, first, savings, paybacks = Counter(), Counter(), [], []
    for _ in range(runs):
        with _perturbed(rng):
            h = deepcopy(home)
            h.air_changes *= 1 + rng.uniform(-RANGES["air_changes"], RANGES["air_changes"])
            steps = plan(h, budget, goal, grants)
            before = annual(h)["bill_gbp"]
        for s in steps:
            chosen[s.measure] += 1
        if steps:
            first[steps[0].measure] += 1
            saving = before - steps[-1].bill_after
            spend = sum(s.cost - s.grant for s in steps)
            savings.append(saving)
            paybacks.append(spend / saving if saving > 0 else float("inf"))
    return Robustness(
        runs,
        {k: v / runs for k, v in chosen.most_common()},
        {k: v / runs for k, v in first.most_common()},
        _pct(savings),
        _pct(paybacks),
        base,
    )


def _pct(xs: list[float]) -> tuple[float, float, float]:
    if not xs:
        return (0.0, 0.0, 0.0)
    s = sorted(xs)
    pick = lambda q: s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]  # noqa: E731
    return (round(pick(0.05), 1), round(pick(0.5), 1), round(pick(0.95), 1))


def markdown(r: Robustness) -> str:
    lines = [
        "## How sure is this plan?",
        "",
        f"The plan was recomputed {r.runs} times with every uncertain input (U-values ±25%, air-tightness ±35%, "
        "degree-days ±10%, prices ±30%, installed costs ±30%, heat-pump seasonal COP 2.5-3.5) drawn at random.",
        "",
        "| Measure | In the plan | First step | Verdict |",
        "|---|---|---|---|",
    ]
    for k, share in r.chosen.items():
        verdict = (
            "safe recommendation"
            if share >= 0.9
            else "likely"
            if share >= 0.7
            else "depends on the survey: measure before deciding"
            if share >= 0.3
            else "rarely pays back here"
        )
        label = model.DEFAULTS["measures"][k]["label"]
        lines.append(f"| {label} | {share:.0%} | {r.first.get(k, 0):.0%} | {verdict} |")
    lo, mid, hi = r.saving_gbp
    plo, pmid, phi = r.payback_years
    lines += [
        "",
        f"Yearly bill saving of the whole plan: £{mid:,.0f} (90% range £{lo:,.0f} to £{hi:,.0f}); "
        f"payback {pmid:.1f} years (90% range {plo:.1f} to {phi:.1f}).",
        "",
    ]
    return "\n".join(lines)
