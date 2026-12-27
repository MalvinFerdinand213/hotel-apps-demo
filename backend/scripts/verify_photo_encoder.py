"""Uji nyata encoder foto: apakah OpenCLIP di backend memberi cluster yang SAMA dengan hasil pipeline temanmu?

Jalankan di Colab/laptop yang punya torch + open_clip_torch + bobot model (di sandbox pengembangan ini tidak tersedia):

  pip install open_clip_torch torch pillow numpy pandas
  python scripts/verify_photo_encoder.py --photos-dir /path/ke/foto_asli --assignments theme_outputs/photo_cluster_assignments.csv --n 300

--photos-dir : folder (boleh bersarang) berisi file foto bernama <photo_id>.jpg/.png/.webp (nama persis kolom photo_id)
--assignments: photo_cluster_assignments.csv dari 05_Photo_Themes_Clustering (kolom photo_id, cluster_id)
Foto diperkecil ke sisi 1024 dan disimpan ulang JPEG q85 dulu, seperti yang dilakukan backend, supaya yang diuji adalah jalur aplikasi yang sebenarnya.

Keluaran: persentase foto yang cluster-nya sama dengan yang tersimpan, per cluster, dan daftar foto yang beda.
Usulan ambang lulus: >= 0.90 (usulan, belum ditetapkan di dokumen). Di bawah itu, pre-processing tidak sama dengan pipeline 03_ dan harus dicek.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.photo_themes import OpenCLIPEncoder, PhotoThemes  # noqa: E402


def index_photos(root):
    exts = {".jpg", ".jpeg", ".png", ".webp"}
    return {p.stem: p for p in Path(root).rglob("*") if p.suffix.lower() in exts}


def run(photos_dir, assignments, n, seed, encoder=None, data_dir="data/photo_themes", side=1024):
    idx = index_photos(photos_dir)
    a = pd.read_csv(assignments, usecols=["photo_id", "cluster_id"])
    a = a[a.photo_id.isin(idx)]
    if a.empty:
        raise SystemExit("Tidak ada file foto yang namanya cocok dengan kolom photo_id. Cek --photos-dir.")
    a = a.sample(min(n, len(a)), random_state=seed).reset_index(drop=True)
    pt = PhotoThemes(data_dir, encoder or OpenCLIPEncoder())
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for i, pid in enumerate(a.photo_id):
            im = Image.open(idx[pid]).convert("RGB")
            im.thumbnail((side, side))
            pth = os.path.join(tmp, f"{i}.jpg")
            im.save(pth, "JPEG", quality=85)
            paths.append(pth)
        cl, dist, _ = pt.assign(pt.encoder.embed(paths))
    a["pred"], a["dist"] = cl, dist
    a["same"] = a.pred == a.cluster_id
    return a


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--photos-dir", required=True)
    ap.add_argument("--assignments", required=True)
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--data-dir", default="data/photo_themes")
    r = ap.parse_args()
    a = run(r.photos_dir, r.assignments, r.n, r.seed, data_dir=r.data_dir)
    print(f"foto diuji: {len(a)}   cluster sama: {a.same.mean():.3f}")
    print(a.groupby("cluster_id").same.agg(["mean", "count"]).round(3).to_string())
    print("\nbeda (contoh 15):")
    print(a[~a.same].head(15).to_string())
    print("\nLULUS (>= 0.90, usulan)" if a.same.mean() >= 0.90 else "\nTIDAK LULUS: periksa pre-processing / versi encoder")
