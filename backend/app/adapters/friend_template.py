"""KERANGKA adapter untuk model temanmu. Isi bagian TODO, jangan ubah nama dan bentuk fungsi.

Jalankan server dengan:   MODEL_ADAPTER=app.adapters.friend_template uvicorn app.main:app

Pemetaan dari pipeline temanmu ke ProfileResult (lihat app/schemas.py dan schema/example_result*.json):

  BERTopic (topik teks per review)         -> features[kind="text_topic"].share  = % review hotel yang memuat topik
  OpenCLIP + K-means (tema foto)           -> features[kind="photo_theme"].share = % foto hotel yang masuk tema
  tabel fitur per hotel semua hotel        -> features[].own_tier (q25/median/q75 hotel di bintang yang tampil, per wilayah)
                                              features[].next_tier (median bintang tetangga), peers.n_hotels
  model bintang .predict_proba()           -> estimate.probs {"1".."5"}, tier_hat, confidence
  SHAP values                              -> drivers[] (kontribusi tiap fitur, satuan bintang, + = ke bintang lebih tinggi)
  regresi ordinal rating                   -> rating_links[] (coef, p, ci)
  foto tanpa teks yang menyebut tema itu   -> photo_only (boleh null bila tidak ada foto)

Catatan:
  * Muat model SEKALI (di _load()), bukan di tiap permintaan.
  * `reviews` sudah bersih dan unik; `photos[i].path` adalah file JPEG sementara yang dihapus backend setelah fungsi selesai.
  * Kalau model butuh PyTorch dsb., taruh dependensinya di requirements-model.txt dan pakai di Dockerfile.
"""
from datetime import datetime, timezone

VERSION = "temanmu-0.0"  # TODO: isi dengan versi/tanggal model
_MODEL = None


def _load():
    """TODO: muat BERTopic, OpenCLIP + K-means, model bintang, explainer SHAP, dan tabel pembanding. Cache di _MODEL."""
    global _MODEL
    if _MODEL is None:
        raise NotImplementedError("Isi _load() dengan pemuatan model temanmu.")
    return _MODEL


def get_meta() -> dict:
    # TODO: daftar fitur sesungguhnya (id stabil, nama Indonesia, kind). Boleh dibaca dari file model.
    return {"version": VERSION, "is_dummy": False, "features": []}


def profile_hotel(reviews, photos, region, tier) -> dict:
    m = _load()  # noqa: F841
    # TODO: 1) topik tiap review  2) tema tiap foto  3) fitur hotel  4) probs + SHAP  5) bandingkan dengan hotel sejenis
    raise NotImplementedError
    return {  # bentuk yang harus dikembalikan (contoh lengkap: schema/example_result.json)
        "model": {"version": VERSION, "is_dummy": False, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "input": {}, "peers": {}, "estimate": {}, "features": [], "drivers": [], "rating_links": [], "photo_only": None,
    }
