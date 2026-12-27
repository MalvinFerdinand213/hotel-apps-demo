"""KONTRAK DATA antara backend, model, dan website.

- Request  : ProfileRequest  (apa yang dikirim website)
- Response : ProfileResult   (apa yang HARUS dikembalikan model/adapter; website hanya membaca bentuk ini)

Skema JSON-nya ada di schema/profile_result.schema.json (dibuat dari file ini: python scripts/export_schema.py).
"""
import math
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ request
class ReviewIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = ""
    rating: Optional[float] = Field(default=None, ge=1, le=5)
    photos: list[str] = Field(default_factory=list, description="nama file foto (dari field 'photos') milik review ini")

    @field_validator("rating", mode="before")
    @classmethod
    def _nan_to_none(cls, v):
        if isinstance(v, float) and math.isnan(v):
            return None
        return v


class ProfileRequest(BaseModel):
    """Isi salah satu: `text` (satu paragraf = satu teks) atau `reviews` (banyak review)."""
    model_config = ConfigDict(extra="ignore")
    text: Optional[str] = None
    reviews: list[ReviewIn] = Field(default_factory=list)
    region: str
    tier: int = Field(ge=1, le=5, description="bintang hotel yang tampil di Google")
    photo_themes: dict[str, int] = Field(default_factory=dict, description="koreksi pengguna: {nama_file_foto: theme_id} setelah melihat tebakan model")

    @model_validator(mode="after")
    def _one_source(self):
        if self.text and self.text.strip():
            self.reviews = [ReviewIn(text=self.text), *self.reviews]
        if not self.reviews:
            raise ValueError('isi "text" (paragraf) atau "reviews" (daftar review)')
        return self


# ------------------------------------------------------------------ response
Kind = Literal["text_topic", "photo_theme"]
Position = Literal["below", "typical", "above", "unknown"]
Confidence = Literal["low", "medium", "high"]
Prob = Field(ge=0, le=1)


class Quartiles(Strict):
    q25: float = Prob
    median: float = Prob
    q75: float = Prob

    @model_validator(mode="after")
    def _ordered(self):
        if not (self.q25 <= self.median <= self.q75):
            raise ValueError("harus q25 <= median <= q75")
        return self


class NextTier(Strict):
    tier: int = Field(ge=1, le=5)
    median: float = Prob


class Feature(Strict):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1, description="nama tampil (Bahasa Indonesia)")
    kind: Kind
    share: float = Field(ge=0, le=1, description="porsi review (teks) atau foto (foto) hotel ini yang memuat fitur ini")
    own_tier: Optional[Quartiles] = Field(description="sebaran hotel di bintang yang tampil; null bila tidak ada pembanding")
    next_tier: Optional[NextTier] = Field(description="median hotel di bintang tetangga (bintang+1; bila bintang 5 maka 4)")
    position: Position
    # opsional, hanya untuk jalur satu paragraf (tanpa sebaran hotel pembanding)
    said: Optional[bool] = Field(default=None, description="paragraf menyebut topik ini")
    counted: Optional[bool] = Field(default=None, description="dihitung ke perkiraan (topik kualitas bernada negatif dibuat netral)")
    neutral: Optional[bool] = None
    tone: Optional[float] = Field(default=None, ge=-1, le=1, description="nada kalimat yang menyebut topik: -1 negatif .. 1 positif")
    tier_rate: Optional[float] = Field(default=None, ge=0, le=1, description="peluang sebuah review di bintang yang tampil membahas topik ini")
    next_tier_rate: Optional[float] = Field(default=None, ge=0, le=1, description="idem untuk bintang tetangga")


class Driver(Strict):
    feature_id: str
    contribution: float = Field(description="kontribusi ke perkiraan, satuan bintang; positif = ke bintang lebih tinggi (mis. nilai SHAP)")

    @field_validator("contribution")
    @classmethod
    def _finite(cls, v):
        if not math.isfinite(v):
            raise ValueError("harus angka berhingga")
        return v


class RatingLink(Strict):
    feature_id: str
    coef: float = Field(description="selisih rating review (bintang) bila fitur dibahas; + = rating lebih tinggi")
    p: float = Prob
    ci_low: float
    ci_high: float


class Estimate(Strict):
    probs: dict[str, float] = Field(description='peluang tiap bintang, kunci "1".."5", jumlah = 1')
    tier_hat: int = Field(ge=1, le=5)
    confidence: Confidence

    @model_validator(mode="after")
    def _check(self):
        if set(self.probs) != {"1", "2", "3", "4", "5"}:
            raise ValueError('probs harus punya kunci "1".."5"')
        if any((not math.isfinite(p)) or p < 0 or p > 1 for p in self.probs.values()):
            raise ValueError("tiap peluang harus 0..1")
        if abs(sum(self.probs.values()) - 1) > 0.01:
            raise ValueError("jumlah peluang harus 1 (toleransi 0,01)")
        best = max(self.probs.values())
        if self.probs[str(self.tier_hat)] < best - 1e-9:
            raise ValueError("tier_hat harus bintang dengan peluang tertinggi")
        return self


class LangMix(Strict):
    id: float = Prob
    en: float = Prob


class InputSummary(Strict):
    n_reviews_received: int = Field(ge=0)   # diisi backend
    n_duplicates: int = Field(ge=0)         # diisi backend
    n_reviews_used: int = Field(ge=0)       # diisi model: review yang lolos syarat model
    n_photos_received: int = Field(ge=0)    # diisi backend
    n_photos_used: int = Field(ge=0)        # diisi model
    language_mix: LangMix
    avg_rating: Optional[float] = Field(default=None, ge=1, le=5)   # diisi backend


class Peers(Strict):
    scope: str = Field(description='"jakarta" | "bali" | "all": pembanding yang dipakai')
    n_hotels: int = Field(ge=0)
    tier: int = Field(ge=1, le=5)
    next_tier: int = Field(ge=1, le=5)


class PhotoTheme(Strict):
    theme_id: str
    name: str
    share_without_text: float = Field(ge=0, le=1, description="porsi foto tema ini yang topiknya tidak ditulis di teks")
    example_photo_ids: list[str] = Field(default_factory=list)


class PhotoOnly(Strict):
    rate: float = Prob
    peer_median: Optional[float] = Field(default=None, ge=0, le=1)
    themes: list[PhotoTheme]


class PhotoItem(Strict):
    name: str
    predicted_theme_id: Optional[int] = Field(description="tebakan model; null bila model foto tidak tersedia dan tema dipilih manual")
    theme_id: int
    theme: str
    user_corrected: bool
    uncertain: bool


class PhotoThemeShare(Strict):
    theme_id: int
    theme: str
    is_misc: bool
    n_photos: int = Field(ge=1)
    share: float = Prob


class PhotoAnalysis(Strict):
    encoder: str
    n_photos: int = Field(ge=1)
    n_uncertain: int = Field(ge=0)
    n_corrected: int = Field(ge=0)
    themes: list[PhotoThemeShare]
    photos: list[PhotoItem]


class Warning_(Strict):
    code: str
    message: str = Field(description="kalimat untuk pengguna (Bahasa Indonesia)")


class ModelInfo(Strict):
    version: str
    is_dummy: bool = False
    generated_at: str
    fallback: bool = Field(default=False, description="True bila model utama gagal dan hasil ini dari model cadangan")
    primary_error: Optional[str] = Field(default=None, description="kode galat model utama (hanya bila fallback)")


class ProfileResult(Strict):
    model: ModelInfo
    input: InputSummary
    peers: Peers
    estimate: Estimate
    features: list[Feature] = Field(min_length=1)
    drivers: list[Driver]
    rating_links: list[RatingLink]
    photo_only: Optional[PhotoOnly] = None
    photo_analysis: Optional[PhotoAnalysis] = Field(default=None, description="tema tiap foto (tebakan model + koreksi pengguna); diisi backend bila ada foto")
    warnings: list[Warning_] = Field(default_factory=list, description="catatan untuk pengguna; backend menambah 'few_texts' bila teks sedikit")

    @model_validator(mode="after")
    def _refs(self):
        ids = [f.id for f in self.features]
        if len(set(ids)) != len(ids):
            raise ValueError("id fitur harus unik")
        known = set(ids)
        for d in self.drivers:
            if d.feature_id not in known:
                raise ValueError(f"driver merujuk fitur yang tidak ada: {d.feature_id}")
        for r in self.rating_links:
            if r.feature_id not in known:
                raise ValueError(f"rating_link merujuk fitur yang tidak ada: {r.feature_id}")
        return self
