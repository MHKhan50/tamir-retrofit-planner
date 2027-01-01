"""Reading a home from photos with a local vision model (Ollama, e.g. qwen2.5vl:7b or llava): windows, the boiler
and loft insulation. Each answer is a suggestion with the model's own confidence and what it saw; a field is
changed only when the answer is one of the allowed values and the confidence is at least "medium". Nothing leaves
the computer.

    tamir photos home.json window.jpg boiler.jpg loft.jpg --out home_from_photos.json
"""

from __future__ import annotations

import base64
import json
import urllib.request
from pathlib import Path

ASK = {
    "window": ("glazing", ["single", "double_old", "double_new", "triple"],
               "Look at the window. How many panes of glass (count the reflections and the spacer bars between "
               "panes)? Old double glazing has thin aluminium spacers and misting; new has warm-edge spacers and a "
               "low-E tint. Answer glazing as one of: single, double_old, double_new, triple."),
    "boiler": ("heating", ["gas_boiler_old", "gas_boiler_condensing", "electric_storage", "heat_pump"],
               "Look at the heating appliance. A condensing boiler has a plastic flue and a white plastic condensate "
               "pipe; an old boiler has a metal flue, a pilot light window or a back boiler; storage heaters are "
               "large metal boxes with dials; a heat pump is an outdoor fan unit. Answer heating as one of: "
               "gas_boiler_old, gas_boiler_condensing, electric_storage, heat_pump."),
    "loft": ("loft_mm", ["0", "50", "100", "150", "200", "270", "300"],
             "Look at the loft insulation between and over the joists. Estimate its depth in millimetres from the "
             "joists (usually about 100 mm deep). Answer loft_mm as one of: 0, 50, 100, 150, 200, 270, 300."),
}
PROMPT = ("{q} Answer only JSON: {{\"value\": \"...\", \"confidence\": \"low|medium|high\", "
          "\"seen\": \"one short sentence of what in the photo shows this\"}}")


def kind_of(path: Path) -> str:
    name = path.stem.lower()
    for k in ASK:
        if k in name or (k == "window" and "glaz" in name) or (k == "boiler" and "heat" in name):
            return k
    raise ValueError(f"name the photo after what it shows (window, boiler or loft): {path.name}")


def ask(path: Path, kind: str, model: str = "qwen2.5vl:7b", url: str = "http://127.0.0.1:11434", opener=None) -> dict:
    field, allowed, q = ASK[kind]
    img = base64.b64encode(path.read_bytes()).decode()
    body = json.dumps({"model": model, "prompt": PROMPT.format(q=q), "images": [img], "stream": False,
                       "format": "json", "options": {"temperature": 0}}).encode()
    req = urllib.request.Request(f"{url}/api/generate", data=body, headers={"Content-Type": "application/json"})
    try:
        with (opener or urllib.request.urlopen)(req, timeout=300) as r:
            ans = json.loads(json.loads(r.read().decode())["response"])
    except OSError as e:
        raise RuntimeError(f"the vision model is not running (start Ollama and run: ollama pull {model})") from e
    except (ValueError, KeyError):
        ans = {}
    value = str(ans.get("value", "")).strip().lower()
    conf = str(ans.get("confidence", "low")).strip().lower()
    ok = value in allowed and conf in ("medium", "high")
    return {"photo": path.name, "field": field, "value": value, "confidence": conf, "seen": ans.get("seen", ""),
            "used": ok, "why_not": "" if ok else ("not an allowed value" if value not in allowed else "low confidence")}


def apply(home: dict, findings: list[dict]) -> dict:
    out = dict(home)
    for f in findings:
        if f["used"]:
            out[f["field"]] = int(f["value"]) if f["field"] == "loft_mm" else f["value"]
    out.setdefault("_notes", [])
    out["_notes"] = list(out["_notes"]) + [
        f"{f['field']} from photo {f['photo']}: {f['value'] or '?'} ({f['confidence']}) "
        + ("used" if f["used"] else f"not used: {f['why_not']}") for f in findings]
    return out
