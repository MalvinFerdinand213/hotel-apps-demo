from dataclasses import replace

from starlette.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _app(tmp_path, with_index=True):
    if with_index:
        (tmp_path / "index.html").write_text("<!doctype html><title>web</title>", encoding="utf-8")
        (tmp_path / "x.js").write_text("1", encoding="utf-8")
    s = replace(Settings(), static_dir=str(tmp_path))
    return TestClient(create_app(s))


def test_web_served_next_to_api(tmp_path):
    c = _app(tmp_path)
    r = c.get("/")
    assert r.status_code == 200 and "<title>web</title>" in r.text
    assert c.get("/x.js").status_code == 200
    assert c.get("/health").json()["status"] == "ok"      # API tidak tertutup halaman
    assert c.get("/meta").status_code == 200
    assert c.get("/tidak-ada").status_code == 404


def test_no_static_dir_means_api_only(tmp_path):
    c = _app(tmp_path / "kosong", with_index=False)
    assert c.get("/").status_code in (404, 405)
    assert c.get("/health").status_code == 200
