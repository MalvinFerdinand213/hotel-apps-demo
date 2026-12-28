"""Port Python (adapter mal_text_model) harus sama dengan profile.js asli. Dilewati bila node tidak ada."""
import json
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, ".")
from app.adapters import mal_text_model as mm  # noqa: E402

SINGLE = [
    ("Indah banget mau banget ah tinggal disini", 3, "all"),
    ("Kamarnya bersih dan luas, stafnya ramah sekali. Sarapan enak, lokasi strategis dekat pantai. Tapi kolamnya kecil dan agak berisik.", 4, "bali"),
    ("Kamar kotor, bau apek, stafnya jutek. Harga mahal untuk kamar sekecil ini. Air panas tidak berfungsi, kecewa banget.", 2, "jakarta"),
    ("Great pool, friendly staff and delicious breakfast. The room was clean and the view was amazing. Definitely coming back.", 5, "bali"),
    ("Hotelnya biasa saja, tidak bersih tapi tidak kotor juga. Lumayan untuk harga segitu, sarapan standar.", 3, "jakarta"),
    ("zzz qqq", 3, "all"),
    ("Kamarnya bersih dan luas, stafnya ramah sekali. Sarapan enak.", 3, "bali", [0, 0, 5, 9, 1]),
    ("Kamar kotor, bau apek, stafnya jutek. Harga mahal.", 2, "jakarta", [8, 8, 15, 4]),
    ("zzz qqq", 3, "all", [0, 1, 2]),
    ("zzz qqq", 3, "all", [7]),
    ("Hotelnya biasa saja.", 4, "all", [3, 3, 3, 3, 3, 3]),
    ("Murah. Dekat stasiun. Parkir luas. Kamar mandi bersih, shower air hangat. TV tidak ada netflix.", 1, "all"),
]
MULTI = [
    ([s[0] for s in SINGLE[:5]] + ["Kolam renang bagus, anak-anak senang.", "Suasana tenang dan pemandangan sawah indah."], 4, "bali"),
    (["Kamar bersih nyaman. Staf ramah membantu.", "Sarapan enak banyak pilihan. Lokasi strategis.", "Kamar mandi kotor, bau. Tidak recommended.",
      "Harga murah, kamar luas dan bersih.", "Berisik sekali di malam hari. Suara kendaraan terus.", "Kolam renang kecil tapi bersih. Air hangat.",
      "Pelayanan lambat, resepsionis cuek. Check in lama.", "Great location near the station. Clean room and good breakfast."], 2, "jakarta"),
    (["Kamar bersih nyaman. Staf ramah membantu.", "Sarapan enak banyak pilihan. Lokasi strategis.", "Kamar mandi kotor, bau. Tidak recommended.",
      "Harga murah, kamar luas dan bersih.", "Berisik sekali di malam hari. Suara kendaraan terus."], 3, "all"),
]


@pytest.fixture(scope="module")
def js(tmp_path_factory):
    if not shutil.which("node"):
        pytest.skip("node tidak tersedia")
    f = tmp_path_factory.mktemp("c") / "cases.json"
    f.write_text(json.dumps({"single": SINGLE, "multi": MULTI}))
    out = subprocess.run(["node", "tests/fixtures/run_js.js", str(f)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def close(a, b):
    assert len(a) == len(b) and all(abs(x - y) < 1e-9 for x, y in zip(a, b))


def test_single_paragraph_matches_js(js):
    m = mm._model()
    pm = mm._photo_model()
    for (t, tier, region, *ph), j in zip(SINGLE, js["single"]):
        r = mm.profile_text(t, tier, m, ph[0] if ph else (), pm)
        assert r["status"] == j["status"], t
        if j["probs"] is None:
            assert "probs" not in r
            continue
        close(r["probs"], j["probs"]); close(r["drivers"], j["drivers"])
        assert r["tier_hat"] == j["tierHat"] and r["confidence"] == j["confidence"]
        assert r["flags"] == j["flags"]


def test_multi_review_matches_js(js):
    m = mm._model()
    for (ts, tier, region), j in zip(MULTI, js["multi"]):
        r = mm.profile_reviews(ts, region, tier, m)
        assert r["nq"] == j["nq"]
        close(r["shares"], j["shares"])
        if j["probs"] is None:
            assert "probs" not in r
            continue
        close(r["probs"], j["probs"]); close(r["drivers"], j["drivers"])
        assert r["tier_hat"] == j["tierHat"] and r["confidence"] == j["confidence"]
