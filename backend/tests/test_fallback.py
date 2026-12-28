"""Cadangan bila model gagal: model teks cadangan, model foto mati, timeout. Galat input pengguna TIDAK memicu cadangan."""
import json
import time
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from app.adapters import dummy, mal_text_model
from app.config import Settings
from app.errors import ApiError
from app.main import create_app
from app.photo_themes import LazyPhotoThemes
from .conftest import D, FakeEncoder, png

BODY = {"text": "Kamarnya bersih dan luas, stafnya ramah sekali. Sarapan enak, lokasi strategis.", "region": "all", "tier": 3}


def broken(exc=RuntimeError("meledak: rahasia-internal")):
    def f(*a, **k):
        raise exc
    return SimpleNamespace(get_meta=lambda: {"version": "x", "is_dummy": False, "features": []}, profile_hotel=f)


def client(primary, fallback=mal_text_model, **kw):
    return TestClient(create_app(Settings(**kw), adapter=primary, fallback=fallback), raise_server_exceptions=False)


def test_primary_crash_uses_fallback():
    r = client(broken()).post("/profile", json=BODY)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["model"]["fallback"] is True and j["model"]["primary_error"] == "adapter_error" and j["model"]["is_dummy"] is False
    assert any(w["code"] == "fallback_model" for w in j["warnings"]) and "rahasia-internal" not in r.text


def test_not_implemented_and_contract_violation_use_fallback():
    r = client(broken(NotImplementedError())).post("/profile", json=BODY)
    assert r.json()["model"]["primary_error"] == "adapter_not_implemented"
    bad = SimpleNamespace(get_meta=lambda: {"version": "x"}, profile_hotel=lambda *a: {"oops": 1})
    r = client(bad).post("/profile", json=BODY)
    assert r.status_code == 200 and r.json()["model"]["primary_error"] == "adapter_contract_error"


def test_timeout_uses_fallback():
    slow = SimpleNamespace(get_meta=lambda: {"version": "x"}, profile_hotel=lambda *a: time.sleep(1.5))
    t0 = time.time()
    r = client(slow, adapter_timeout_s=0.2).post("/profile", json=BODY)
    assert r.status_code == 200 and r.json()["model"]["primary_error"] == "adapter_timeout" and time.time() - t0 < 1.2


def test_both_fail_gives_503_without_fake_numbers():
    r = client(broken(), fallback=broken()).post("/profile", json=BODY)
    assert r.status_code == 503 and r.json()["error"]["code"] == "model_unavailable" and "estimate" not in r.text
    assert r.headers["retry-after"] == "30"


def test_no_fallback_configured_keeps_original_error():
    r = client(broken(), fallback=None).post("/profile", json=BODY)
    assert r.status_code == 500 and r.json()["error"]["code"] == "adapter_error"


def test_user_errors_do_not_trigger_fallback():
    r = client(broken(ApiError(422, "text_unreadable", "x"))).post("/profile", json=BODY)
    assert r.status_code == 422 and r.json()["error"]["code"] == "text_unreadable"


class DeadEncoder:
    def __init__(self):
        raise RuntimeError("CUDA out of memory")


def photo_client():
    an = LazyPhotoThemes(D, DeadEncoder)
    return TestClient(create_app(Settings(photos_enabled=True), adapter=mal_text_model, photo_analyzer=an), raise_server_exceptions=False)


def post(c, themes=None, n=2):
    payload = dict(BODY, **({"photo_themes": themes} if themes else {}))
    files = [("photos", (f"{i}.png", png((i * 40, 50, 90)), "image/png")) for i in range(n)]
    return c.post("/profile", files=files, data={"payload": json.dumps(payload)})


def test_photo_model_down_text_still_works():
    r = post(photo_client())
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["photo_analysis"] is None and j["input"]["n_photos_used"] == 0
    assert any(w["code"] == "photo_model_unavailable" for w in j["warnings"]) and "estimate" in j


def test_photo_model_down_manual_choices_are_used():
    j = post(photo_client(), themes={"0.png": 5, "1.png": 5}).json()
    pa = j["photo_analysis"]
    assert pa["n_photos"] == 2 and pa["themes"][0]["theme"] == "Bedroom" and pa["photos"][0]["predicted_theme_id"] is None
    assert any(w["code"] == "photo_model_unavailable" for w in j["warnings"])


def test_photos_endpoint_503_includes_choices_for_manual_pick():
    c = photo_client()
    r = c.post("/photos", files=[("photos", ("a.png", png(), "image/png"))])
    e = r.json()["error"]
    assert r.status_code == 503 and e["code"] == "photo_model_unavailable" and len(e["detail"]["choices"]) == 16 and e["detail"]["manual"] is True
    assert "CUDA" not in r.text
