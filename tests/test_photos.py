import io
import json

import pytest

from tamir import photos


def opener_for(answer):
    def fake(req, timeout=0):
        body = json.loads(req.data)
        assert body["images"] and "glazing" in body["prompt"] or "heating" in body["prompt"] or "loft" in body["prompt"]
        return io.BytesIO(json.dumps({"response": json.dumps(answer)}).encode())
    return fake


def test_kind_from_name(tmp_path):
    assert photos.kind_of(tmp_path / "front_window.jpg") == "window"
    assert photos.kind_of(tmp_path / "boiler-kitchen.png") == "boiler"
    with pytest.raises(ValueError):
        photos.kind_of(tmp_path / "IMG_0001.jpg")


def test_confident_allowed_answer_is_used(tmp_path):
    f = tmp_path / "boiler.jpg"
    f.write_bytes(b"jpg")
    r = photos.ask(f, "boiler", opener=opener_for({"value": "gas_boiler_condensing", "confidence": "high",
                                                  "seen": "plastic flue and condensate pipe"}))
    assert r["used"] and r["field"] == "heating"
    home = photos.apply({"floor_area": 90, "heating": "gas_boiler_old"}, [r])
    assert home["heating"] == "gas_boiler_condensing" and "used" in home["_notes"][0]


@pytest.mark.parametrize("answer,why", [({"value": "double", "confidence": "high"}, "allowed"),
                                        ({"value": "single", "confidence": "low"}, "confidence")])
def test_unsure_or_invalid_answer_is_not_used(tmp_path, answer, why):
    f = tmp_path / "window.jpg"
    f.write_bytes(b"jpg")
    r = photos.ask(f, "window", opener=opener_for(answer))
    assert not r["used"] and why in r["why_not"]
    assert photos.apply({"glazing": "double_old"}, [r])["glazing"] == "double_old"


def test_loft_depth_is_a_number(tmp_path):
    f = tmp_path / "loft.jpg"
    f.write_bytes(b"jpg")
    r = photos.ask(f, "loft", opener=opener_for({"value": "270", "confidence": "medium"}))
    assert photos.apply({"loft_mm": 100}, [r])["loft_mm"] == 270


def test_model_down(tmp_path):
    f = tmp_path / "loft.jpg"
    f.write_bytes(b"jpg")

    def down(req, timeout=0):
        raise OSError("refused")
    with pytest.raises(RuntimeError):
        photos.ask(f, "loft", opener=down)
