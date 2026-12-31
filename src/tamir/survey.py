"""A survey page for a phone: one self-contained HTML file, no server and no internet, that a surveyor opens on a
phone during a home visit. It asks for the home's details with the same choices TAMİR's model knows, checks them,
works out a rough heat loss on the spot, and saves `home.json` for `tamir plan`. Nothing is sent anywhere."""

from __future__ import annotations

import html
import json

from .model import DEFAULTS

CHOICES = {
    "wall": ["cavity_unfilled", "cavity_filled", "solid", "timber"],
    "glazing": ["single", "double_old", "double_new", "triple"],
    "floor": list(DEFAULTS["u_values"]["floor"]),
    "heating": ["gas_boiler_old", "gas_boiler_condensing", "electric_storage", "heat_pump"],
    "roof_space": ["loft", "flat", "room_in_roof", "none"],
    "built_form": ["detached", "semi", "end_terrace", "mid_terrace", "flat"],
    "region": list(DEFAULTS["degree_days"]),
}
LABELS = {"floor_area": "Floor area, all floors (m²)", "storeys": "Storeys", "wall": "Walls", "loft_mm":
          "Loft insulation (mm)", "glazing": "Windows", "floor": "Ground floor", "heating": "Heating",
          "air_changes": "Draughts (air changes an hour)", "roof_space": "Roof", "built_form": "Built form",
          "ground_floor": "Has a ground floor of its own", "region": "Nearest city", "solar_pv_kw": "Solar panels (kW)"}


def _select(name: str) -> str:
    opts = "".join(f'<option value="{o}">{html.escape(o.replace("_", " "))}</option>' for o in CHOICES[name])
    return f'<label>{LABELS[name]}<select name="{name}">{opts}</select></label>'


def _num(name: str, value, lo, hi, step) -> str:
    return (f'<label>{LABELS[name]}<input name="{name}" type="number" inputmode="decimal" value="{value}" '
            f'min="{lo}" max="{hi}" step="{step}" required></label>')


def page(title: str = "Home survey") -> str:
    fields = "".join([
        _num("floor_area", 90, 15, 1000, 1), _num("storeys", 2, 1, 5, 1), _select("built_form"), _select("wall"),
        _select("roof_space"), _num("loft_mm", 100, 0, 400, 25), _select("glazing"), _select("floor"),
        '<label class="tick"><input name="ground_floor" type="checkbox" checked> '
        f'{LABELS["ground_floor"]}</label>', _select("heating"),
        '<label>Draughts<select name="air_changes"><option value="1.5">Draughty</option>'
        '<option value="1.0" selected>Average</option><option value="0.5">Tight</option></select></label>',
        _select("region"), _num("solar_pv_kw", 0, 0, 20, 0.1),
        '<label>Address or reference (stays in the file name only)<input name="ref" maxlength="60"></label>'])
    u = json.dumps(DEFAULTS["u_values"])
    dd = json.dumps(DEFAULTS["degree_days"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)}</title><style>
body{{font-family:system-ui,-apple-system,sans-serif;margin:0;padding:16px;background:#f6f7f9;color:#1c1c1c}}
h1{{color:#1F5AA6;font-size:1.4rem;margin:.2rem 0 1rem}}form{{display:grid;gap:12px}}
label{{display:grid;gap:4px;font-size:.95rem;font-weight:600}}label.tick{{display:flex;gap:8px;align-items:center}}
input,select{{font-size:1.05rem;padding:12px;border:1px solid #c9ced6;border-radius:10px;background:#fff;width:100%;
box-sizing:border-box}}input[type=checkbox]{{width:24px;height:24px}}
button{{font-size:1.1rem;padding:14px;border:0;border-radius:12px;background:#1F5AA6;color:#fff;font-weight:700}}
.card{{background:#fff;border-radius:12px;padding:12px;border-left:5px solid #5BAE5B;margin:12px 0}}
.warn{{border-left-color:#F2B705}}@media(min-width:700px){{form{{grid-template-columns:1fr 1fr}}
button,.wide{{grid-column:1/-1}}body{{max-width:820px;margin:auto}}}}</style></head><body>
<h1>{html.escape(title)}</h1><p>Works offline. The answers stay on this phone until you save the file.</p>
<form id="f">{fields}<div id="est" class="card wide">Fill in the details for a rough heat loss.</div>
<button type="submit">Save home.json</button></form>
<script>
const U={u},DD={dd};
function data(){{const f=new FormData(document.getElementById('f'));const o={{}};
 for(const[k,v]of f.entries()){{if(k!=='ref')o[k]=v;}}
 for(const k of['floor_area','storeys','loft_mm','air_changes','solar_pv_kw'])o[k]=Number(o[k]);
 o.storeys=Math.round(o.storeys);o.loft_mm=Math.round(o.loft_mm);o.ground_floor=f.get('ground_floor')==='on';
 return o;}}
function estimate(){{const h=data();const per=h.floor_area/Math.max(1,h.storeys);const side=Math.sqrt(per);
 const wall=4*side*2.5*h.storeys*0.8,win=0.18*h.floor_area;
 const lofts=Object.keys(U.loft_by_mm).map(Number).sort((a,b)=>a-b);let lu=U.loft_by_mm[lofts[0]];
 for(const m of lofts)if(h.loft_mm>=m)lu=U.loft_by_mm[m];
 const hl=wall*(U.wall[h.wall]||1.5)+win*(U.glazing[h.glazing]||2.8)+(h.roof_space==='none'?0:per*lu)
 +(h.ground_floor?per*(U.floor[h.floor]||0.7):0)+0.33*h.air_changes*h.floor_area*2.4;
 const kwh=hl*(DD[h.region]||2400)*24/1000;const e=document.getElementById('est');
 const bad=!(h.floor_area>=15&&h.floor_area<=1000);e.className='card wide'+(bad?' warn':'');
 e.textContent=bad?'Check the floor area.':`Rough heat loss ${{hl.toFixed(0)}} W/K, about `
 +`${{(kwh/1000).toFixed(1)}} MWh of heat a year. tamir plan gives the full plan.`;}}
document.getElementById('f').addEventListener('input',estimate);estimate();
document.getElementById('f').addEventListener('submit',ev=>{{ev.preventDefault();
 const h=data();if(!(h.floor_area>=15&&h.floor_area<=1000)){{estimate();return;}}
 const ref=(new FormData(ev.target).get('ref')||'home').replace(/[^\\w-]+/g,'-').slice(0,40)||'home';
 const blob=new Blob([JSON.stringify(h,null,1)],{{type:'application/json'}});
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);
 a.download=ref+'.json';a.click();}});
</script></body></html>"""
