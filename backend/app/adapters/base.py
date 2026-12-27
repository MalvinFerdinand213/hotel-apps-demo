"""Antarmuka adapter model. Backend hanya memanggil dua fungsi ini; isi model sepenuhnya urusan adapter.

Sebuah adapter adalah modul Python (mis. app/adapters/model_temanku.py) yang punya:

    def get_meta() -> dict
        {"version": str, "is_dummy": bool, "features": [{"id","name","kind"}, ...]}
        Dipanggil sekali saat server start (juga untuk GET /meta). Boleh memuat model di sini.

    def profile_hotel(reviews, photos, region, tier) -> dict
        reviews : list[Review]   review yang SUDAH dibersihkan backend (tidak kosong, tidak kembar, teks dipotong)
        photos  : list[Photo]    foto yang SUDAH divalidasi dan diperkecil (file JPEG sementara; dihapus backend setelah selesai)
        region  : str            salah satu Settings.regions
        tier    : int            bintang hotel yang tampil di Google (1-5)
        return  : dict sesuai app.schemas.ProfileResult (backend memvalidasinya; bila salah -> galat 500 adapter_contract_error)

Backend mengisi sendiri: input.n_reviews_received, n_duplicates, n_photos_received, avg_rating.
Adapter mengisi: n_reviews_used, n_photos_used, language_mix, dan semua bagian lain.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Review:
    index: int                     # urutan di antara review yang lolos pembersihan
    text: str
    rating: float | None = None
    photo_ids: tuple = ()          # id foto (Photo.id) milik review ini


@dataclass(frozen=True)
class Photo:
    id: str                        # id stabil dalam satu permintaan, mis. "p1"
    path: str                      # file JPEG sementara (sisi terpanjang <= photo_max_side)
    original_name: str = ""
    review_index: int | None = None
    theme_id: int | None = None    # tema foto (sudah termasuk koreksi pengguna), diisi backend bila analisis foto aktif
    theme: str | None = None
    uncertain: bool = False
    user_corrected: bool = False
