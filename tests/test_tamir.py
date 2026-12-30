import json
from pathlib import Path

import pytest

from tamir.cli import main
from tamir.model import DEFAULTS, Home, annual, applicable, apply, cost, geometry, heat_loss_w_per_k
from tamir.plan import plan

EX = Path(__file__).resolve().parents[1] / "examples"


def semi(**kw):
    return Home(**{**json.loads((EX / "glasgow-semi.json").read_text()), **kw})


def test_heat_loss_by_hand():
    h = Home(floor_area=100, storeys=2, built_form="detached", air_changes=1.0)
    g = geometry(h)
    u = DEFAULTS["u_values"]
    expect = (
        u["wall"]["cavity_unfilled"] * g["wall"]
        + u["loft_by_mm"]["100"] * g["roof"]
        + u["glazing"]["double_old"] * g["window"]
        + u["floor"]["suspended_uninsulated"] * g["floor"]
        + 0.33 * 1.0 * g["volume"]
    )
    assert heat_loss_w_per_k(h) == pytest.approx(expect)


def test_party_walls_and_shared_floors_lose_nothing():
    assert (
        heat_loss_w_per_k(semi(built_form="mid_terrace"))
        < heat_loss_w_per_k(semi(built_form="semi"))
        < heat_loss_w_per_k(semi(built_form="detached"))
    )
    flat = semi(built_form="flat", roof_space="none", ground_floor=False)
    assert heat_loss_w_per_k(flat) < heat_loss_w_per_k(semi(built_form="flat"))


def test_every_measure_lowers_heat_or_carbon():
    h = semi()
    base = annual(h)
    for m in DEFAULTS["measures"]:
        if applicable(h, m):
            after = annual(apply(h, m))
            assert after["carbon_kg"] < base["carbon_kg"], m


def test_measure_applicability():
    assert not applicable(semi(wall="cavity_filled"), "cavity_wall")
    assert not applicable(semi(roof_space="none"), "solar_pv")
    assert not applicable(semi(loft_mm=270), "loft_insulation")
    assert applicable(semi(), "draught_proofing") and not applicable(semi(air_changes=0.5), "draught_proofing")


def test_wall_cost_uses_exposed_wall_only():
    assert cost(semi(built_form="mid_terrace"), "cavity_wall") == pytest.approx(
        cost(semi(built_form="detached"), "cavity_wall") * 0.5
    )


def test_fabric_first_and_one_heating_system():
    steps = plan(semi(), goal="carbon")
    stages = [DEFAULTS["measures"][s.measure]["stage"] for s in steps]
    assert stages == sorted(stages, key=["fabric", "heating", "generation"].index)
    assert sum(st == "heating" for st in stages) <= 1


def test_money_plan_skips_measures_that_never_pay_back():
    steps = plan(semi(), goal="money")
    for s in steps:
        life = DEFAULTS["measures"][s.measure]["life_years"]
        assert s.payback_years is not None and s.payback_years <= life
    assert "glazing" not in {s.measure for s in steps}


def test_budget_and_grants():
    steps = plan(semi(), budget=3500, goal="money")
    assert sum(s.cost - s.grant for s in steps) <= 3500
    with_grant = plan(semi(), goal="carbon", grants={"heat_pump": 7500})
    hp = next(s for s in with_grant if s.measure == "heat_pump")
    assert hp.grant == 7500


def test_cli(tmp_path):
    assert (
        main(
            [
                "plan",
                str(EX / "glasgow-semi.json"),
                "--goal",
                "carbon",
                "--grant",
                "heat_pump=7500",
                "--out",
                str(tmp_path),
            ]
        )
        == 0
    )
    text = (tmp_path / "plan.md").read_text()
    assert "Air-source heat pump" in text and "£7,500" in text
