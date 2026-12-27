"""Alur satu permintaan: bersihkan review -> validasi + perkecil foto -> adapter -> validasi kontrak."""
import io
import logging
import re
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from statistics import mean

from PIL import Image, UnidentifiedImageError
from pydantic import ValidationError

from .adapters.base import Photo, Review
from .errors import ApiError
from .schemas import ProfileRequest, ProfileResult

log = logging.getLogger("hotelapi")
Image.MAX_IMAGE_PIXELS = 40_000_000
ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}
_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="adapter")  # model berjalan di sini agar bisa diberi batas waktu
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _norm(t: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", t).lower().split())


def clean_reviews(req: ProfileRequest, s):
    """-> (review bersih, jumlah kembar). Teks kosong dibuang, teks terlalu panjang dipotong, kembar dibuang."""
    if len(req.reviews) > s.max_reviews:
        raise ApiError(422, "too_many_reviews", f"Maksimal {s.max_reviews} review per permintaan.", {"received": len(req.reviews)})
    seen, out, dupes = set(), [], 0
    for r in req.reviews:
        text = _CTRL.sub(" ", r.text).strip()[: s.max_text_chars]
        if not text:
            continue
        k = _norm(text)
        if k in seen:
            dupes += 1
            continue
        seen.add(k)
        out.append((text, r))
    if len(out) < s.min_reviews:
        raise ApiError(422, "empty_text", "Teks kosong. Tulis atau tempel minimal satu paragraf.", {"usable": len(out), "minimum": s.min_reviews})
    return out, dupes


def prepare_photos(uploads, tmpdir, s):
    """uploads: [(nama, bytes)] -> {nama: Photo}. Tolak yang bukan gambar; perkecil dan simpan sebagai JPEG sementara."""
    out = {}
    for i, (name, data) in enumerate(uploads, 1):
        if name in out:
            raise ApiError(422, "duplicate_photo_name", f"Nama foto kembar: {name}")
        try:
            img = Image.open(io.BytesIO(data))
            fmt = img.format
            img.verify()
            img = Image.open(io.BytesIO(data))
            img.load()
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
            raise ApiError(415, "unsupported_image", f"Bukan gambar yang valid: {name}", {"name": name}) from None
        if fmt not in ALLOWED_FORMATS:
            raise ApiError(415, "unsupported_image", f"Format foto harus JPEG, PNG, atau WEBP: {name}", {"name": name, "format": fmt})
        img = img.convert("RGB")
        img.thumbnail((s.photo_max_side, s.photo_max_side))
        path = f"{tmpdir}/p{i}.jpg"
        img.save(path, "JPEG", quality=85)
        out[name] = Photo(id=f"p{i}", path=path, original_name=name)
    return out


def _photo_fallback(photo_an, photos, overrides, why):
    """Model foto gagal: pakai HANYA tema yang dipilih pengguna sendiri (tanpa tebakan). Bila tidak ada pilihan -> None."""
    chosen = {n: int(t) for n, t in overrides.items() if n in photos}
    if not chosen:
        return None
    names = {c["id"]: c for c in photo_an.choices()}
    bad = [t for t in chosen.values() if t not in names]
    if bad:
        raise ApiError(422, "invalid_photo_theme", f"Tema foto tidak dikenal: {bad[0]}")
    counts = {}
    for t in chosen.values():
        counts[t] = counts.get(t, 0) + 1
    n = len(chosen)
    return {"encoder": "pilihan pengguna (model foto tidak tersedia)", "n_photos": n, "n_uncertain": 0, "n_corrected": n,
            "themes": [{"theme_id": t, "theme": names[t]["name"], "is_misc": names[t]["is_misc"], "n_photos": k, "share": round(k / n, 4)}
                       for t, k in sorted(counts.items(), key=lambda kv: -kv[1])],
            "photos": [{"name": nm, "cluster_id": -1, "predicted_theme_id": None, "predicted_theme": None, "theme_id": t, "theme": names[t]["name"],
                        "is_misc": names[t]["is_misc"], "user_corrected": True, "distance": 0.0, "margin": 0.0, "uncertain": False}
                       for nm, t in chosen.items()]}


def _call_adapter(adapter, reviews, plist, region, tier, timeout):
    """Panggil adapter dengan batas waktu. Semua kegagalan model diubah jadi ApiError berkode (bukan galat mentah)."""
    fut = _POOL.submit(adapter.profile_hotel, reviews, plist, region, tier)
    try:
        return fut.result(timeout=timeout)
    except ApiError:
        raise
    except FutureTimeout:
        fut.cancel()
        raise ApiError(504, "adapter_timeout", f"Model tidak menjawab dalam {timeout} detik.") from None
    except NotImplementedError:
        raise ApiError(501, "adapter_not_implemented", "Adapter model belum diisi.") from None
    except Exception as e:  # noqa: BLE001
        log.exception("adapter gagal (%s)", type(e).__name__)
        raise ApiError(500, "adapter_error", "Model gagal memproses permintaan.") from None


def _finish(raw, req, cleaned, dupes, uploads, pa, s):
    """Lengkapi bagian yang dihitung backend, lalu validasi kontrak. raw boleh berasal dari model utama maupun cadangan."""
    ratings = [r.rating for _, r in cleaned if r.rating is not None]
    inp = raw.get("input") if isinstance(raw, dict) else None
    if isinstance(inp, dict):  # bagian yang dihitung backend, tidak mengandalkan adapter
        inp.update(n_reviews_received=len(req.reviews), n_duplicates=dupes, n_photos_received=len(uploads),
                   avg_rating=round(mean(ratings), 3) if ratings else None)
    if pa and isinstance(raw, dict):  # analisis foto dikerjakan backend; adapter tidak perlu tahu
        raw["photo_analysis"] = {k: pa[k] for k in ("encoder", "n_photos", "n_uncertain", "n_corrected")}
        raw["photo_analysis"]["themes"] = [{"theme_id": t["theme_id"], "theme": t["theme"], "is_misc": t["is_misc"], "n_photos": t["n_photos"], "share": t["share"]} for t in pa["themes"]]
        raw["photo_analysis"]["photos"] = [{k: x[k] for k in ("name", "predicted_theme_id", "theme_id", "theme", "user_corrected", "uncertain")} for x in pa["photos"]]
        if isinstance(inp, dict):
            inp["n_photos_used"] = pa["n_photos"]
        if isinstance(raw.get("features"), list):
            raw["features"] += [{"id": f"photo_theme_{t['theme_id']}", "name": t["theme"], "kind": "photo_theme", "share": t["share"],
                                 "own_tier": None, "next_tier": None, "position": "unknown"} for t in pa["themes"]]
    if isinstance(raw, dict) and len(cleaned) < s.recommended_reviews:
        raw.setdefault("warnings", [])
        if isinstance(raw["warnings"], list):
            raw["warnings"].append({"code": "few_texts", "message": f"Teks yang dibaca baru {len(cleaned)}. Hasil lebih stabil dengan {s.recommended_reviews} review atau lebih."})
    try:
        return ProfileResult.model_validate(raw).model_dump(mode="json")
    except ValidationError as e:
        detail = [{"field": ".".join(map(str, x["loc"])), "problem": x["msg"]} for x in e.errors()[:12]]
        log.error("hasil adapter melanggar kontrak: %s", detail)
        raise ApiError(500, "adapter_contract_error", "Hasil model tidak sesuai kontrak data.", detail) from None


def process(req: ProfileRequest, uploads, s, adapter, photo_an=None, fallback=None) -> dict:
    if req.region.lower() not in s.regions:
        raise ApiError(422, "invalid_region", f"Wilayah harus salah satu dari: {', '.join(s.regions)}.")
    region = req.region.lower()
    if uploads and not s.photos_enabled:
        raise ApiError(422, "photos_disabled", "Analisis foto belum aktif. Kirim teks saja.")
    cleaned, dupes = clean_reviews(req, s)
    names = {n for n, _ in uploads}
    for _, r in cleaned:
        for p in r.photos:
            if p not in names:
                raise ApiError(422, "unknown_photo", f"Review merujuk foto yang tidak diunggah: {p}")
    for pn in req.photo_themes:
        if pn not in names:
            raise ApiError(422, "unknown_photo", f"Koreksi tema merujuk foto yang tidak diunggah: {pn}")
    pa, photo_warning = None, None
    with tempfile.TemporaryDirectory(prefix="hotelapi-") as tmp:
        photos = prepare_photos(uploads, tmp, s)
        if photos and photo_an is not None:
            try:
                pa = photo_an.analyse(list(photos.values()), req.photo_themes)
            except ApiError as e:
                if e.status < 500:
                    raise  # salah input (mis. tema tidak dikenal), bukan kegagalan model
                pa, photo_warning = None, e.code
            except Exception as e:  # noqa: BLE001  (torch/open_clip jatuh, memori habis, dll.)
                log.exception("model foto gagal (%s)", type(e).__name__)
                pa, photo_warning = None, "photo_model_error"
            if pa is None:  # cadangan: tema pilihan pengguna saja; teks tetap diproses
                pa = _photo_fallback(photo_an, photos, req.photo_themes, photo_warning)
        info = {x["name"]: x for x in pa["photos"]} if pa else {}
        reviews = [Review(index=i, text=t, rating=r.rating, photo_ids=tuple(photos[p].id for p in r.photos))
                   for i, (t, r) in enumerate(cleaned)]
        by_review = {}
        for i, (_, r) in enumerate(cleaned):
            for p in r.photos:
                by_review[p] = i
        plist = [Photo(p.id, p.path, p.original_name, by_review.get(n),
                       *( (info[n]["theme_id"], info[n]["theme"], info[n]["uncertain"], info[n]["user_corrected"]) if n in info else () ))
                 for n, p in photos.items()]
        try:
            raw = _call_adapter(adapter, reviews, plist, region, req.tier, s.adapter_timeout_s)
            result = _finish(raw, req, cleaned, dupes, uploads, pa, s)
        except ApiError as primary:
            if primary.status < 500 or fallback is None:
                raise
            log.error("model utama gagal (%s), memakai model cadangan", primary.code)
            try:
                raw = _call_adapter(fallback, reviews, plist, region, req.tier, s.adapter_timeout_s)
                result = _finish(raw, req, cleaned, dupes, uploads, pa, s)
            except ApiError as second:
                if second.status < 500:
                    raise
                raise ApiError(503, "model_unavailable", "Model prediksi sedang tidak tersedia. Coba lagi nanti.",
                               {"primary": primary.code, "fallback": second.code}, {"Retry-After": "30"}) from None
            result["model"]["fallback"] = True
            result["model"]["primary_error"] = primary.code
            result["warnings"].append({"code": "fallback_model", "message": "Model utama sedang bermasalah, jadi perkiraan ini memakai model cadangan yang lebih sederhana. Anggap sebagai gambaran kasar."})
    if photo_warning:
        result["warnings"].append({"code": "photo_model_unavailable", "message": (
            "Model foto sedang tidak tersedia. Tema foto yang kamu pilih sendiri tetap dipakai; foto lain tidak dianalisis." if pa
            else "Model foto sedang tidak tersedia, jadi foto tidak dianalisis. Hasil ini dari teks saja.")})
    return result
