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

## Easy start (no terminal needed)

1. Download this repository (green **Code** button → **Download ZIP**) and unzip it, or clone it.
2. On a Mac, double-click **`start.command`** (the first time, right-click → Open, because it was downloaded).
   On Windows or Linux, run `python -m tamir.ui` after `pip install -e .`.
3. A page opens in your browser. Pick the task, choose your files, press **Run**. The result and every file it
   writes appear on the page, with download links.

The page runs only on your computer and needs the private link printed in the window; nothing is uploaded anywhere.
It is built from the command line, so it always offers exactly what the tool can do.

## Full report, grants and more

```bash
tamir report examples/glasgow-semi.json --budget 15000 --nation Scotland --urdu      # report.md, bills.svg, band.svg
tamir calibrate examples/glasgow-semi.json --meter examples/meter-gas.csv           # or --gas-kwh 14500 from bills
tamir size examples/glasgow-semi.json                                               # heat pump size to ask about
tamir quote examples/glasgow-semi.json --measure heat_pump --price 12500
tamir battery out/home_calibrated.json --kwh 5 --offpeak 0.08
tamir epc "M1 1AA" --pick 3                                                         # England and Wales register
tamir portfolio examples/portfolio --budget 15000                                   # several homes, best value first
```

| Part | What it does |
|---|---|
| Best plan for the budget | checks every combination of measures (one heating system), so a cheap step never blocks a better one |
| Grants | Boiler Upgrade Scheme, Home Energy Scotland (75% caps, rural uplift), ECO4, Great British Insulation Scheme, Warm Homes: Local Grant, Nest; in a dated file (`grants.json`) you can edit or replace |
| Money | simple and discounted payback and NPV (3.5% Green Book rate, prices rising 2% a year) with energy prices 20% lower and 30% higher |
| Real house | `calibrate` scales heating demand to match bills or a smart-meter export (Octopus, Glow and similar CSVs), saved as `demand_factor` |
| Heat pump size | design heat loss at the region's design outdoor temperature; MCS installers still do the room-by-room calculation |
| Checks | moisture and ventilation (PAS 2035 thinking), listed buildings and conservation areas, quotes against typical costs |
| EPC band | a rough SAP 2012 score before and after (heating, hot water, lighting at SAP prices); not an EPC |
| Region | from the postcode area (`tamir postcode G12 8QQ`) |

The EPC lookup needs a free key from epc.opendatacommunities.org in `EPC_EMAIL` and `EPC_KEY`. Scotland's register
has no open API, so Scottish homes start from a home file.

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

## How sure is a plan?

No survey knows a home's real U-values, air-tightness or future prices exactly. `tamir plan` therefore recomputes the
plan 300 times (`--robustness`), drawing every uncertain input from a wide range: U-values ±25%, air changes ±35%,
degree-days ±10%, prices ±30%, installed costs ±30%, heat-pump seasonal COP 2.5–3.5. Each step gets a verdict:
*safe* (in ≥ 90% of draws), *likely*, *depends on the survey*, or *rarely pays back*, and the bill saving gets a 90%
range instead of one number.

Across eight common UK home types (`eval/robustness_bench.py`, 2 seconds), 19 of the 23 recommended steps
(83%) hold in at least 90% of the draws:

| Home type | Steps in plan | Robust steps | Yearly saving, median (90% range) |
|---|---|---|---|
| pre-1919 solid mid-terrace | 5 | 5 | £1,612 (£1,072–£2,296) |
| 1930s semi, unfilled cavity | 5 | 5 | £1,310 (£885–£1,893) |
| 1970s semi, filled cavity | 3 | 1 | £670 (£462–£901) |
| 1990s detached | 2 | 1 | £661 (£447–£918) |
| 1960s bungalow | 4 | 4 | £1,217 (£853–£1,718) |
| tenement flat, solid walls | 2 | 2 | £423 (£260–£630) |
| electric storage flat | 1 | 0 | £142 (£58–£382) |
| 2010s end-terrace | 1 | 1 | £564 (£434–£734) |

![Which recommendations survive uncertainty](figures/robustness.png)

The steps that do not hold are useful information, not a failure: draught-proofing a home that is already fairly
tight, or topping up a 150 mm loft, depends on numbers a blower-door test or a loft inspection would settle, so the
plan says to measure before spending.

## Your own home

Copy an example and set: floor area, storeys, built form (detached, semi, end or mid terrace, flat), wall type, loft
depth, glazing, floor, heating system, air changes and region. Change prices, U-values and costs in
`src/tamir/defaults.json` to your survey, tariff and quotes; grants are passed on the command line, because schemes
and amounts change (for example the Boiler Upgrade Scheme in England and Wales, or Home Energy Scotland).

## Limits

- A simplified steady-state model, not a full SAP or dynamic simulation: good for ordering measures and rough
  savings, not for an EPC rating or a heat-pump sizing.
- The shipped prices, costs and degree-days are illustrative; results move with them (the robustness check shows
  how much).
- The uncertainty ranges are judgement, not measured distributions; set them in `tamir.uncertainty.RANGES`.
- Interactions such as ventilation needs after airtightness, condensation risk with solid-wall insulation, or
  listed-building rules need a retrofit assessor.

## Development

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
ruff check src tests figures eval && pytest -q
python eval/robustness_bench.py           # robustness across eight home types, 2 seconds
```

## Year by year, and a survey page for a phone

```bash
tamir years examples/glasgow-semi.json --goal carbon --grid-decline 0.05 --factors factors.json
tamir survey --out survey.html
```

**Year by year.** The plan's bills and carbon are recomputed for every year of the measures' life with that year's
carbon factors and prices. `factors.json` holds the published values you have (for example each year's UK
government conversion factor for grid electricity; the 2025 factor was about 14.5% lower than 2024's) and an
assumed yearly change for the years after them (`grid_decline`, `electricity_growth`, `gas_growth`). The output
gives cumulative and discounted savings (3.5%, the HM Treasury Green Book rate, by default), the payback year, and
marks every year that rests on an assumption.

![Bills and carbon saved, year by year](figures/years.png)

*Glasgow semi, carbon goal, grid factor falling 5% a year, electricity prices +2% and gas +3% a year (assumed).
The heat pump's carbon saving grows as the grid cleans, while the solar panels' saving shrinks, so the total stays
nearly flat for this home.*

**Survey page.** One HTML file that works offline on a phone: the surveyor fills in the home with the model's own
choices, sees a rough heat loss on the spot, and saves `home.json` for `tamir plan`. Nothing is sent anywhere.

## Reading a home from photos

```bash
ollama pull qwen2.5vl:7b
tamir photos home.json window.jpg boiler.jpg loft.jpg        # photos named after what they show
```

A local vision model looks at each photo and suggests one field: the glazing from a window, the heating system from
the boiler or heater, and the loft insulation depth from the loft.
- **When a suggestion is used:** only when it is one of TAMİR's allowed values and the model's confidence is
  medium or high.
- **What is recorded:** every answer, with what the model saw, goes in a `.notes.txt` file next to the new home
  file.
- **Privacy:** nothing leaves the computer.

Check the result against the house before planning, because a photo can mislead, for example about loft depth.


## Use it as an MCP server

MCP (Model Context Protocol) is the open standard agents and AI apps use to find and call each other's tools.
`tamir-mcp` (or `python -m tamir.mcp_server`) starts TAMİR as an MCP server over stdio, with no extra packages:
its commands become tools that MUAVİN, other agents, or any MCP client can call. Commands that serve, send, publish
or delete are not offered, so a person still takes those steps. A client configuration looks like:

```json
{"mcpServers": {"tamir": {"command": "tamir-mcp"}}}
```

## Authors

**Muzammal Hussain** — Software engineer, data scientist and AI researcher based in Glasgow, United Kingdom
(ORCID: 0009-0001-2570-5686).
