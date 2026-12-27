"""Buat schema/profile_result.schema.json dan contoh hasil (jalankan dari folder backend/): python scripts/export_schema.py"""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PIL import Image  # noqa: E402

from app.adapters import dummy  # noqa: E402
from app.adapters.base import Photo, Review  # noqa: E402
from app.schemas import ProfileResult  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "schema")
TEXTS = ["Kamar bersih dan luas, staf ramah sekali.", "Sarapan enak, lokasi strategis dekat stasiun.",
         "Kolam renang bagus, harga murah untuk kualitas ini.", "Kamar agak berisik tapi stafnya friendly.",
         "Good breakfast and clean room, very nice staff.", "Kasur nyaman, pelayanan cepat.",
         "Harga mahal untuk kamar sekecil ini.", "Lokasi dekat mall, parkir luas."]


def main():
    os.makedirs(OUT, exist_ok=True)
    json.dump(ProfileResult.model_json_schema(), open(os.path.join(OUT, "profile_result.schema.json"), "w"), indent=2, ensure_ascii=False)
    reviews = [Review(i, t, rating=4.0) for i, t in enumerate(TEXTS)]  # contoh: 8 review
    with tempfile.TemporaryDirectory() as tmp:
        photos = []
        for i in range(6):
            path = f"{tmp}/p{i + 1}.jpg"
            Image.new("RGB", (64, 64), (i * 40, 90, 200 - i * 20)).save(path)
            photos.append(Photo(f"p{i + 1}", path, f"foto{i + 1}.jpg"))
        for name, ph in (("example_result.json", []), ("example_result_with_photos.json", photos)):
            res = dummy.profile_hotel(reviews, ph, "bali", 4)
            res["input"].update(n_duplicates=0, avg_rating=4.0)
            res["model"]["generated_at"] = "2026-01-01T00:00:00+00:00"
            ProfileResult.model_validate(res)
            json.dump(res, open(os.path.join(OUT, name), "w"), indent=2, ensure_ascii=False)
    print("OK ->", OUT)


if __name__ == "__main__":
    main()
