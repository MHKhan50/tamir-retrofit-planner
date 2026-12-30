"""Bill and carbon after each step of the two plans for the Glasgow semi example."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from tamir.model import Home, annual
from tamir.plan import plan

ROOT = Path(__file__).resolve().parents[1]
home = Home(**json.loads((ROOT / "examples/glasgow-semi.json").read_text()))
a0 = annual(home)
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
for goal, col, name in [("money", "#1F5AA6", "lowest bills first"), ("carbon", "#D62828", "lowest carbon first")]:
    steps = plan(home, goal=goal)
    spend, bill, co2 = [0], [a0["bill_gbp"]], [a0["carbon_kg"]]
    for s in steps:
        spend.append(spend[-1] + s.cost - s.grant)
        bill.append(s.bill_after)
        co2.append(s.carbon_after)
    for ax, y in zip(axes, (bill, co2), strict=True):
        ax.plot(spend, y, "-o", color=col, ms=4, label=name)
        for x, v, s in zip(spend[1:], y[1:], steps, strict=True):
            ax.annotate(s.measure.replace("_", " "), (x, v), fontsize=6, xytext=(3, 3), textcoords="offset points",
                        color=col)
axes[0].set_ylabel("£ a year (heating and hot water)")
axes[1].set_ylabel("kg CO₂e a year")
for ax in axes:
    ax.set_xlabel("money spent (£)")
    ax.grid(alpha=0.3)
    ax.spines[["top", "right"]].set_visible(False)
axes[0].legend(frameon=False, fontsize=8)
fig.suptitle("Glasgow semi example: both plans start with the same four fabric measures, then part", fontsize=9)
fig.tight_layout()
fig.savefig(ROOT / "figures/plans_example.png", dpi=180)
