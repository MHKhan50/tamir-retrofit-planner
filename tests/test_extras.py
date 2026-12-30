import json
from dataclasses import replace
from pathlib import Path

import pytest

from tamir import extras as x
from tamir.cli import main
from tamir.model import Home, annual, cost

EX = Path(__file__).resolve().parents[1] / "examples"
SEMI = Home(**json.loads((EX / "glasgow-semi.json").read_text()))


def test_postcodes_and_epc_record():
    assert x.region_for("G12 8QQ") == "Glasgow" and x.region_for("sw1a 1aa") == "London"
    assert x.region_for("CF10 1AA") == "Cardiff" and x.region_for("BT1 1AA") == "Belfast"
    with pytest.raises(ValueError):
        x.region_for("12345")
    h = x.home_from_epc({"postcode": "M1 1AA", "total-floor-area": "84", "built-form": "Mid-Terrace",
                         "property-type": "House", "walls-description": "Solid brick, as built, no insulation",
                         "roof-description": "Pitched, 150 mm loft insulation",
                         "windows-description": "Fully double glazed", "mainheat-description": "Boiler, mains gas",
                         "mainheat-energy-eff": "Good"})
    assert (h.wall, h.loft_mm, h.built_form, h.heating, h.region) == (
        "solid", 150, "mid_terrace", "gas_boiler_condensing", "Manchester")


def test_epc_lookup_sends_key_without_network():
    seen = {}

    class R:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"rows": [{"address": "1 High St"}]}'

    def opener(req):
        seen["auth"] = req.headers["Authorization"]
        seen["url"] = req.full_url
        return R()
    rows = x.epc_lookup("M1 1AA", "a@b.c", "k", opener=opener)
    assert rows[0]["address"] == "1 High St" and seen["auth"].startswith("Basic ") and "M1+1AA" in seen["url"]
    with pytest.raises(RuntimeError):
        x.epc_lookup("M1 1AA", None, None)


def test_calibration_and_meter():
    m = x.meter_csv(EX / "meter-gas.csv")
    assert m["days"] == 365 and 14000 < m["kwh_per_year"] < 18000 and m["night_baseload_kw"] < 1
    assert m["winter_share"] > 0.5
    h2, info = x.calibrate(SEMI, gas_kwh=m["kwh_per_year"])
    assert abs(annual(h2)["delivered_kwh"] - m["kwh_per_year"]) / m["kwh_per_year"] < 0.01
    assert info["off_by_pct"] > 0 and 0.2 <= h2.demand_factor <= 1.0
    with pytest.raises(ValueError):
        x.calibrate(SEMI)


def test_optimal_never_worse_than_any_single_choice_and_respects_budget():
    best = x.optimal(SEMI, 5000)
    assert best["net_cost"] <= 5000 and best["measures"]
    for m in ("loft_insulation", "cavity_wall", "draught_proofing"):
        assert best["saving"] >= round(annual(SEMI)["bill_gbp"] - annual(x.apply(SEMI, m))["bill_gbp"])
    both = x.optimal(SEMI, 1e9, "carbon")
    assert sum(m in ("heat_pump", "condensing_boiler") for m in both["measures"]) <= 1


def test_npv_scenarios_grants_and_band():
    r = x.npv(1000, 200, 10, rate=0.0, escalation=0.0)
    assert r["npv"] == 1000 and r["discounted_payback_years"] == 5 and r["simple_payback_years"] == 5.0
    sc = {s["scenario"]: s for s in x.scenarios(SEMI, ["cavity_wall"])}
    assert sc["low"]["saving_gbp"] < sc["central"]["saving_gbp"] < sc["high"]["saving_gbp"]
    g, notes = x.grants_for(SEMI, "England")
    assert g["heat_pump"] == 7500 and any("as of" in n for n in notes)
    s, _ = x.grants_for(SEMI, "Scotland")
    assert s["floor_insulation"] == round(0.75 * cost(SEMI, "floor_insulation"))
    assert x.grants_for(SEMI, "Scotland", rural=True)[0]["heat_pump"] == 9000
    assert "heat_pump" not in x.grants_for(SEMI, "Northern Ireland")[0]
    before, after = x.epc_band(SEMI), x.epc_band(x.apply(x.apply(SEMI, "cavity_wall"), "loft_insulation"))
    assert after[0] > before[0] and before[1] in "DEF"


def test_sizing_damp_conservation_quote_battery():
    hp = x.heat_pump_size(SEMI)
    assert hp["suggested_unit_kw"] >= hp["design_heat_loss_kw"] and hp["design_outdoor_c"] == -3.9
    assert any("PAS 2035" in w for w in x.damp_risk(SEMI, x.apply(SEMI, "draught_proofing"), ["draught_proofing"]))
    ex, notes = x.conservation(SEMI, "listed")
    assert "solid_wall" in ex and notes and x.conservation(SEMI, "") == (set(), [])
    assert x.check_quote(SEMI, "cavity_wall", 100)["verdict"].startswith("much lower")
    assert x.check_quote(SEMI, "cavity_wall", cost(SEMI, "cavity_wall"))["verdict"] == "in the usual range"
    pv = x.battery(replace(SEMI, solar_pv_kw=4.0))
    assert pv["solar_moved_kwh"] > 0 and pv["saving_gbp"] > x.battery(SEMI)["saving_gbp"] - 1000


def test_report_pictures_urdu_portfolio(tmp_path):
    r = x.full_report(SEMI, 15000, lang="ur", status="conservation area")
    md = x.report_md(SEMI, r)
    assert "Best plan within the budget" in md and "خلاصہ" in md and "Permissions" in md
    assert x.bills_svg(SEMI, r["plan"]["measures"]).startswith("<svg") and "#5BAE5B" in x.band_svg((50, "E"), (85, "B"))
    rows = x.portfolio({"a": SEMI, "b": Home(**json.loads((EX / "tenement-solid.json").read_text()))}, 15000)
    assert rows[0]["per_pound"] >= rows[1]["per_pound"]


def test_cli(tmp_path, capsys):
    assert main(["report", str(EX / "glasgow-semi.json"), "--urdu", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "report.md").exists() and (tmp_path / "bills.svg").exists()
    assert main(["calibrate", str(EX / "glasgow-semi.json"), "--meter", str(EX / "meter-gas.csv"),
                 "--out", str(tmp_path)]) == 0
    assert json.loads((tmp_path / "home_calibrated.json").read_text())["demand_factor"] < 1
    assert main(["portfolio", str(EX / "portfolio"), "--out", str(tmp_path)]) == 0
    assert main(["postcode", "EH1 1AA"]) == 0 and "Edinburgh" in capsys.readouterr().out
    for cmd in (["size"], ["quote", "--measure", "heat_pump", "--price", "12000"], ["battery"]):
        assert main([cmd[0], str(EX / "glasgow-semi.json"), *cmd[1:]]) == 0
