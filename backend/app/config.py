"""Pengaturan dari environment variable. Semua punya nilai bawaan yang aman untuk dev."""
import os
from dataclasses import dataclass


def _int(name, default):
    return int(os.getenv(name, default))


@dataclass(frozen=True)
class Settings:
    adapter: str = "app.adapters.dummy"           # modul adapter; ganti ke "app.adapters.friend_template" / modul modelmu
    fallback_adapter: str = ""                    # adapter cadangan bila model utama gagal/timeout; kosong = mati. Disarankan: app.adapters.mal_text_model
    adapter_timeout_s: float = 20.0               # batas waktu satu panggilan model
    allowed_origins: tuple = ("*",)               # produksi: isi alamat website Vercel-mu
    regions: tuple = ("jakarta", "bali", "all")   # "all" = tanpa wilayah (netral)
    min_reviews: int = 1                          # batas keras: minimal teks yang dibutuhkan (1 = satu paragraf cukup)
    recommended_reviews: int = 5                  # di bawah ini hasil tetap keluar, tapi diberi peringatan 'kurang stabil'
    photos_enabled: bool = False                  # tahap awal: hanya teks. Aktifkan (PHOTOS_ENABLED=1) setelah model foto ada
    max_reviews: int = 1000
    max_text_chars: int = 3000                    # teks lebih panjang dipotong
    static_dir: str = "static"                     # kalau ada, halaman web ikut disajikan dari sini (satu alamat untuk semuanya)
    photo_data_dir: str = "data/photo_themes"      # centroid + pemetaan tema foto dari pipeline temanmu
    max_photos: int = 60
    max_photo_bytes: int = 5 * 1024 * 1024        # per foto
    max_total_photo_bytes: int = 40 * 1024 * 1024
    photo_max_side: int = 1024                    # foto diperkecil ke sisi terpanjang ini
    max_body_bytes: int = 50 * 1024 * 1024
    rate_limit_per_min: int = 20                  # per IP, untuk POST /profile
    trust_proxy: bool = False                     # True bila di belakang proxy tepercaya (baca X-Forwarded-For)
    max_concurrent: int = 2                       # inferensi model yang boleh jalan bersamaan
    job_ttl_s: int = 900
    max_jobs: int = 200

    @classmethod
    def from_env(cls) -> "Settings":
        origins = tuple(o.strip() for o in os.getenv("ALLOWED_ORIGINS", "*").split(",") if o.strip())
        regions = tuple(r.strip().lower() for r in os.getenv("REGIONS", "jakarta,bali,all").split(",") if r.strip())
        return cls(
            adapter=os.getenv("MODEL_ADAPTER", cls.adapter),
            fallback_adapter=os.getenv("FALLBACK_ADAPTER", cls.fallback_adapter),
            adapter_timeout_s=float(os.getenv("ADAPTER_TIMEOUT_S", cls.adapter_timeout_s)),
            allowed_origins=origins or ("*",),
            regions=regions,
            min_reviews=_int("MIN_REVIEWS", cls.min_reviews),
            recommended_reviews=_int("RECOMMENDED_REVIEWS", cls.recommended_reviews),
            photos_enabled=os.getenv("PHOTOS_ENABLED", "0") == "1",
            max_reviews=_int("MAX_REVIEWS", cls.max_reviews),
            max_text_chars=_int("MAX_TEXT_CHARS", cls.max_text_chars),
            photo_data_dir=os.getenv("PHOTO_DATA_DIR", cls.photo_data_dir),
            static_dir=os.getenv("STATIC_DIR", cls.static_dir),
            max_photos=_int("MAX_PHOTOS", cls.max_photos),
            max_photo_bytes=_int("MAX_PHOTO_BYTES", cls.max_photo_bytes),
            max_total_photo_bytes=_int("MAX_TOTAL_PHOTO_BYTES", cls.max_total_photo_bytes),
            photo_max_side=_int("PHOTO_MAX_SIDE", cls.photo_max_side),
            max_body_bytes=_int("MAX_BODY_BYTES", cls.max_body_bytes),
            rate_limit_per_min=_int("RATE_LIMIT_PER_MIN", cls.rate_limit_per_min),
            trust_proxy=os.getenv("TRUST_PROXY", "0") == "1",
            max_concurrent=_int("MAX_CONCURRENT", cls.max_concurrent),
            job_ttl_s=_int("JOB_TTL_S", cls.job_ttl_s),
            max_jobs=_int("MAX_JOBS", cls.max_jobs),
        )
