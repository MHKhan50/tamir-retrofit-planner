# TAMİR: a transparent home retrofit planner

[![tests](https://github.com/MHKhan50/tamir-retrofit-planner/actions/workflows/tests.yml/badge.svg)](https://github.com/MHKhan50/tamir-retrofit-planner/actions/workflows/tests.yml)

*Tamir* is Turkish for repair (*taamir*, building, in Urdu). TAMİR puts a home's retrofit measures in a sensible
order and shows what each step costs, saves and leaves: **fabric first** (draughts, walls, loft, floor, windows),
**then the heating system**, **then generation** (solar PV). Every number comes from a small heat-loss model you
can check by hand, and every assumption (U-values, degree-days, prices, carbon factors, costs) is an input.

```bash
tamir plan examples/glasgow-semi.json --goal money                       # lowest bills first
tamir plan examples/glasgow-semi.json --goal carbon --grant heat_pump=7500
tamir plan examples/tenement-solid.json --budget 12000
```

## How it works

| Part | Method |
|---|---|
| Heat loss | Σ U·A for walls, roof, windows and floor, plus ventilation 0.33 × air changes × volume (W/K). Party walls, and roofs or floors shared with another flat, lose nothing |
| Annual demand | heat loss × heating degree-days (base 15.5 °C) × 24 h, scaled by a heating-pattern factor, plus hot water, divided by the heating system's efficiency (or a heat pump's seasonal COP) |
| Bills and carbon | per fuel (gas, electricity, off-peak electricity for storage heaters); solar PV offsets own use at the import price and the rest at the export price |
| Plan | within each stage, the measure with the best saving per pound (or carbon per pound) first, until the budget runs out; one heating system; on the money goal, a measure that does not pay back within its life is left out and listed |

## Example: a 95 m² 1930s semi in Glasgow

Unfilled cavity walls, 100 mm loft, old double glazing, a 75%-efficient gas boiler, draughty.

![Two plans for the Glasgow semi](figures/plans_example.png)

- **Lowest bills first** (£12,298): draught-proofing, cavity wall, loft and floor insulation, then 4 kW of solar PV;
  bills fall from about £1,701 to £399 a year. New glazing, a condensing boiler and a heat pump are left out: on
  these prices none pays back within its life.
- **Lowest carbon first** (£30,993): the same four fabric measures, then glazing, an air-source heat pump and PV;
  carbon falls from 4,788 to 31 kg CO₂e a year. The heat pump raises the bill slightly (£34 a year) at a gas price
  of 6.5p and electricity at 27p per kWh, which is why the two goals give different plans.

The same planner on a mid-floor tenement flat with solid walls and storage heaters (`tenement-solid.json`,
£12,000 budget) picks draught-proofing, solid-wall insulation and new double glazing.

## Your own home

Copy an example and set: floor area, storeys, built form (detached, semi, end or mid terrace, flat), wall type, loft
depth, glazing, floor, heating system, air changes and region. Change prices, U-values and costs in
`src/tamir/defaults.json` to your survey, tariff and quotes; grants are passed on the command line, because schemes
and amounts change (for example the Boiler Upgrade Scheme in England and Wales, or Home Energy Scotland).

## Limits

- A simplified steady-state model, not a full SAP or dynamic simulation: good for ordering measures and rough
  savings, not for an EPC rating or a heat-pump sizing.
- The shipped prices, costs and degree-days are illustrative; results move with them.
- Interactions such as ventilation needs after airtightness, condensation risk with solid-wall insulation, or
  listed-building rules need a retrofit assessor.

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check src tests figures && pytest -q
```

## Authors

**Muzammal Hussain** — Software engineer, data scientist and AI researcher based in Glasgow, United Kingdom
(ORCID: 0009-0001-2570-5686).
