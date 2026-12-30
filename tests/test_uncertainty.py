import json
from copy import deepcopy
from pathlib import Path

from tamir import model, uncertainty
from tamir.cli import main
from tamir.model import Home

EX = Path(__file__).resolve().parents[1] / "examples"


def home():
    return Home(**json.loads((EX / "glasgow-semi.json").read_text()))


def test_defaults_are_restored_after_every_draw():
    before = deepcopy(model.DEFAULTS)
    uncertainty.assess(home(), runs=20)
    assert before == model.DEFAULTS


def test_same_seed_same_answer_and_shares_are_proportions():
    a, b = uncertainty.assess(home(), 30, seed=3), uncertainty.assess(home(), 30, seed=3)
    assert a == b
    assert all(0 <= v <= 1 for v in a.chosen.values()) and abs(sum(a.first.values()) - 1) < 1e-9
    lo, mid, hi = a.saving_gbp
    assert lo <= mid <= hi


def test_cavity_fill_is_a_safe_recommendation_for_an_unfilled_cavity():
    r = uncertainty.assess(home(), 100)
    assert r.chosen["cavity_wall"] >= 0.9 and "cavity_wall" in r.base_plan


def test_plan_command_writes_the_robustness_section(tmp_path, capsys):
    assert main(["plan", str(EX / "glasgow-semi.json"), "--robustness", "40", "--out", str(tmp_path)]) == 0
    assert "How sure is this plan?" in (tmp_path / "plan.md").read_text()
    assert "robustness:" in capsys.readouterr().out
