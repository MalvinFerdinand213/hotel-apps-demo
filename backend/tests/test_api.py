import time

from app.adapters import dummy
from app.config import Settings
from app.main import create_app
from starlette.testclient import TestClient

from .conftest import TEXTS, png


def code(r):
    return r.json()["error"]["code"]


def test_health_dan_meta(client):
    assert client.get("/health").json()["status"] == "ok"
    m = client.get("/meta").json()
    assert m["is_dummy"] and m["photos_enabled"] is False and m["min_reviews"] == 1 and len(m["features"]) > 0


def test_profil_dari_banyak_review(client, body):
    r = client.post("/profile", json=body)
    assert r.status_code == 200
    j = r.json()
    assert j["input"]["n_reviews_received"] == 6 and j["input"]["avg_rating"] == 4.0
    assert abs(sum(j["estimate"]["probs"].values()) - 1) < 0.01
    assert r.headers["cache-control"] == "no-store" and r.headers["x-request-id"]


def test_satu_paragraf_cukup_tanpa_batas_minimal(client):
    r = client.post("/profile", json={"text": "Kamar bersih, staf ramah. Sarapan enak tapi lokasi jauh.", "region": "jakarta", "tier": 3})
    assert r.status_code == 200
    j = r.json()
    assert j["input"]["n_reviews_used"] == 1
    assert [w["code"] for w in j["warnings"]] == ["few_texts"]  # hanya peringatan, bukan penolakan


def test_teks_kosong_ditolak(client):
    r = client.post("/profile", json={"reviews": [{"text": "   "}], "region": "bali", "tier": 3})
    assert r.status_code == 422 and code(r) == "empty_text"


def test_payload_tanpa_teks(client):
    assert code(client.post("/profile", json={"region": "bali", "tier": 3})) == "invalid_payload"


def test_wilayah_dan_tier_tidak_valid(client, body):
    assert code(client.post("/profile", json={**body, "region": "mars"})) == "invalid_region"
    assert code(client.post("/profile", json={**body, "tier": 9})) == "invalid_payload"


def test_wilayah_tidak_peka_huruf_besar(client, body):
    assert client.post("/profile", json={**body, "region": "BALI"}).status_code == 200


def test_review_kembar_dihitung(client, body):
    body["reviews"] += [{"text": TEXTS[0].upper()}, {"text": "  " + TEXTS[0]}]
    j = client.post("/profile", json=body).json()
    assert j["input"]["n_duplicates"] == 2 and j["input"]["n_reviews_received"] == 8


def test_teks_panjang_dipotong_bukan_ditolak(make_client):
    c = make_client(max_text_chars=50)
    assert c.post("/profile", json={"text": "kamar bersih " * 100, "region": "bali", "tier": 2}).status_code == 200


def test_terlalu_banyak_review(make_client, body):
    c = make_client(max_reviews=3)
    assert code(c.post("/profile", json=body)) == "too_many_reviews"


def test_json_rusak_dan_tipe_konten(client):
    assert code(client.post("/profile", content=b"{bukan json", headers={"content-type": "application/json"})) == "invalid_payload"
    assert code(client.post("/profile", content=b"x", headers={"content-type": "text/plain"})) == "unsupported_content_type"


def test_foto_ditolak_saat_dimatikan(client, body):
    import json
    r = client.post("/profile", data={"payload": json.dumps(body)}, files=[("photos", ("a.png", png(), "image/png"))])
    assert r.status_code == 422 and code(r) == "photos_disabled"


# ---------------------------------------------------------------- foto aktif
def photo_client(make_client, **kw):
    return make_client(photos_enabled=True, **kw)


def post_photos(c, body, files, **params):
    import json
    return c.post("/profile", params=params, data={"payload": json.dumps(body)}, files=[("photos", f) for f in files])


def test_foto_diterima(make_client, body):
    body["reviews"][0]["photos"] = ["a.png"]
    r = post_photos(photo_client(make_client), body, [("a.png", png(), "image/png"), ("b.jpg", png(fmt="JPEG"), "image/jpeg")])
    assert r.status_code == 200
    j = r.json()
    assert j["input"]["n_photos_received"] == 2 and j["photo_only"] is not None


def test_bukan_gambar(make_client, body):
    r = post_photos(photo_client(make_client), body, [("x.png", b"bukan gambar", "image/png")])
    assert r.status_code == 415 and code(r) == "unsupported_image"


def test_format_gambar_tidak_didukung(make_client, body):
    r = post_photos(photo_client(make_client), body, [("x.gif", png(fmt="GIF"), "image/gif")])
    assert r.status_code == 415


def test_foto_terlalu_besar(make_client, body):
    r = post_photos(photo_client(make_client, max_photo_bytes=100), body, [("a.png", png(size=(400, 400)), "image/png")])
    assert r.status_code == 413 and code(r) == "photo_too_large"


def test_terlalu_banyak_foto(make_client, body):
    r = post_photos(photo_client(make_client, max_photos=2), body, [(f"{i}.png", png(), "image/png") for i in range(3)])
    assert r.status_code == 413


def test_foto_tak_dikenal_direferensikan(make_client, body):
    body["reviews"][0]["photos"] = ["hilang.png"]
    r = post_photos(photo_client(make_client), body, [("a.png", png(), "image/png")])
    assert code(r) == "unknown_photo"


def test_nama_foto_kembar(make_client, body):
    r = post_photos(photo_client(make_client), body, [("a.png", png(), "image/png"), ("a.png", png(), "image/png")])
    assert code(r) == "duplicate_photo_name"


def test_file_sementara_dihapus(make_client, body, tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    assert post_photos(photo_client(make_client), body, [("a.png", png(), "image/png")]).status_code == 200
    bad = post_photos(photo_client(make_client), body, [("x.png", b"rusak", "image/png")])
    assert bad.status_code == 415
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- operasional
def test_rate_limit(make_client, body):
    c = make_client(rate_limit_per_min=2)
    assert [c.post("/profile", json=body).status_code for _ in range(3)] == [200, 200, 429]
    assert c.post("/profile", json=body).headers["retry-after"]


def test_body_terlalu_besar(make_client, body):
    c = make_client(max_body_bytes=100)
    assert c.post("/profile", json=body).status_code == 413


def test_cors(make_client):
    c = make_client(allowed_origins=("https://situs.vercel.app",))
    ok = c.options("/profile", headers={"origin": "https://situs.vercel.app", "access-control-request-method": "POST"})
    assert ok.headers["access-control-allow-origin"] == "https://situs.vercel.app"
    no = c.options("/profile", headers={"origin": "https://jahat.com", "access-control-request-method": "POST"})
    assert "access-control-allow-origin" not in no.headers


def test_job_latar_belakang(client, body):
    r = client.post("/profile", params={"wait": "false"}, json=body)
    assert r.status_code == 202
    for _ in range(50):
        j = client.get(r.json()["poll_url"]).json()
        if j["status"] in ("done", "error"):
            break
        time.sleep(0.05)
    assert j["status"] == "done" and "estimate" in j["result"]
    assert client.get("/jobs/tidakada").status_code == 404


def test_server_sibuk(make_client, body):
    import threading
    gate, started = threading.Event(), threading.Event()

    class Slow:
        get_meta = staticmethod(dummy.get_meta)

        @staticmethod
        def profile_hotel(*a):
            started.set()
            gate.wait(5)
            return dummy.profile_hotel(*a)

    c = TestClient(create_app(Settings(max_concurrent=1, rate_limit_per_min=0), adapter=Slow), raise_server_exceptions=False)
    t = threading.Thread(target=lambda: c.post("/profile", json=body))
    t.start()
    assert started.wait(5)
    r = c.post("/profile", json=body)
    gate.set()
    t.join()
    assert r.status_code == 503 and code(r) == "busy" and r.headers["retry-after"]


# ---------------------------------------------------------------- adapter bermasalah
def custom(fn):
    class A:
        get_meta = staticmethod(dummy.get_meta)
        profile_hotel = staticmethod(fn)
    return TestClient(create_app(Settings(), adapter=A), raise_server_exceptions=False)


def test_adapter_melanggar_kontrak(body):
    def fn(*a):
        r = dummy.profile_hotel(*a)
        r["estimate"]["probs"]["1"] = 5
        return r
    r = custom(fn).post("/profile", json=body)
    assert r.status_code == 500 and code(r) == "adapter_contract_error" and r.json()["error"]["detail"]


def test_adapter_meledak_tidak_membocorkan_teks(body):
    def fn(*a):
        raise RuntimeError("rahasia: " + a[0][0].text)
    r = custom(fn).post("/profile", json=body)
    assert r.status_code == 500 and code(r) == "adapter_error" and "rahasia" not in r.text


def test_adapter_belum_diisi(body):
    def fn(*a):
        raise NotImplementedError
    assert custom(fn).post("/profile", json=body).status_code == 501


def test_adapter_tanpa_fungsi_wajib():
    import pytest
    from app.adapters import load_adapter
    with pytest.raises(RuntimeError):
        load_adapter("json")
