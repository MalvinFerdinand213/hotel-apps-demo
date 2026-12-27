import io
import logging
import os
import sys

import pytest
from PIL import Image
from starlette.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
logging.disable(logging.CRITICAL)

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.photo_themes import LazyPhotoThemes  # noqa: E402
import numpy as np  # noqa: E402

D = "data/photo_themes"


class FakeEncoder:
    """Pengganti OpenCLIP untuk uji: vektor = centroid cluster yang ditentukan + noise, L2-normal."""
    def __init__(self, clusters, noise=0.0, seed=0):
        self.clusters, self.noise, self.rng = clusters, noise, np.random.default_rng(seed)
        self.c = np.load(f"{D}/cluster_centroids_k20.npy")

    def embed(self, paths):
        v = np.stack([self.c[self.clusters[i % len(self.clusters)]] for i in range(len(paths))]) + self.noise * self.rng.normal(size=(len(paths), 512))
        return (v / np.linalg.norm(v, axis=1, keepdims=True)).astype("float32")


def fake_analyzer(clusters=(5, 1)):
    return LazyPhotoThemes(D, lambda: FakeEncoder(list(clusters)))

TEXTS = ["Kamar bersih dan luas, staf ramah sekali.", "Sarapan enak, lokasi strategis.", "Kolam renang bagus, harga murah.",
         "Kamar agak berisik tapi stafnya friendly.", "Good breakfast and clean room.", "Harga mahal untuk kamar sekecil ini."]


def png(color=(10, 120, 200), size=(80, 60), fmt="PNG"):
    b = io.BytesIO()
    Image.new("RGB", size, color).save(b, fmt)
    return b.getvalue()


@pytest.fixture
def make_client():
    def _make(**kw):
        return TestClient(create_app(Settings(**kw), photo_analyzer=fake_analyzer()), raise_server_exceptions=False)
    return _make


@pytest.fixture
def client(make_client):
    return make_client()


@pytest.fixture
def body():
    return {"reviews": [{"text": t, "rating": 4} for t in TEXTS], "region": "bali", "tier": 4}
