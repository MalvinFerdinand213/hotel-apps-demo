"""Server uji LOKAL dengan encoder foto PALSU (tebakan acak tapi tetap memakai centroid dan pemetaan tema asli).
Hanya untuk mencoba alur website tanpa torch. Hasil tema fotonya BUKAN hasil model sungguhan.
  PHOTOS_ENABLED=1 MODEL_ADAPTER=app.adapters.mal_text_model python scripts/dev_server_fake_photos.py"""
import os
import sys
import zlib

import numpy as np
import uvicorn
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.photo_themes import LazyPhotoThemes  # noqa: E402

C = np.load("data/photo_themes/cluster_centroids_k20.npy")


class RandomEncoder:
    def embed(self, paths):
        out = []
        for p in paths:
            rng = np.random.default_rng(zlib.crc32(np.asarray(Image.open(p).convert("RGB").resize((8, 8))).tobytes()))
            v = C[rng.integers(0, len(C))] + 0.05 * rng.normal(size=512)
            out.append(v / np.linalg.norm(v))
        return np.array(out, dtype="float32")


if __name__ == "__main__":
    s = Settings.from_env()
    uvicorn.run(create_app(s, photo_analyzer=LazyPhotoThemes(s.photo_data_dir, RandomEncoder)), host="127.0.0.1", port=int(os.getenv("PORT", "7860")))
