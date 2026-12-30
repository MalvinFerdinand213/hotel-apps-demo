"""Salin halaman web (folder public/ dari repo situs) ke backend/static/ supaya backend menyajikan SEMUANYA di satu alamat.

Pakai:  python scripts/sync_frontend.py /jalan/ke/hotel-demo-apps-type-2/public
Yang dibuang: model/ dan vendor/ (±180 MB model foto di browser) dan photo.js, karena di versi satu-alamat foto
selalu dikenali oleh backend. Yang diubah di index.html: alamat API jadi "same" (alamat halaman itu sendiri), tag script
model browser dicopot, dan teks yang menyebut cadangan di browser diperbaiki.
"""
import re
import shutil
import sys
from pathlib import Path

src = Path(sys.argv[1]).resolve()
dst = Path(__file__).resolve().parents[1] / "static"
if not (src / "index.html").is_file():
    sys.exit(f"index.html tidak ada di {src}")
if dst.exists():
    shutil.rmtree(dst)
shutil.copytree(src, dst, ignore=shutil.ignore_patterns("model", "vendor", "photo.js", ".DS_Store"))

p = dst / "index.html"
h = p.read_text(encoding="utf-8")
n0 = len(h)
h = re.sub(r'\s*<script src="vendor/ort\.wasm\.min\.js"></script>', "", h)
h = re.sub(r'\s*<script src="photo\.js"></script>', "", h)
h, k = re.subn(r'window\.HOTEL_API_URL = "[^"]*";', 'window.HOTEL_API_URL = "same";', h)
assert k == 1, "baris HOTEL_API_URL tidak ditemukan"
h = h.replace("di server atau, kalau server tidak menjawab, di browser (unduhan model ±180 MB sekali saja)", "di server")
h = h.replace(" Kalau server tidak menjawab, teks dan foto diproses di browser dan tidak dikirim.", "")
assert "photo.js" not in h and "ort.wasm" not in h
p.write_text(h, encoding="utf-8")
print(f"static/ siap: {sum(f.stat().st_size for f in dst.rglob('*') if f.is_file())/1024:.0f} KB; index.html {n0} -> {len(h)} byte")
