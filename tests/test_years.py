import json

from tamir import years
from tamir.cli import main
from tamir.model import DEFAULTS, Home


def _home():
    from pathlib import Path

    return Home(**json.loads((Path(__file__).resolve().parents[1] / "examples/glasgow-semi.json").read_text()))


def test_published_values_win_and_gaps_are_assumed():
    cfg = years.load(None)
    cfg["carbon"] = {"electricity": {"2025": 0.177}}
    cfg["assume"]["grid_decline"] = 0.1
    d25, a25 = years.defaults_for(2025, 2025, cfg)
    d27, a27 = years.defaults_for(2027, 2025, cfg)
    assert d25["carbon"]["electricity"] == 0.177 and not a25
    assert abs(d27["carbon"]["electricity"] - 0.177 * 0.9**2) < 1e-9 and a27
    flat, assumed = years.defaults_for(2030, 2027, years.load(None))
    assert flat["prices"]["gas"] == DEFAULTS["prices"]["gas"] and not assumed


def test_lifetime_heat_pump_saves_more_carbon_as_the_grid_cleans():
    cfg = years.load(None)
    cfg["assume"]["grid_decline"] = 0.05
    rows = years.lifetime(_home(), ["heat_pump"], 8000, years=10, start=2027, cfg=cfg)
    saved = [r["carbon_saved_kg"] for r in rows]
    assert saved[-1] > saved[0] and all(r["assumed"] for r in rows[1:])
    s = years.summary(rows, 8000)
    assert s["years"] == 10 and s["carbon_saved_t"] > 0


def test_years_cli(tmp_path):
    from pathlib import Path

    ex = Path(__file__).resolve().parents[1] / "examples/glasgow-semi.json"
    f = tmp_path / "factors.json"
    f.write_text(json.dumps({"carbon": {"electricity": {"2027": 0.17}}, "assume": {"gas_growth": 0.02}}))
    assert main(["years", str(ex), "--years", "8", "--factors", str(f), "--grid-decline", "0.04",
                 "--out", str(tmp_path / "o")]) == 0
    out = tmp_path / "o" / "years.csv"
    assert out.read_text().count("\n") == 9 and (tmp_path / "o" / "years.png").exists()


def test_survey_page(tmp_path):
    import re
    import shutil
    import subprocess

    from tamir import survey

    assert main(["survey", "--out", str(tmp_path / "s.html")]) == 0
    html = (tmp_path / "s.html").read_text()
    assert 'name="viewport"' in html and "fetch(" not in html and "http" not in html.split("<script>")[1]
    names = set(re.findall(r'name="(\w+)"', html)) - {"viewport", "robots", "ref"}
    assert names <= set(Home.__dataclass_fields__)
    for k, opts in survey.CHOICES.items():
        assert all(f'value="{o}"' in html for o in opts), k
    if shutil.which("node"):                           # the page's script parses
        js = html.split("<script>")[1].split("</script>")[0]
        (tmp_path / "s.js").write_text(js)
        r = subprocess.run(["node", "--check", str(tmp_path / "s.js")], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr
