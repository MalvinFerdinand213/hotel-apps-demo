"""Uji lapisan foto dengan centroid ASLI dan encoder palsu. Yang diuji: penugasan cluster->tema, ringkasan, flag ragu, endpoint.
Encoder OpenCLIP sungguhan TIDAK diuji di sini (butuh torch + bobot model); lihat scripts/verify_photo_encoder.py."""
import numpy as np
import pytest
from starlette.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.photo_themes import LazyPhotoThemes, PhotoThemes
from .conftest import FakeEncoder, png

D = "data/photo_themes"


class P:
    def __init__(self, path, name): self.path, self.original_name = path, name


def test_assign_roundtrip_all_20_clusters():
    pt = PhotoThemes(D, FakeEncoder(list(range(20))))
    cl, d, d2 = pt.assign(pt.encoder.embed(["x"] * 20))
    assert list(cl) == list(range(20))  # tiap centroid (dinormalkan) jatuh ke clusternya sendiri
    assert (d2 > d).all()


def test_cluster_to_theme_merges_pairs():
    pt = PhotoThemes(D, FakeEncoder([0, 9, 5, 11, 3, 14, 4, 7, 19]))
    r = pt.analyse([P(f"/tmp/{i}.jpg", f"f{i}") for i in range(9)])
    names = {x["cluster_id"]: x["theme"] for x in r["photos"]}
    assert names[0] == names[9] == "Pools" and names[5] == names[11] == "Bedroom" and names[3] == names[14] == "Selfie"
    assert names[4] == "Garden / Villa Grounds"
    assert names[7] == names[19] == "Food and Beverages"  # cluster 19 (minuman) digabung ke makanan
    assert abs(sum(t["share"] for t in r["themes"]) - 1) < 1e-3 and r["n_photos"] == 9


def test_theme_name_override():
    pt = PhotoThemes(D, FakeEncoder([4]), {4: "Garden & Villa Grounds"})
    assert pt.analyse([P("x", "a")])["photos"][0]["theme"] == "Garden & Villa Grounds"


def test_uncertain_flag_for_far_photo():
    pt = PhotoThemes(D, FakeEncoder([2], noise=0.2))  # noise besar: jauh dari centroid
    r = pt.analyse([P("x", "a")])
    assert r["photos"][0]["distance"] > 0.5 and "uncertain" in r["photos"][0]


@pytest.fixture
def photo_client():
    an = LazyPhotoThemes(D, lambda: FakeEncoder([1, 7, 7]))
    return TestClient(create_app(Settings(photos_enabled=True), photo_analyzer=an), raise_server_exceptions=False)


def test_endpoint_analyses_uploaded_photos(photo_client):
    files = [("photos", (f"{i}.png", png((i * 40, 50, 90)), "image/png")) for i in range(3)]
    r = photo_client.post("/photos", files=files, data={"payload": "{}"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["n_photos"] == 3
    assert {t["theme"] for t in j["themes"]} == {"Bathroom", "Food and Beverages"}
    assert j["themes"][0]["theme"] == "Food and Beverages" and j["themes"][0]["n_photos"] == 2


def test_endpoint_disabled_by_default(make_client):
    r = make_client().post("/photos", files=[("photos", ("a.png", png(), "image/png"))], data={"payload": "{}"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "photos_disabled"


def test_endpoint_rejects_non_image_and_empty(photo_client):
    r = photo_client.post("/photos", files=[("photos", ("a.png", b"bukan gambar", "image/png"))], data={"payload": "{}"})
    assert r.status_code == 415
    r = photo_client.post("/photos", data={"payload": "{}"}, files={"x": ("x.txt", b"1", "text/plain")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_photos"


def test_verify_script_logic_with_fake_encoder(tmp_path):
    """Logika skrip verifikasi (bukan model): foto sintetis, encoder palsu yang selalu menjawab cluster tersimpan."""
    import sys
    sys.path.insert(0, "scripts")
    import pandas as pd
    from PIL import Image
    import verify_photo_encoder as v

    ids = [f"h_{i:03d}" for i in range(10)]
    for pid in ids:
        Image.new("RGB", (64, 48), (9, 9, 9)).save(tmp_path / f"{pid}.jpg")
    stored = [i % 20 for i in range(10)]
    pd.DataFrame({"photo_id": ids, "cluster_id": stored}).to_csv(tmp_path / "a.csv", index=False)
    a = v.run(str(tmp_path), str(tmp_path / "a.csv"), 10, 0, encoder=FakeEncoder([0]), data_dir=D)
    assert len(a) == 10 and a.same.sum() == (a.cluster_id == 0).sum()  # encoder palsu selalu cluster 0


def _profile_with_photos(client, themes=None, n=3):
    import json
    payload = {"text": "Kamarnya bersih dan luas, stafnya ramah sekali. Sarapan enak, lokasi strategis.", "region": "all", "tier": 3}
    if themes:
        payload["photo_themes"] = themes
    files = [("photos", (f"{i}.png", png((i * 40, 50, 90)), "image/png")) for i in range(n)]
    return client.post("/profile", files=files, data={"payload": json.dumps(payload)})


@pytest.fixture
def mal_client():
    an = LazyPhotoThemes(D, lambda: FakeEncoder([5, 1, 1]))  # Bedroom, Bathroom, Bathroom
    return TestClient(create_app(Settings(photos_enabled=True), adapter=__import__("app.adapters.mal_text_model", fromlist=["x"]), photo_analyzer=an),
                      raise_server_exceptions=False)


def test_profile_runs_model_in_backend_and_analyses_photos(mal_client):
    r = _profile_with_photos(mal_client)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["model"]["is_dummy"] is False and j["input"]["n_photos_used"] == 3
    pa = j["photo_analysis"]
    assert {t["theme"]: t["n_photos"] for t in pa["themes"]} == {"Bedroom": 1, "Bathroom": 2}
    assert any(f["kind"] == "photo_theme" and f["share"] > 0.6 for f in j["features"])
    # satu paragraf: tema foto ikut menghitung bintang (seperti profile.js ver-2)
    assert not any(w["code"] == "photos_not_in_estimate" for w in j["warnings"])
    assert {d["feature_id"] for d in j["drivers"]} >= {"photo_theme_5", "photo_theme_1"}
    txt = "Kamarnya bersih dan luas, stafnya ramah sekali. Sarapan enak, lokasi strategis."
    r0 = mal_client.post("/profile", json={"text": txt, "region": "all", "tier": 3})
    assert r0.status_code == 200 and r0.json()["estimate"]["probs"] != j["estimate"]["probs"]
    assert r0.status_code == 200 and r0.json()["estimate"]["probs"] != j["estimate"]["probs"]


def test_user_can_correct_theme_after_prediction(mal_client):
    r = _profile_with_photos(mal_client, themes={"0.png": 0})  # foto pertama dikoreksi: Bedroom -> Pools
    j = r.json()
    first = next(p for p in j["photo_analysis"]["photos"] if p["name"] == "0.png")
    assert first["predicted_theme_id"] == 5 and first["theme_id"] == 0 and first["theme"] == "Pools" and first["user_corrected"] is True
    assert j["photo_analysis"]["n_corrected"] == 1
    assert {t["theme"] for t in j["photo_analysis"]["themes"]} == {"Pools", "Bathroom"}


def test_correction_validation(mal_client):
    assert _profile_with_photos(mal_client, themes={"0.png": 999}).json()["error"]["code"] == "invalid_photo_theme"
    assert _profile_with_photos(mal_client, themes={"zzz.png": 1}).json()["error"]["code"] == "unknown_photo"


def test_meta_lists_theme_choices(mal_client):
    ch = mal_client.get("/meta").json()["photo_themes"]
    assert len(ch) == 16 and {"id": 5, "name": "Bedroom", "is_misc": False} in ch


def test_text_only_single_paragraph_via_api(mal_client):
    r = mal_client.post("/profile", json={"text": "Indah banget mau banget ah tinggal disini", "region": "all", "tier": 3})
    assert r.status_code == 200, r.text
    p = r.json()["estimate"]["probs"]
    assert round(p["1"], 2) == 0.26 and round(p["2"], 2) == 0.25  # sama dengan screenshot website
