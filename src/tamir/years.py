"""Year by year: the plan's bills and carbon over the measures' life, with carbon factors and prices that change.

The grid's carbon factor falls as the electricity system decarbonises (the UK government's 2025 conversion factor
for grid electricity was about 14.5% lower than 2024's), so a heat pump's carbon saving grows over time, while gas
stays nearly flat. Prices move too. This module recomputes the home's annual energy for each year with that year's
factors and prices, before and after the plan, and gives the cumulative and discounted savings and the payback year.

Factors and prices come from a JSON file with published values per year where you have them, and an assumed
yearly change for the years after the last published one:

    {"carbon": {"electricity": {"2025": 0.177}, "gas": {}},
     "prices": {"electricity": {"2026": 0.27}, "gas": {"2026": 0.065}},
     "assume": {"grid_decline": 0.05, "electricity_growth": 0.02, "gas_growth": 0.02}}

Years without a value take the nearest earlier published value (or the defaults.json value) and apply the assumed
change; the output marks every year that rests on an assumption.
"""

from __future__ import annotations

import copy
import csv
import json
from pathlib import Path

from .model import DEFAULTS, Home, annual, apply

ASSUME = {"grid_decline": 0.0, "electricity_growth": 0.0, "gas_growth": 0.0}


def load(path: Path | None) -> dict:
    cfg = {"carbon": {}, "prices": {}, "assume": dict(ASSUME)}
    if path:
        user = json.loads(Path(path).read_text(encoding="utf-8"))
        cfg["carbon"] = user.get("carbon", {})
        cfg["prices"] = user.get("prices", {})
        cfg["assume"].update(user.get("assume", {}))
    return cfg


def _value(table: dict, year: int, base: float, change: float) -> tuple[float, bool]:
    """(value, assumed?) for a year: a published value, else the last earlier one moved by `change` a year."""
    known = {int(y): float(v) for y, v in (table or {}).items()}
    if year in known:
        return known[year], False
    earlier = [y for y in known if y < year]
    if earlier:
        y0 = max(earlier)
        return known[y0] * (1 + change) ** (year - y0), True
    later = [y for y in known if y > year]
    if later:
        y0 = min(later)
        return known[y0] / (1 + change) ** (y0 - year), True
    return base, True


def _series(table: dict | None, default: float, year: int, start: int, change: float) -> tuple[float, bool]:
    if table:
        return _value(table, year, default, change)
    return default * (1 + change) ** (year - start), change != 0 and year != start


def defaults_for(year: int, start: int, cfg: dict) -> tuple[dict, bool]:
    """defaults.json with this year's carbon factors and prices; True when any of them is assumed."""
    d = copy.deepcopy(DEFAULTS)
    a = cfg["assume"]
    e_c, g1 = _series(cfg["carbon"].get("electricity"), DEFAULTS["carbon"]["electricity"], year, start,
                      -a["grid_decline"])
    g_c, g2 = _series(cfg["carbon"].get("gas"), DEFAULTS["carbon"]["gas"], year, start, 0.0)
    e_p, g3 = _series(cfg["prices"].get("electricity"), DEFAULTS["prices"]["electricity"], year, start,
                      a["electricity_growth"])
    g_p, g4 = _series(cfg["prices"].get("gas"), DEFAULTS["prices"]["gas"], year, start, a["gas_growth"])
    d["carbon"].update(electricity=e_c, electricity_offpeak=e_c, gas=g_c)
    ratio = e_p / DEFAULTS["prices"]["electricity"]
    d["prices"].update(electricity=e_p, gas=g_p,
                       electricity_offpeak=DEFAULTS["prices"]["electricity_offpeak"] * ratio)
    return d, g1 or g2 or g3 or g4


def lifetime(home: Home, measures: list[str], net_cost: float, years: int = 15, start: int = 2027,
             cfg: dict | None = None, discount: float = 0.035) -> list[dict]:
    cfg = cfg or load(None)
    after_home = home
    for m in measures:
        after_home = apply(after_home, m)
    rows, cum, cum_disc, cum_carbon = [], 0.0, 0.0, 0.0
    for i in range(years):
        y = start + i
        d, assumed = defaults_for(y, start, cfg)
        b, a = annual(home, d), annual(after_home, d)
        save = b["bill_gbp"] - a["bill_gbp"]
        carbon = b["carbon_kg"] - a["carbon_kg"]
        cum += save
        cum_disc += save / (1 + discount) ** (i + 1)
        cum_carbon += carbon
        rows.append({"year": y, "electricity_kg_per_kwh": round(d["carbon"]["electricity"], 4),
                     "electricity_price": round(d["prices"]["electricity"], 4),
                     "gas_price": round(d["prices"]["gas"], 4), "bill_before": round(b["bill_gbp"]),
                     "bill_after": round(a["bill_gbp"]), "saving": round(save),
                     "carbon_before_kg": round(b["carbon_kg"]),
                     "carbon_after_kg": round(a["carbon_kg"]), "carbon_saved_kg": round(carbon),
                     "cumulative_saving": round(cum), "discounted_cumulative": round(cum_disc),
                     "cumulative_carbon_t": round(cum_carbon / 1000, 2), "paid_back": cum_disc >= net_cost,
                     "assumed": assumed})
    return rows


def summary(rows: list[dict], net_cost: float) -> dict:
    pb = next((r["year"] for r in rows if r["paid_back"]), None)
    return {"years": len(rows), "net_cost": round(net_cost), "total_saving": rows[-1]["cumulative_saving"],
            "discounted_saving": rows[-1]["discounted_cumulative"], "carbon_saved_t": rows[-1]["cumulative_carbon_t"],
            "payback_year": pb, "assumed_years": sum(r["assumed"] for r in rows)}


def save(rows: list[dict], out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    f = out / "years.csv"
    with open(f, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    return f


def figure(rows: list[dict], path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ys = [r["year"] for r in rows]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(9, 3.6), dpi=150)
    a1.plot(ys, [r["bill_before"] for r in rows], color="#D62828", lw=2, marker="o", ms=3, label="Before")
    a1.plot(ys, [r["bill_after"] for r in rows], color="#1F5AA6", lw=2, marker="o", ms=3, label="After the plan")
    a1.set_title("Energy bill (£ a year)", fontsize=10)
    a2.bar(ys, [r["carbon_saved_kg"] / 1000 for r in rows],
           color=["#F2B705" if r["assumed"] else "#5BAE5B" for r in rows])
    a2.set_title("Carbon saved (t CO₂e a year; yellow = assumed factors)", fontsize=10)
    for ax in (a1, a2):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(alpha=0.25, axis="y")
    a1.set_ylim(bottom=0)
    a1.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path
