"""Analisis foto sungguhan: foto -> vektor OpenCLIP -> centroid K-means terdekat -> tema.

Memakai artefak asli dari pipeline temanmu (data/photo_themes/):
  cluster_centroids_k20.npy   20 centroid, K-means pada vektor 512-d yang sudah L2-normal
  cluster_to_theme.csv        20 cluster -> 17 tema gabungan (cluster_to_theme_mapping.csv)
  photo_themes_meta.json      encoder, aturan penugasan, jarak p95 per cluster (untuk menandai foto yang 'ragu')

Aturan penugasan sama dengan saat K-means dipasang: centroid terdekat (jarak Euclid) pada vektor ternormalisasi.
Encoder dimuat malas (lazy) supaya server tetap bisa start tanpa PyTorch bila foto dimatikan.
"""
import csv
import json
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from .errors import ApiError


class OpenCLIPEncoder:
    """ViT-B-32 / laion2b_s34b_b79k, 512-d, L2-normal. Harus sama dengan encoder saat clustering (theme_config.json)."""

    def __init__(self, model="ViT-B-32", pretrained="laion2b_s34b_b79k", batch=16):
        try:
            import open_clip
            import torch
        except ImportError as e:  # pragma: no cover
            raise ApiError(503, "photo_model_unavailable", "Model foto belum terpasang di server (open_clip_torch/torch).") from e
        self._torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model, _, self.preprocess = open_clip.create_model_and_transforms(model, pretrained=pretrained, device=self.device)
        self.model.eval()
        self.batch = batch
        self.name = f"{model}/{pretrained}"

    def embed(self, paths) -> np.ndarray:
        torch, out = self._torch, []
        with torch.no_grad():
            for i in range(0, len(paths), self.batch):
                x = torch.stack([self.preprocess(Image.open(p).convert("RGB")) for p in paths[i:i + self.batch]]).to(self.device)
                f = self.model.encode_image(x).float()
                f = f / f.norm(dim=-1, keepdim=True)
                out.append(f.cpu().numpy())
        return np.concatenate(out).astype("float32")


class PhotoThemes:
    def __init__(self, data_dir, encoder, name_overrides=None):
        d = Path(data_dir)
        self.centroids = np.load(d / "cluster_centroids_k20.npy").astype("float32")
        self.meta = json.loads((d / "photo_themes_meta.json").read_text())
        self.p95 = {int(k): v for k, v in self.meta["dist_p95"].items()}
        self.themes, self.cluster_theme = {}, {}
        with open(d / "cluster_to_theme.csv", newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                tid = int(r["merged_theme_id"])
                self.cluster_theme[int(r["cluster_id"])] = tid
                self.themes[tid] = {"id": tid, "name": r["merged_theme"].strip(), "is_misc": r["is_misc"] == "True"}
        for tid, nm in (name_overrides or {}).items():  # nama bisa diganti tanpa mengubah kode (mis. setelah validasi tema)
            self.themes[int(tid)]["name"] = nm
        if self.centroids.shape[0] != len(self.cluster_theme):
            raise ValueError("Jumlah centroid tidak sama dengan jumlah cluster di cluster_to_theme.csv")
        self.encoder = encoder

    def assign(self, emb: np.ndarray):
        """emb (N,512) L2-normal -> (cluster, jarak, jarak ke centroid kedua)."""
        d = np.linalg.norm(emb[:, None, :] - self.centroids[None, :, :], axis=2)
        order = np.argsort(d, axis=1)
        idx = np.arange(len(emb))
        return order[:, 0], d[idx, order[:, 0]], d[idx, order[:, 1]]

    def choices(self):
        """Daftar tema yang boleh dipilih pengguna untuk mengoreksi tebakan model."""
        return [self.themes[t] for t in sorted(self.themes)]

    def analyse(self, photos, overrides=None) -> dict:
        """photos: objek dengan .path dan .original_name. overrides: {nama_foto: theme_id} pilihan pengguna setelah tebakan model.
        Mengembalikan hasil per foto dan ringkasan per tema (ringkasan memakai tema akhir, termasuk koreksi)."""
        if not photos:
            raise ApiError(422, "no_photos", "Tidak ada foto untuk dianalisis.")
        overrides = overrides or {}
        for nm, tid in overrides.items():
            if int(tid) not in self.themes:
                raise ApiError(422, "invalid_photo_theme", f"Tema foto tidak dikenal: {tid}", {"photo": nm})
        emb = self.encoder.embed([p.path for p in photos])
        cl, dist, dist2 = self.assign(emb)
        per_photo = []
        for p, c, d1, d2 in zip(photos, cl, dist, dist2):
            c = int(c)
            t = self.themes[self.cluster_theme[c]]
            final = self.themes[int(overrides[p.original_name])] if p.original_name in overrides else t
            per_photo.append({"name": p.original_name, "cluster_id": c, "predicted_theme_id": t["id"], "predicted_theme": t["name"],
                              "theme_id": final["id"], "theme": final["name"], "is_misc": final["is_misc"],
                              "user_corrected": final["id"] != t["id"],
                              "distance": round(float(d1), 4), "margin": round(float(d2 - d1), 4),
                              "uncertain": bool(d1 > self.p95[c])})  # lebih jauh dari 95% foto latih di cluster itu
        n = len(per_photo)
        counts = {}
        for r in per_photo:
            counts[r["theme_id"]] = counts.get(r["theme_id"], 0) + 1
        summary = [{"theme_id": tid, "theme": self.themes[tid]["name"], "is_misc": self.themes[tid]["is_misc"], "n_photos": k, "share": round(k / n, 4)}
                   for tid, k in sorted(counts.items(), key=lambda kv: -kv[1])]
        return {"encoder": self.meta["encoder"]["model"] + "/" + self.meta["encoder"]["pretrained"], "n_photos": n,
                "n_uncertain": sum(r["uncertain"] for r in per_photo), "n_corrected": sum(r["user_corrected"] for r in per_photo),
                "themes": summary, "photos": per_photo, "choices": self.choices()}


def theme_choices(data_dir, name_overrides=None):
    seen = {}
    with open(Path(data_dir) / "cluster_to_theme.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            seen[int(r["merged_theme_id"])] = {"id": int(r["merged_theme_id"]), "name": r["merged_theme"].strip(), "is_misc": r["is_misc"] == "True"}
    for tid, nm in (name_overrides or {}).items():
        seen[int(tid)]["name"] = nm
    return [seen[k] for k in sorted(seen)]


class LazyPhotoThemes:
    """Memuat encoder + centroid pada pemakaian pertama; aman dipakai banyak thread."""

    def __init__(self, data_dir, encoder_factory=OpenCLIPEncoder, name_overrides=None):
        self._args, self._obj, self._lock = (data_dir, encoder_factory, name_overrides), None, threading.Lock()

    def get(self) -> PhotoThemes:
        with self._lock:
            if self._obj is None:
                data_dir, factory, names = self._args
                self._obj = PhotoThemes(data_dir, factory(), names)
            return self._obj

    def analyse(self, photos, overrides=None) -> dict:
        return self.get().analyse(photos, overrides)

    def choices(self):
        """Daftar tema untuk dropdown; dibaca dari file, tidak perlu memuat encoder."""
        return theme_choices(self._args[0], self._args[2])
