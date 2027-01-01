"""tamir plan HOME.json [--budget 15000] [--goal money|carbon] [--grant heat_pump=7500] [--robustness N] [--out D]"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .model import Home
from .plan import plan, report


def _years(args) -> int:
    from . import years

    home = Home(**json.loads(args.home.read_text()))
    grants = {k: float(v) for k, v in (g.split("=", 1) for g in args.grant)}
    steps = plan(home, args.budget, args.goal, grants)
    if not steps:
        print("the plan has no measures for this home and budget")
        return 1
    cfg = years.load(args.factors)
    if args.grid_decline is not None:
        cfg["assume"]["grid_decline"] = args.grid_decline
    net = sum(s.cost - s.grant for s in steps)
    rows = years.lifetime(home, [s.measure for s in steps], net, args.years, args.start, cfg, args.discount)
    years.save(rows, args.out)
    years.figure(rows, args.out / "years.png")
    s = years.summary(rows, net)
    pb = s["payback_year"] or f"not within {s['years']} years"
    print(f"{', '.join(st.measure for st in steps)}: net £{s['net_cost']:,}; saves £{s['total_saving']:,} "
          f"(£{s['discounted_saving']:,} discounted) and {s['carbon_saved_t']} t CO2e over {s['years']} years; "
          f"pays back {pb}; {s['assumed_years']} year(s) use assumed factors or prices")
    print(f"written: {args.out}/years.csv and years.png")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="tamir", description="Home retrofit plan")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan")
    a.add_argument("home", type=Path)
    a.add_argument("--budget", type=float, default=float("inf"))
    a.add_argument("--goal", choices=("money", "carbon"), default="money")
    a.add_argument(
        "--grant", action="append", default=[], help="measure=amount, e.g. heat_pump=7500 (check current schemes)"
    )
    a.add_argument(
        "--robustness",
        type=int,
        default=300,
        metavar="RUNS",
        help="recompute the plan this many times under input uncertainty (0 to skip)",
    )
    a.add_argument("--out", type=Path, default=Path("out"))
    sv = sub.add_parser("survey", help="an offline survey page for a phone that saves home.json")
    sv.add_argument("--out", type=Path, default=Path("survey.html"))
    y = sub.add_parser("years", help="the plan year by year, with changing carbon factors and prices")
    y.add_argument("home", type=Path)
    y.add_argument("--budget", type=float, default=float("inf"))
    y.add_argument("--goal", choices=("money", "carbon"), default="money")
    y.add_argument("--grant", action="append", default=[])
    y.add_argument("--years", type=int, default=15)
    y.add_argument("--start", type=int, default=2027)
    y.add_argument("--factors", type=Path, help="published factors and prices per year, and assumed changes (JSON)")
    y.add_argument("--grid-decline", type=float, help="assumed yearly fall in the grid's carbon factor, e.g. 0.05")
    y.add_argument("--discount", type=float, default=0.035, help="discount rate (HM Treasury Green Book: 3.5%%)")
    y.add_argument("--out", type=Path, default=Path("out"))
    _more_parsers(sub)
    args = p.parse_args(argv)
    if args.cmd == "years":
        return _years(args)
    if args.cmd == "survey":
        from .survey import page

        args.out.write_text(page(), encoding="utf-8")
        print(f"written to {args.out}: open it on the phone (AirDrop, email or a USB cable); it works offline")
        return 0
    if args.cmd != "plan":
        return _more(args)
    home = Home(**json.loads(args.home.read_text()))
    grants = {k: float(v) for k, v in (g.split("=", 1) for g in args.grant)}
    steps = plan(home, args.budget, args.goal, grants)
    args.out.mkdir(parents=True, exist_ok=True)
    text = report(home, steps, args.goal)
    if args.robustness:
        from .uncertainty import assess, markdown

        r = assess(home, args.robustness, args.goal, args.budget, grants)
        text += "\n" + markdown(r)
        unsure = [k for k in r.base_plan if r.chosen.get(k, 0) < 0.9]
        print(
            "robustness: "
            + (
                "every step holds in at least 90% of runs"
                if not unsure
                else f"check before deciding: {', '.join(unsure)}"
            )
        )
    (args.out / "plan.md").write_text(text, encoding="utf-8")
    print(f"{len(steps)} measures; written to {args.out}/plan.md")
    return 0


NATIONS = ("England", "Scotland", "Wales", "Northern Ireland")


def _more_parsers(sub) -> None:
    r = sub.add_parser("report", help="best plan for the budget with grants, price scenarios, heat pump size, "
                       "damp and permission notes, and a rough EPC band before and after")
    r.add_argument("home", type=Path)
    r.add_argument("--budget", type=float, default=15000)
    r.add_argument("--goal", choices=("money", "carbon"), default="money")
    r.add_argument("--nation", choices=NATIONS, default="Scotland")
    r.add_argument("--low-income", action="store_true", help="receives a qualifying benefit (ECO4, Warm Homes, Nest)")
    r.add_argument("--rural", action="store_true")
    r.add_argument("--status", default="", help="listed, conservation area, or empty")
    r.add_argument("--urdu", action="store_true", help="add a summary in Urdu")
    r.add_argument("--out", type=Path, default=Path("out"))
    cb = sub.add_parser("calibrate", help="match the model to real bills or meter data; writes the calibrated home")
    cb.add_argument("home", type=Path)
    cb.add_argument("--gas-kwh", type=float, help="yearly gas use from bills")
    cb.add_argument("--electric-kwh", type=float, help="yearly electric heating use")
    cb.add_argument("--meter", type=Path, help="smart-meter CSV export for the heating fuel (a full year is best)")
    cb.add_argument("--out", type=Path, default=Path("out"))
    sz = sub.add_parser("size", help="design heat loss and the heat pump size to ask installers about")
    sz.add_argument("home", type=Path)
    sz.add_argument("--inside", type=float, default=21.0)
    q = sub.add_parser("quote", help="compare an installer's quote with the typical cost")
    q.add_argument("home", type=Path)
    q.add_argument("--measure", required=True)
    q.add_argument("--price", type=float, required=True)
    b = sub.add_parser("battery", help="what a home battery would save")
    b.add_argument("home", type=Path)
    b.add_argument("--kwh", type=float, default=5.0)
    b.add_argument("--price", type=float, default=4000.0)
    b.add_argument("--offpeak", type=float, help="night price in £/kWh on a time-of-use tariff")
    e = sub.add_parser("epc", help="look up EPC records for a postcode (England and Wales; needs EPC_EMAIL, EPC_KEY)")
    e.add_argument("postcode")
    e.add_argument("--pick", type=int, help="write home.json from record N of the list")
    e.add_argument("--out", type=Path, default=Path("out"))
    pc = sub.add_parser("postcode", help="the weather region used for a postcode")
    pc.add_argument("postcode")
    ph = sub.add_parser("photos", help="windows, boiler and loft insulation from photos (local vision model)")
    ph.add_argument("home", help="home JSON to update")
    ph.add_argument("photos", nargs="+", help="photos named after what they show: window.jpg, boiler.jpg, loft.jpg")
    ph.add_argument("--model", default="qwen2.5vl:7b")
    ph.add_argument("--out", default="")
    pf = sub.add_parser("portfolio", help="several homes (a folder of home JSON files) ranked by saving per pound")
    pf.add_argument("folder", type=Path)
    pf.add_argument("--budget", type=float, default=15000)
    pf.add_argument("--nation", choices=NATIONS, default="Scotland")
    pf.add_argument("--out", type=Path, default=Path("out"))


def _more(a) -> int:
    from dataclasses import asdict

    from . import extras as x

    if a.cmd == "postcode":
        print(x.region_for(a.postcode))
        return 0
    if a.cmd == "epc":
        rows = x.epc_lookup(a.postcode)
        for i, r in enumerate(rows):
            print(f"{i}: {r.get('address')}  band {r.get('current-energy-rating')}  "
                  f"{r.get('total-floor-area')} m²  {r.get('inspection-date')}")
        if a.pick is not None:
            a.out.mkdir(parents=True, exist_ok=True)
            (a.out / "home.json").write_text(json.dumps(asdict(x.home_from_epc(rows[a.pick])), indent=1))
            print(f"written to {a.out}/home.json; check it against the house")
        return 0
    if a.cmd == "photos":
        from . import photos
        home = json.loads(Path(a.home).read_text(encoding="utf-8"))
        found = [photos.ask(Path(f), photos.kind_of(Path(f)), a.model) for f in a.photos]
        for f in found:
            print(f"{f['photo']}: {f['field']} = {f['value'] or '?'} ({f['confidence']}) "
                  + ("USED" if f["used"] else f"not used, {f['why_not']}") + (f" — {f['seen']}" if f["seen"] else ""))
        new = photos.apply(home, found)
        out = Path(a.out or Path(a.home).with_name(Path(a.home).stem + "_from_photos.json"))
        notes = new.pop("_notes")
        out.write_text(json.dumps(new, indent=1), encoding="utf-8")
        out.with_suffix(".notes.txt").write_text("\n".join(notes) + "\n", encoding="utf-8")
        print(f"written to {out}; check it against the house before planning")
        return 0
    if a.cmd == "portfolio":
        homes = {f.stem: Home(**json.loads(f.read_text())) for f in sorted(a.folder.glob("*.json"))}
        rows = x.portfolio(homes, a.budget, nation=a.nation)
        a.out.mkdir(parents=True, exist_ok=True)
        lines = ["| Home | Measures | Net cost | Yearly saving | Band | £ saved per £ |", "|---|---|---|---|---|---|"]
        lines += [f"| {r['home']} | {r['measures']} | £{r['net_cost']:,} | £{r['saving_gbp']:,} | {r['band']} | "
                  f"{r['per_pound']} |" for r in rows]
        (a.out / "portfolio.md").write_text("# Portfolio\n\n" + "\n".join(lines) + "\n", encoding="utf-8")
        print("\n".join(lines))
        return 0
    home = Home(**json.loads(a.home.read_text()))
    if a.cmd == "report":
        r = x.full_report(home, a.budget, a.goal, a.nation, a.low_income, a.rural, a.status,
                          "ur" if a.urdu else "en")
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "report.md").write_text(x.report_md(home, r), encoding="utf-8")
        (a.out / "bills.svg").write_text(x.bills_svg(home, r["plan"]["measures"]), encoding="utf-8")
        (a.out / "band.svg").write_text(x.band_svg(r["band_before"], r["band_after"]), encoding="utf-8")
        print(f"{len(r['plan']['measures'])} measures, net about £{r['plan']['net_cost']:,}, saving about "
              f"£{r['saving_gbp']:,} a year, band {r['band_before'][1]} → {r['band_after'][1]}; "
              f"written to {a.out}/report.md")
    elif a.cmd == "calibrate":
        gas, elec = a.gas_kwh, a.electric_kwh
        if a.meter:
            m = x.meter_csv(a.meter)
            print(f"meter: {m['kwh_per_year']} kWh a year ({m['days']} days of data), night baseload "
                  f"{m['night_baseload_kw']} kW")
            if x.DEFAULTS["heating"][home.heating]["fuel"] == "gas":
                gas = gas or m["kwh_per_year"]
            else:
                elec = elec or m["kwh_per_year"]
        h2, info = x.calibrate(home, gas, elec)
        a.out.mkdir(parents=True, exist_ok=True)
        (a.out / "home_calibrated.json").write_text(json.dumps(asdict(h2), indent=1))
        print(f"model {info['model_kwh']} kWh vs real {info['real_kwh']} kWh ({info['off_by_pct']:+}%); "
              f"demand factor {info['demand_factor']}; written to {a.out}/home_calibrated.json")
        if info["note"]:
            print("note:", info["note"])
    elif a.cmd == "size":
        print(json.dumps(x.heat_pump_size(home, a.inside), indent=1, ensure_ascii=False))
    elif a.cmd == "quote":
        print(json.dumps(x.check_quote(home, a.measure, a.price), indent=1))
    elif a.cmd == "battery":
        print(json.dumps(x.battery(home, a.kwh, a.price, a.offpeak), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
