"""Orders retrofit measures into a plan: fabric first, then heating, then generation; inside each stage the measure
with the best saving per pound (or carbon per pound) goes first; stop when the budget runs out. Heating options
exclude each other, and a heat pump is only chosen after the fabric measures in the plan, because a heat pump sized
for a leaky house is oversized once the house is insulated."""

from __future__ import annotations

from dataclasses import dataclass

from .model import DEFAULTS, Home, annual, applicable, apply, cost, heat_loss_w_per_k

STAGES = ("fabric", "heating", "generation")


@dataclass
class Step:
    measure: str
    label: str
    cost: float
    grant: float
    saving_gbp: float
    saving_kg: float
    payback_years: float | None
    bill_after: float
    carbon_after: float
    heat_loss_after: float


def plan(home: Home, budget: float = float("inf"), goal: str = "money", grants: dict | None = None) -> list[Step]:
    if goal not in ("money", "carbon"):
        raise ValueError("goal is money or carbon")
    grants = grants or {}
    steps, h, left = [], home, budget
    for stage in STAGES:
        while True:
            base = annual(h)
            options = []
            for m, spec in DEFAULTS["measures"].items():
                if spec["stage"] != stage or not applicable(h, m):
                    continue
                c = cost(h, m)
                net = max(0.0, c - grants.get(m, 0.0))
                if net > left:
                    continue
                after = annual(apply(h, m))
                key = "bill_gbp" if goal == "money" else "carbon_kg"
                gain = base[key] - after[key]
                if gain <= 0:
                    continue
                sav = base["bill_gbp"] - after["bill_gbp"]
                if goal == "money" and (sav <= 0 or net / sav > spec["life_years"]):
                    continue  # does not pay back within its life
                options.append((gain / max(net, 1.0), m, c, net, after))
            if not options:
                break
            _, m, c, net, after = max(options)
            sav_gbp = base["bill_gbp"] - after["bill_gbp"]
            h = apply(h, m)
            left -= net
            steps.append(
                Step(
                    m,
                    DEFAULTS["measures"][m]["label"],
                    round(c),
                    round(c - net),
                    round(sav_gbp),
                    round(base["carbon_kg"] - after["carbon_kg"]),
                    round(net / sav_gbp, 1) if sav_gbp > 0 else None,
                    round(after["bill_gbp"]),
                    round(after["carbon_kg"]),
                    round(heat_loss_w_per_k(h), 1),
                )
            )
            if stage == "heating":
                break  # one heating system
    return steps


def report(home: Home, steps: list[Step], goal: str) -> str:
    a0 = annual(home)
    out = [
        f"# Retrofit plan ({'lowest bills' if goal == 'money' else 'lowest carbon'} first)",
        "",
        f"Home: {home.floor_area:g} m², {home.storeys} storeys, {home.wall.replace('_', ' ')} walls, "
        f"{home.loft_mm} mm loft, {home.glazing.replace('_', ' ')} glazing, {home.heating.replace('_', ' ')}, "
        f"{home.region}.",
        "",
        f"Today: heat loss {heat_loss_w_per_k(home):.0f} W/K, about £{a0['bill_gbp']:,.0f} a year for heating "
        f"and hot water, {a0['carbon_kg']:,.0f} kg CO₂e.",
        "",
        ("| # | Measure | Cost | Grant | Saving a year | CO₂e saved | Simple payback | Bill after | Heat loss after |"),
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for i, s in enumerate(steps, 1):
        pb = f"{s.payback_years:g} years" if s.payback_years is not None else "–"
        out.append(
            f"| {i} | {s.label} | £{s.cost:,} | £{s.grant:,} | £{s.saving_gbp:,} | {s.saving_kg:,} kg | {pb} | "
            f"£{s.bill_after:,} | {s.heat_loss_after:g} W/K |"
        )
    left_out = [
        DEFAULTS["measures"][m]["label"]
        for m in DEFAULTS["measures"]
        if applicable(home, m) and m not in {s.measure for s in steps}
    ]
    if steps:
        spend = sum(s.cost - s.grant for s in steps)
        out += [
            "",
            f"Total after grants £{spend:,}; bill from £{a0['bill_gbp']:,.0f} to £{steps[-1].bill_after:,} a "
            f"year, carbon from {a0['carbon_kg']:,.0f} to {steps[-1].carbon_after:,} kg CO₂e.",
        ]
    if left_out:
        out += [
            "",
            "Not in this plan (over budget, does not pay back within its life on bills, or not useful after "
            "the steps above): " + "; ".join(left_out) + ".",
        ]
    out += [
        "",
        "Values are estimates from a simplified fabric model with illustrative prices and costs. Get a survey "
        "(EPC or retrofit assessment), installer quotes and current grant rules before deciding.",
        "",
    ]
    return "\n".join(out)
