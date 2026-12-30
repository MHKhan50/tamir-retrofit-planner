"""Extra planning tools: EPC records, real bills and meter data, the best plan for a budget, heat pump sizing,
damp and conservation checks, UK grants, payback and NPV under price scenarios, batteries, a rough EPC band,
quote checks, charts, Urdu summaries and an installer's portfolio.

Every figure here is an estimate for a first conversation. A survey (RdSAP or a heat-loss calculation to
BS EN 12831 / MCS MIS 3005-D) and installer quotes decide the real numbers.
"""
from __future__ import annotations

import base64
import csv
import itertools
import json
import math
import os
import re
import urllib.parse
import urllib.request
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from .model import DEFAULTS, Home, annual, applicable, apply, cost, heat_loss_w_per_k

BLUE, YELLOW, GREEN, RED = "#1F5AA6", "#F2B705", "#5BAE5B", "#D62828"

# --------------------------------------------------------------------------- places and weather

# Postcode areas (letters before the digits) to the nearest region in defaults.json.
POSTCODE_REGION = {
    **dict.fromkeys(["G", "PA", "KA", "ML", "FK", "DG", "PH"], "Glasgow"),
    **dict.fromkeys(["EH", "KY", "TD", "DD"], "Edinburgh"),
    **dict.fromkeys(["AB", "IV", "KW", "ZE", "HS"], "Aberdeen"),
    **dict.fromkeys(["M", "OL", "BL", "WN", "SK", "WA", "L", "CH", "PR", "BB", "LA", "CA", "LS", "BD", "HX", "HD",
                     "WF", "S", "DN", "HU", "YO", "HG", "NE", "SR", "DH", "TS", "DL", "CW"], "Manchester"),
    **dict.fromkeys(["B", "CV", "WS", "WV", "DY", "ST", "TF", "SY", "WR", "HR", "DE", "NG", "LE", "LN", "NN", "PE",
                     "OX", "GL", "MK"], "Birmingham"),
    **dict.fromkeys(["E", "EC", "N", "NW", "SE", "SW", "W", "WC", "BR", "CR", "DA", "EN", "HA", "IG", "KT", "RM",
                     "SM", "TW", "UB", "AL", "CM", "SS", "CO", "IP", "NR", "CB", "SG", "LU", "HP", "SL", "RG", "GU",
                     "ME", "CT", "TN", "RH", "BN", "PO", "SO", "BH", "SP", "SN", "BA", "BS", "TA", "DT", "EX", "TQ",
                     "PL", "TR"], "London"),
    **dict.fromkeys(["CF", "NP", "SA", "LD", "LL"], "Cardiff"),
    "BT": "Belfast",
}
# Outside design temperature (°C) used to size heating, roughly the CIBSE 99.6% value for each region.
DESIGN_TEMP = {"Glasgow": -3.9, "Edinburgh": -3.4, "Aberdeen": -4.4, "Manchester": -2.2, "Birmingham": -3.4,
               "London": -1.8, "Cardiff": -1.6, "Belfast": -2.3}


def region_for(postcode: str) -> str:
    m = re.match(r"\s*([A-Za-z]{1,2})\d", postcode or "")
    if not m:
        raise ValueError(f"not a UK postcode: {postcode!r}")
    area = m.group(1).upper()
    return POSTCODE_REGION.get(area) or POSTCODE_REGION.get(area[0]) or "Birmingham"


# --------------------------------------------------------------------------- EPC register

EPC_URL = "https://epc.opendatacommunities.org/api/v1/domestic/search"
WALLS = [("cavity wall, as built, no insulation", "cavity_unfilled"), ("cavity wall, filled", "cavity_filled"),
         ("cavity wall, as built, insulated", "cavity_filled"), ("solid brick", "solid"), ("sandstone", "solid"),
         ("granite", "solid"), ("timber frame", "timber"), ("with external insulation", "solid_insulated"),
         ("with internal insulation", "solid_insulated")]


def epc_lookup(postcode: str, email: str | None = None, key: str | None = None, opener=None) -> list[dict]:
    """Certificates for a postcode from the England and Wales EPC register (free key from
    epc.opendatacommunities.org; set EPC_EMAIL and EPC_KEY). Scotland's register has no open API."""
    email, key = email or os.environ.get("EPC_EMAIL"), key or os.environ.get("EPC_KEY")
    if not (email and key):
        raise RuntimeError("set EPC_EMAIL and EPC_KEY (free from epc.opendatacommunities.org)")
    url = EPC_URL + "?" + urllib.parse.urlencode({"postcode": postcode, "size": 100})
    token = base64.b64encode(f"{email}:{key}".encode()).decode()
    req = urllib.request.Request(url, headers={"Accept": "application/json", "Authorization": f"Basic {token}"})
    with (opener or urllib.request.urlopen)(req) as r:
        return json.loads(r.read().decode() or "{}").get("rows", [])


def home_from_epc(row: dict) -> Home:
    """A starting Home from one EPC record. Check it against the house: EPC descriptions are often out of date."""
    def low(k):
        return str(row.get(k) or "").lower()
    wall = next((v for text, v in WALLS if text in low("walls-description")), "cavity_unfilled")
    m = re.search(r"(\d+)\s*mm", low("roof-description"))
    loft = int(m.group(1)) if m else (0 if "no insulation" in low("roof-description") else 100)
    glaz = low("windows-description")
    glazing = ("single" if "single" in glaz else "triple" if "triple" in glaz else
               "double_new" if "high performance" in glaz else "double_old")
    heat = low("mainheat-description")
    heating = ("heat_pump" if "heat pump" in heat else "electric_storage" if "storage" in heat else
               "gas_boiler_condensing" if "condensing" in heat or low("mainheat-energy-eff") in ("good", "very good")
               else "gas_boiler_old")
    form = low("built-form").replace("-", "_").replace(" ", "_")
    form = {"semi_detached": "semi", "end_terrace": "end_terrace", "mid_terrace": "mid_terrace",
            "detached": "detached"}.get(form, "flat" if "flat" in low("property-type") else "semi")
    region = region_for(row.get("postcode", "")) if row.get("postcode") else "Birmingham"
    return Home(floor_area=float(row.get("total-floor-area") or 90), storeys=1 if form == "flat" else 2, wall=wall,
                loft_mm=loft, glazing=glazing, heating=heating, built_form=form,
                roof_space="none" if form == "flat" and "another dwelling above" in low("roof-description")
                else "loft", region=region)


# --------------------------------------------------------------------------- real bills and meter data

def calibrate(home: Home, gas_kwh: float | None = None, elec_heating_kwh: float | None = None) -> tuple[Home, dict]:
    """Scale the model's heating demand so its heating fuel matches the real yearly use (from bills or the
    meter). Hot water stays as modelled. The factor goes into the home file as demand_factor, so every plan
    after that starts from the real house rather than the textbook one."""
    fuel = DEFAULTS["heating"][home.heating]["fuel"]
    real = gas_kwh if fuel == "gas" else elec_heating_kwh
    if not real or real <= 0:
        raise ValueError("give the yearly gas kWh (gas heating) or electric heating kWh")
    a = annual(replace(home, demand_factor=1.0))
    eff = DEFAULTS["heating"][home.heating]["efficiency"]
    hot = DEFAULTS["hot_water_kwh_per_m2"] * home.floor_area / eff
    space = a["delivered_kwh"] - hot
    factor = (real - hot) / space if space > 0 else 1.0
    note = ""
    if factor < 0.4 or factor > 1.8:
        note = "the model is far from the bills: check the floor area, how many rooms are heated and the heating hours"
    factor = round(min(2.5, max(0.2, factor)), 3)
    h2 = replace(home, demand_factor=factor)
    return h2, {"model_kwh": round(a["delivered_kwh"]), "real_kwh": round(real), "demand_factor": factor,
                "off_by_pct": round(100 * (a["delivered_kwh"] - real) / real, 1), "note": note}


def meter_csv(path: Path) -> dict:
    """Half-hourly or hourly smart-meter export (Octopus, Glow/Bright, n3rgy and similar):
    yearly kWh, typical night baseload (kW) and the share used in winter (Nov–Mar)."""
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    head = [h.strip().lower() for h in rows[0]]
    ki = next(i for i, h in enumerate(head) if "consumption" in h or "kwh" in h or h in ("value", "usage"))
    ti = next(i for i, h in enumerate(head) if "start" in h or "time" in h or "date" in h)
    pts = []
    for r in rows[1:]:
        if len(r) <= max(ki, ti) or not r[ki].strip():
            continue
        t = datetime.fromisoformat(r[ti].strip().replace("Z", "+00:00")[:19].replace("T", " "))
        pts.append((t, float(r[ki])))
    if not pts:
        raise ValueError("no readings found")
    pts.sort()
    span_days = max(1.0, (pts[-1][0] - pts[0][0]).total_seconds() / 86400 + 1 / 48)
    total = sum(v for _, v in pts)
    step_h = max(0.25, min(1.0, ((pts[1][0] - pts[0][0]).total_seconds() / 3600) if len(pts) > 1 else 0.5))
    night = sorted(v / step_h for t, v in pts if 1 <= t.hour < 5)
    winter = sum(v for t, v in pts if t.month in (11, 12, 1, 2, 3))
    return {"days": round(span_days), "kwh": round(total, 1), "kwh_per_year": round(total * 365 / span_days),
            "night_baseload_kw": round(night[len(night) // 2], 2) if night else None,
            "winter_share": round(winter / total, 2) if total else 0.0}


# --------------------------------------------------------------------------- planning helpers

def _bill(h: Home, scenario: float = 1.0) -> float:
    if scenario == 1.0:
        return annual(h)["bill_gbp"]
    prices = {**DEFAULTS["prices"], **h.tariff}
    return annual(replace(h, tariff={k: v * scenario for k, v in prices.items()}))["bill_gbp"]


def optimal(home: Home, budget: float, goal: str = "money", grants: dict | None = None,
            exclude: set | None = None) -> dict:
    """Best set of measures within a budget, checking every combination (at most one heating system).
    The step-by-step planner can miss this when a cheap measure blocks a better expensive one."""
    grants, exclude = grants or {}, exclude or set()
    names = [m for m in DEFAULTS["measures"] if m not in exclude and applicable(home, m)]
    key = "bill_gbp" if goal == "money" else "carbon_kg"
    base = annual(home)
    best = {"measures": [], "net_cost": 0.0, "saving": 0.0}
    for r in range(1, len(names) + 1):
        for combo in itertools.combinations(names, r):
            if sum(DEFAULTS["measures"][m]["stage"] == "heating" for m in combo) > 1:
                continue
            h, net = home, 0.0
            for m in sorted(combo, key=lambda x: ("fabric", "heating", "generation").index(
                    DEFAULTS["measures"][x]["stage"])):
                net += max(0.0, cost(h, m) - grants.get(m, 0.0))
                h = apply(h, m)
            if net > budget:
                continue
            gain = base[key] - annual(h)[key]
            if gain > best["saving"] + 1e-9 or (abs(gain - best["saving"]) < 1e-9 and net < best["net_cost"]):
                best = {"measures": list(combo), "net_cost": round(net), "saving": round(gain),
                        "bill_after": round(annual(h)["bill_gbp"]), "carbon_after": round(annual(h)["carbon_kg"])}
    best["goal"] = goal
    return best


def npv(net_cost: float, yearly_saving: float, life: int, rate: float = 0.035, escalation: float = 0.02) -> dict:
    """Net present value and discounted payback. 3.5% is the HM Treasury Green Book discount rate;
    escalation is the yearly rise in energy prices above inflation."""
    pv, pay = -net_cost, None
    for y in range(1, life + 1):
        pv += yearly_saving * (1 + escalation) ** (y - 1) / (1 + rate) ** y
        if pay is None and pv >= 0:
            pay = y
    return {"npv": round(pv), "discounted_payback_years": pay,
            "simple_payback_years": round(net_cost / yearly_saving, 1) if yearly_saving > 0 else None}


SCENARIOS = {"low": 0.8, "central": 1.0, "high": 1.3}


def scenarios(home: Home, measures: list[str], grants: dict | None = None) -> list[dict]:
    """Saving and NPV for the plan if energy prices end 20% lower or 30% higher than today."""
    grants = grants or {}
    out = []
    for name, f in SCENARIOS.items():
        h, net = home, 0.0
        for m in measures:
            net += max(0.0, cost(h, m) - grants.get(m, 0.0))
            h = apply(h, m)
        sav = _bill(home, f) - _bill(h, f)
        life = min((DEFAULTS["measures"][m]["life_years"] for m in measures), default=20)
        out.append({"scenario": name, "price_factor": f, "saving_gbp": round(sav), **npv(net, sav, life)})
    return out


def battery(home: Home, kwh: float = 5.0, price: float = 4000.0, offpeak: float | None = None) -> dict:
    """A home battery: more of the solar used at home and, with a time-of-use tariff, cheap night power used
    in the evening. Rough: one cycle a day, 90% round trip, at most 80% of the battery used."""
    d = DEFAULTS
    prices = {**d["prices"], **home.tariff}
    pv = annual(home)["pv_kwh"]
    usable = kwh * 0.8 * 0.9
    shifted_pv = min(pv * (1 - d["pv_self_use"]), usable * 200)  # sunny-ish days
    gain = shifted_pv * (prices["electricity"] - prices["export"])
    night = offpeak if offpeak is not None else prices.get("electricity_offpeak", prices["electricity"])
    arbitrage = max(0.0, usable * (365 - 200 if pv else 365) * (prices["electricity"] - night / 0.9))
    sav = gain + arbitrage
    return {"battery_kwh": kwh, "solar_moved_kwh": round(shifted_pv), "saving_gbp": round(sav),
            **npv(price, sav, 12)}


def heat_pump_size(home: Home, inside: float = 21.0) -> dict:
    """Design heat loss at the region's design outdoor temperature, and the heat pump size to ask installers
    about. MCS installers must do a room-by-room calculation; this is the whole-house check of it."""
    t = DESIGN_TEMP.get(home.region, -3.0)
    w = heat_loss_w_per_k(home) * (inside - t)
    sizes = [5, 6, 7, 8.5, 10, 11.2, 12, 14, 16]
    kw = w / 1000
    return {"design_outdoor_c": t, "design_heat_loss_kw": round(kw, 2),
            "suggested_unit_kw": next((s for s in sizes if s >= kw * 1.05), sizes[-1]),
            "watts_per_m2": round(w / home.floor_area), "note": "check radiator sizes for 45–50 °C flow"}


def damp_risk(before: Home, after: Home, measures: list[str]) -> list[str]:
    """Moisture warnings from the PAS 2035 way of thinking: insulate and ventilate together."""
    w = []
    if after.air_changes < 0.5 or ("draught_proofing" in measures and after.air_changes <= 0.7):
        w.append("air-tightness improves: plan continuous extract fans or trickle vents (PAS 2035 ventilation)")
    if "solid_wall" in measures:
        w.append("solid wall insulation: use vapour-open materials on old stone or brick and fix rain penetration "
                 "and pointing first; check thermal bridges at floors and window reveals")
    if "cavity_wall" in measures and before.region in ("Glasgow", "Aberdeen", "Belfast", "Cardiff"):
        w.append("exposed wet area: confirm the cavity suits filling (exposure zone, cavity width, ties)")
    if "floor_insulation" in measures:
        w.append("suspended floor: keep the air bricks clear so the void stays ventilated")
    if "loft_insulation" in measures:
        w.append("loft: keep eaves ventilation paths open and insulate the cold water tank and pipes")
    return w


def conservation(home: Home, status: str) -> tuple[set, list[str]]:
    """Measures to leave out or check for a listed building or conservation area."""
    s = status.lower()
    if s in ("", "none"):
        return set(), []
    notes, ex = [], set()
    if "listed" in s:
        ex |= {"solid_wall", "glazing"}
        notes.append("listed building: listed building consent for wall insulation, windows, PV and outdoor units; "
                     "secondary glazing is usually the accepted route")
    if "conservation" in s:
        notes.append("conservation area: external wall insulation, front-facing PV and front window changes "
                     "usually need permission; heat pump units in view of the street may too")
    return ex, notes


def load_grants(path: Path | None = None) -> dict:
    return json.loads((path or Path(__file__).with_name("grants.json")).read_text(encoding="utf-8"))


def grants_for(home: Home, nation: str, low_income: bool = False, owner: bool = True,
               rural: bool = False, path: Path | None = None) -> tuple[dict, list[str]]:
    """Grant amount by measure for this home (the cap, or the scheme's share of the typical cost if lower),
    and the schemes they come from. A measure marked "full" may be fully funded. Schemes change: the file is
    dated."""
    g, out, notes = load_grants(path), {}, []
    for s in g["schemes"]:
        if nation not in s["nations"] or (s.get("owner_only") and not owner):
            continue
        if s.get("low_income") and not low_income:
            continue
        share = s.get("max_share", 1.0)
        for m, amt in s["measures"].items():
            if m not in DEFAULTS["measures"] or not applicable(home, m):
                continue
            c = cost(home, m)
            cap = c if amt == "full" else float(amt) + (s.get("rural_uplift", 0) if rural and m == "heat_pump" else 0)
            amount = round(min(cap, share * c if m in s.get("share_applies_to", s["measures"]) else cap))
            if amount > out.get(m, 0):
                out[m] = amount
        notes.append(f"{s['name']}: {s['summary']} ({s['url']})")
    return out, [f"grant figures as of {g['as_of']}; check before deciding"] + notes


SAP_PRICES = {"gas": 0.0348, "electricity": 0.1319, "electricity_offpeak": 0.0550, "export": 0.1319}


def epc_band(home: Home) -> tuple[int, str]:
    """A rough SAP 2012 score from the model's running cost at SAP 2012 fuel prices
    (heating, hot water, lighting and gas standing charge; ECF = 0.42 × cost / (area + 45);
    SAP = 117 − 121·log10(ECF), or 100 − 13.95·ECF below 3.5).
    Not an EPC: only an accredited assessor produces one, and RdSAP counts lighting and more."""
    a = annual(replace(home, tariff=dict(SAP_PRICES), demand_factor=1.0))
    lighting = 9.3 * home.floor_area * SAP_PRICES["electricity"]
    standing = 120.0 if DEFAULTS["heating"][home.heating]["fuel"] == "gas" else 0.0
    ecf = 0.42 * max(0.0, a["bill_gbp"] + lighting + standing) / (home.floor_area + 45)
    sap = 100 - 13.95 * ecf if ecf < 3.5 else 117 - 121 * math.log10(ecf)
    score = max(1, min(100, round(sap)))
    band = next(b for lim, b in ((92, "A"), (81, "B"), (69, "C"), (55, "D"), (39, "E"), (21, "F"), (0, "G"))
                if score >= lim)
    return score, band


def check_quote(home: Home, measure: str, quote: float) -> dict:
    typical = cost(home, measure)
    ratio = quote / typical if typical else 0
    verdict = ("much lower than typical: check what is included and the installer's accreditation" if ratio < 0.6
               else "in the usual range" if ratio <= 1.4
               else "high: ask for an itemised quote and get two more")
    return {"measure": measure, "quote": round(quote), "typical": round(typical), "ratio": round(ratio, 2),
            "verdict": verdict}


# --------------------------------------------------------------------------- pictures and reports

def bills_svg(home: Home, measures: list[str], w: int = 640, h: int = 300) -> str:
    """Bar chart: yearly bill now and after each step."""
    labels, vals, hh = ["Now"], [annual(home)["bill_gbp"]], home
    for m in measures:
        hh = apply(hh, m)
        labels.append(DEFAULTS["measures"][m]["label"].split(",")[0][:16])
        vals.append(annual(hh)["bill_gbp"])
    top = max(max(vals), 1.0)
    bw = (w - 60) / len(vals)
    bars = []
    for i, (lab, v) in enumerate(zip(labels, vals, strict=True)):
        bh = max(0.0, v) / top * (h - 80)
        x = 40 + i * bw
        col = BLUE if i == 0 else GREEN
        bars.append(f'<rect x="{x + 4:.0f}" y="{h - 40 - bh:.0f}" width="{bw - 8:.0f}" height="{bh:.0f}" '
                    f'fill="{col}"/><text x="{x + bw / 2:.0f}" y="{h - 44 - bh:.0f}" font-size="11" '
                    f'text-anchor="middle">£{v:,.0f}</text><text x="{x + bw / 2:.0f}" y="{h - 24}" font-size="9" '
                    f'text-anchor="middle">{lab}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" font-family="sans-serif">'
            f'<text x="10" y="18" font-size="14">Yearly bill after each step</text>{"".join(bars)}</svg>')


def band_svg(before: tuple[int, str], after: tuple[int, str]) -> str:
    cols = {"A": GREEN, "B": GREEN, "C": GREEN, "D": YELLOW, "E": YELLOW, "F": RED, "G": RED}
    parts = []
    for i, (lab, (score, band)) in enumerate((("Now", before), ("After", after))):
        x = 20 + i * 150
        parts.append(f'<rect x="{x}" y="30" width="130" height="60" rx="8" fill="{cols[band]}"/>'
                     f'<text x="{x + 65}" y="68" font-size="26" text-anchor="middle" fill="#fff">{band} {score}</text>'
                     f'<text x="{x + 65}" y="22" font-size="12" text-anchor="middle">{lab}</text>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="320" height="110" font-family="sans-serif">'
            + "".join(parts) + "</svg>")


def urdu_summary(home: Home, measures: list[str], net: float, saving: float) -> str:
    names = "، ".join(DEFAULTS["measures"][m]["label"] for m in measures) or "کوئی کام نہیں"
    b0, b1 = epc_band(home)[1], epc_band(_after(home, measures))[1]
    return (f"اس گھر کے لیے تجویز کردہ کام: {names}۔ کل خرچ (گرانٹ کے بعد) تقریباً £{net:,.0f}، "
            f"سالانہ بچت تقریباً £{saving:,.0f}۔ اندازاً درجہ {b0} سے {b1}۔ "
            "یہ ابتدائی اندازہ ہے؛ سروے اور انسٹالر کے کوٹ سے حتمی رقم طے ہوگی۔")


def _after(home: Home, measures: list[str]) -> Home:
    for m in measures:
        home = apply(home, m)
    return home


def full_report(home: Home, budget: float, goal: str = "money", nation: str = "Scotland",
                low_income: bool = False, rural: bool = False, status: str = "", lang: str = "en") -> dict:
    """Everything for one home: grants, the best plan for the budget, payback under price scenarios,
    heat pump size, damp and conservation notes, rough EPC band before and after."""
    grants, gnotes = grants_for(home, nation, low_income=low_income, rural=rural)
    ex, cnotes = conservation(home, status)
    best = optimal(home, budget, goal, grants, ex)
    ms = best["measures"]
    after = _after(home, ms)
    sav = annual(home)["bill_gbp"] - annual(after)["bill_gbp"]
    out = {"plan": best, "grants": grants, "grant_notes": gnotes, "conservation": cnotes,
           "scenarios": scenarios(home, ms, grants) if ms else [],
           "heat_pump": heat_pump_size(after if "heat_pump" in ms else home),
           "damp": damp_risk(home, after, ms), "band_before": epc_band(home), "band_after": epc_band(after),
           "saving_gbp": round(sav)}
    if lang == "ur":
        out["urdu"] = urdu_summary(home, ms, best["net_cost"], sav)
    return out


def report_md(home: Home, r: dict) -> str:
    p = r["plan"]
    lines = ["# Retrofit plan", "", f"Rough EPC band now **{r['band_before'][1]} ({r['band_before'][0]})**, "
             f"after the plan **{r['band_after'][1]} ({r['band_after'][0]})** (estimate, not an EPC).", "",
             f"## Best plan within the budget ({p['goal']})", ""]
    for m in p["measures"]:
        g = r["grants"].get(m, 0)
        lines.append(f"- {DEFAULTS['measures'][m]['label']}: about £{cost(home, m):,.0f}"
                     + (f", grant up to £{g:,.0f} if eligible" if g else ""))
    lines += ["", f"Net cost about **£{p['net_cost']:,}**, yearly saving about **£{r['saving_gbp']:,}**.", "",
              "## Energy prices", "", "| Prices | Yearly saving | NPV | Payback (discounted) |", "|---|---|---|---|"]
    for s in r["scenarios"]:
        lines.append(f"| {s['scenario']} (×{s['price_factor']}) | £{s['saving_gbp']:,} | £{s['npv']:,} | "
                     f"{s['discounted_payback_years'] or 'beyond the life'} |")
    hp = r["heat_pump"]
    lines += ["", "## Heat pump size", "",
              f"Design heat loss about {hp['design_heat_loss_kw']} kW at {hp['design_outdoor_c']} °C outside "
              f"({hp['watts_per_m2']} W/m²): ask installers about a {hp['suggested_unit_kw']} kW unit; "
              f"{hp['note']}.", ""]
    for title, items in (("Moisture and ventilation", r["damp"]), ("Permissions", r["conservation"]),
                         ("Grants", r["grant_notes"])):
        if items:
            lines += [f"## {title}", ""] + [f"- {x}" for x in items] + [""]
    if r.get("urdu"):
        lines += ["## خلاصہ", "", r["urdu"], ""]
    return "\n".join(lines)


def portfolio(homes: dict[str, Home], budget: float, goal: str = "money", nation: str = "Scotland") -> list[dict]:
    """For an installer or landlord: the best plan for each home, ranked by saving per pound."""
    rows = []
    for name, h in homes.items():
        r = full_report(h, budget, goal, nation)
        p = r["plan"]
        rows.append({"home": name, "measures": ", ".join(p["measures"]), "net_cost": p["net_cost"],
                     "saving_gbp": r["saving_gbp"], "band": f"{r['band_before'][1]}→{r['band_after'][1]}",
                     "per_pound": round(r["saving_gbp"] / p["net_cost"], 3) if p["net_cost"] else 0})
    return sorted(rows, key=lambda x: -x["per_pound"])


def home_dict(h: Home) -> dict:
    return asdict(h)
