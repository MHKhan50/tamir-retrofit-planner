"""Which recommendations survive realistic uncertainty? Eight common UK home types, 300 draws each.

    python eval/robustness_bench.py      # about a minute; writes eval/results.json and figures/robustness.png

For each home type the default plan (lowest bills first, no budget limit) is computed, then recomputed 300 times with
every uncertain input drawn at random (see tamir.uncertainty.RANGES). A step of the default plan that appears in at
least 90% of the draws is called robust.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from tamir import model, uncertainty  # noqa: E402
from tamir.model import Home  # noqa: E402

HOMES = {
    "pre-1919 solid mid-terrace": Home(
        85, 2, "solid", 50, "single", "suspended_uninsulated", "gas_boiler_old", 1.5, built_form="mid_terrace"
    ),
    "1930s semi, unfilled cavity": Home(
        95, 2, "cavity_unfilled", 100, "double_old", "suspended_uninsulated", "gas_boiler_old", 1.2
    ),
    "1970s semi, filled cavity": Home(
        90, 2, "cavity_filled", 150, "double_old", "solid_uninsulated", "gas_boiler_condensing", 1.0
    ),
    "1990s detached": Home(
        140,
        2,
        "cavity_filled",
        200,
        "double_old",
        "solid_insulated",
        "gas_boiler_condensing",
        0.9,
        built_form="detached",
    ),
    "1960s bungalow": Home(
        75, 1, "cavity_unfilled", 50, "double_old", "solid_uninsulated", "gas_boiler_old", 1.2, built_form="detached"
    ),
    "tenement flat, solid walls": Home(
        70,
        1,
        "solid",
        100,
        "double_old",
        "suspended_uninsulated",
        "gas_boiler_old",
        1.2,
        roof_space="none",
        built_form="flat",
        ground_floor=False,
    ),
    "electric storage flat": Home(
        55,
        1,
        "cavity_filled",
        100,
        "double_old",
        "solid_uninsulated",
        "electric_storage",
        1.0,
        roof_space="none",
        built_form="flat",
        ground_floor=False,
    ),
    "2010s end-terrace": Home(
        85, 2, "timber", 270, "double_new", "solid_insulated", "gas_boiler_condensing", 0.6, built_form="end_terrace"
    ),
}


def main() -> None:
    out = {}
    for name, h in HOMES.items():
        r = uncertainty.assess(h, runs=300, seed=7)
        out[name] = {
            "base_plan": r.base_plan,
            "chosen": r.chosen,
            "first": r.first,
            "robust_steps": sum(r.chosen.get(k, 0) >= 0.9 for k in r.base_plan),
            "saving_gbp_p5_p50_p95": r.saving_gbp,
            "payback_p5_p50_p95": r.payback_years,
        }
        print(
            f"{name:32s} plan {len(r.base_plan)} steps, robust {out[name]['robust_steps']}, "
            f"saving £{r.saving_gbp[1]:.0f} [{r.saving_gbp[0]:.0f}-{r.saving_gbp[2]:.0f}]"
        )
    steps = sum(len(v["base_plan"]) for v in out.values())
    robust = sum(v["robust_steps"] for v in out.values())
    summary = {
        "homes": len(out),
        "plan_steps": steps,
        "robust_steps": robust,
        "robust_share": round(robust / max(1, steps), 3),
    }
    (ROOT / "eval" / "results.json").write_text(json.dumps({"summary": summary, "homes": out}, indent=1))
    print(summary)
    figure(out)


def figure(out: dict) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap

    measures = list(model.DEFAULTS["measures"])
    homes = list(out)
    grid = [[out[h]["chosen"].get(m, 0) * 100 for m in measures] for h in homes]
    cmap = LinearSegmentedColormap.from_list("k", ["#FFFFFF", "#F2B705", "#5BAE5B", "#1F5AA6"])
    fig, ax = plt.subplots(figsize=(11, 4.8))
    im = ax.imshow(grid, cmap=cmap, vmin=0, vmax=100, aspect="auto")
    ax.set_xticks(
        range(len(measures)),
        [model.DEFAULTS["measures"][m]["label"].split(" (")[0] for m in measures],
        rotation=35,
        ha="right",
        fontsize=8,
    )
    ax.set_yticks(range(len(homes)), homes, fontsize=8)
    for i, h in enumerate(homes):
        for j, m in enumerate(measures):
            v = grid[i][j]
            if v:
                mark = "●" if m in out[h]["base_plan"] else ""
                ax.text(
                    j, i, f"{v:.0f}{mark}", ha="center", va="center", fontsize=7, color="white" if v > 80 else "black"
                )
    fig.colorbar(im, ax=ax, label="% of 300 uncertain draws that choose the measure")
    ax.set_title("Which recommendations survive uncertainty (● = in the default plan)")
    fig.tight_layout()
    (ROOT / "figures").mkdir(exist_ok=True)
    fig.savefig(ROOT / "figures" / "robustness.png", dpi=150)


if __name__ == "__main__":
    main()
