"""A transparent steady-state heat-loss model of a home and the retrofit measures that change it.

Annual space-heating demand = Σ(U·A) + ventilation loss, times heating degree-days × 24 h, divided by the heating
system's efficiency. It is the same arithmetic as a simplified SAP/RdSAP fabric calculation, kept small enough
to check by hand. Every default (U-values, degree-days, prices, carbon factors, measure costs) is an input in
`defaults.json`; the shipped values are illustrative and should be replaced with a survey and current tariffs.
"""

from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

DEFAULTS = json.loads((Path(__file__).with_name("defaults.json")).read_text())


@dataclass
class Home:
    floor_area: float  # m², all floors
    storeys: int = 2
    wall: str = "cavity_unfilled"  # cavity_unfilled | cavity_filled | solid | timber
    loft_mm: int = 100  # loft insulation depth
    glazing: str = "double_old"  # single | double_old | double_new | triple
    floor: str = "suspended_uninsulated"
    heating: str = "gas_boiler_old"  # gas_boiler_old | gas_boiler_condensing | electric_storage | heat_pump
    air_changes: float = 1.0  # per hour (draughty ~1.5, average ~1.0, tight ~0.5)
    roof_space: str = "loft"  # loft | flat | room_in_roof | none (a flat with a flat above)
    built_form: str = "semi"  # detached | semi | end_terrace | mid_terrace | flat
    ground_floor: bool = True  # False for a flat above another flat
    region: str = "Glasgow"
    solar_pv_kw: float = 0.0
    tariff: dict = field(default_factory=dict)  # overrides for prices
    demand_factor: float = 1.0  # set by calibrating against real bills or meter data (tamir calibrate)


def geometry(h: Home) -> dict[str, float]:
    """Rough element areas for a typical UK house of this floor area (the same proportions RdSAP assumes)."""
    footprint = h.floor_area / h.storeys
    perimeter = 4 * footprint**0.5 * 1.1
    wall_gross = perimeter * 2.5 * h.storeys
    window = 0.18 * h.floor_area
    return {
        "floor": footprint,
        "roof": footprint,
        "window": window,
        "wall": max(0.0, wall_gross - window),
        "volume": h.floor_area * 2.5,
    }


def u_values(h: Home, d: dict = DEFAULTS) -> dict[str, float]:
    u = d["u_values"]
    loft = min(u["loft_by_mm"], key=lambda k: abs(int(k) - h.loft_mm))
    return {
        "wall": u["wall"][h.wall],
        "roof": u["loft_by_mm"][loft],
        "window": u["glazing"][h.glazing],
        "floor": u["floor"][h.floor],
    }


def heat_loss_w_per_k(h: Home, d: dict = DEFAULTS) -> float:
    """Fabric (U·A) plus ventilation loss. Party walls with a heated neighbour, and roofs or floors shared with
    another flat, lose no heat and are left out."""
    g, u = geometry(h), u_values(h, d)
    area = dict(g)
    area["wall"] = g["wall"] * d["exposed_wall_share"][h.built_form]
    if h.roof_space == "none":
        area["roof"] = 0.0
    if not h.ground_floor:
        area["floor"] = 0.0
    fabric = sum(u[k] * area[k] for k in ("wall", "roof", "window", "floor"))
    vent = 0.33 * h.air_changes * g["volume"]
    return fabric + vent


def annual(h: Home, d: dict = DEFAULTS) -> dict[str, float]:
    """Delivered energy (kWh), bill (£) and carbon (kg CO₂e) for space heating plus a fixed hot-water share, less PV."""
    hdd = d["degree_days"][h.region]
    demand = heat_loss_w_per_k(h, d) * hdd * 24 / 1000 * d["intermittency"] * h.demand_factor  # kWh of heat
    hot_water = d["hot_water_kwh_per_m2"] * h.floor_area
    sys = d["heating"][h.heating]
    delivered = (demand + hot_water) / sys["efficiency"]
    prices = {**d["prices"], **h.tariff}
    fuel = sys["fuel"]
    pv = h.solar_pv_kw * d["pv_kwh_per_kw"][h.region]
    pv_used = pv * d["pv_self_use"]
    elec_kwh = delivered if fuel.startswith("electricity") else 0.0
    cost = delivered * prices[fuel] - pv_used * prices["electricity"] - (pv - pv_used) * prices["export"]
    carbon = delivered * d["carbon"][fuel] - pv * d["carbon"]["electricity"]
    return {
        "heat_demand_kwh": demand,
        "delivered_kwh": delivered,
        "electric_heating_kwh": elec_kwh,
        "pv_kwh": pv,
        "bill_gbp": cost,
        "carbon_kg": carbon,
    }


def apply(h: Home, measure: str) -> Home:
    """The home after one measure."""
    h2 = deepcopy(h)
    change = DEFAULTS["measures"][measure]["sets"]
    for k, v in change.items():
        if k == "solar_pv_kw":
            h2.solar_pv_kw = max(h2.solar_pv_kw, v)
        elif k == "air_changes":
            h2.air_changes = min(h2.air_changes, v)
        else:
            setattr(h2, k, v)
    return h2


def applicable(h: Home, measure: str) -> bool:
    m = DEFAULTS["measures"][measure]
    for k, allowed in m.get("only_if", {}).items():
        if getattr(h, k) not in allowed:
            return False
    sets = m["sets"]
    return (
        not all(getattr(h, k) == v for k, v in sets.items() if k not in ("solar_pv_kw", "air_changes"))
        or ("solar_pv_kw" in sets and h.solar_pv_kw < sets["solar_pv_kw"])
        or ("air_changes" in sets and h.air_changes > sets["air_changes"])
    )


def cost(h: Home, measure: str) -> float:
    """Installed cost; wall measures are priced on the exposed wall only."""
    m = DEFAULTS["measures"][measure]
    g = dict(geometry(h))
    g["wall"] *= DEFAULTS["exposed_wall_share"][h.built_form]
    return m.get("fixed", 0.0) + m.get("per_m2", 0.0) * g.get(m.get("area", "floor"), 0.0)
