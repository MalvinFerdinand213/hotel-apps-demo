"""Server API (Starlette). Jalankan:  uvicorn app.main:app --host 0.0.0.0 --port 7860

  GET  /health            status + versi model
  GET  /meta              versi model, daftar fitur, batas input
  POST /profile           profilkan satu hotel. JSON (tanpa foto) atau multipart (field "payload" + banyak "photos")
                          ?wait=false -> 202 + job_id (untuk proses lama), lalu GET /jobs/{id}
  POST /photos            analisis foto sungguhan (OpenCLIP + centroid): tema tiap foto + ringkasan. Perlu PHOTOS_ENABLED=1
  GET  /jobs/{id}         status pekerjaan latar belakang
"""
import json
import logging
import tempfile
import threading
import time
import uuid

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from pathlib import Path

from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .adapters import load_adapter
from .config import Settings
from .errors import ApiError
from .jobs import JobStore
from .photo_themes import LazyPhotoThemes
from .ratelimit import SlidingWindowLimiter
from .schemas import ProfileRequest
from .service import prepare_photos, process

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("hotelapi")


def _err(status, code, message, detail=None, headers=None):
    body = {"error": {"code": code, "message": message}}
    if detail is not None:
        body["error"]["detail"] = detail
    return JSONResponse(body, status_code=status, headers=headers)


def create_app(settings: Settings | None = None, adapter=None, photo_analyzer=None, fallback=None) -> Starlette:
    s = settings or Settings.from_env()
    photo_an = photo_analyzer or LazyPhotoThemes(s.photo_data_dir)
    ad = adapter or load_adapter(s.adapter)
    meta = ad.get_meta()
    fb = fallback or (load_adapter(s.fallback_adapter) if s.fallback_adapter and s.fallback_adapter != s.adapter else None)
    limiter = SlidingWindowLimiter(s.rate_limit_per_min)
    sem = threading.BoundedSemaphore(s.max_concurrent)
    jobs = JobStore(s.max_concurrent, s.job_ttl_s, s.max_jobs)

    def client_ip(request: Request) -> str:
        if s.trust_proxy:
            xff = request.headers.get("x-forwarded-for", "")
            if xff:
                return xff.split(",")[0].strip()
        return request.client.host if request.client else "?"

    def parse_request(raw: str) -> ProfileRequest:
        try:
            return ProfileRequest.model_validate(json.loads(raw))
        except (ValueError, TypeError) as e:  # JSONDecodeError & ValidationError turunan ValueError
            errs = getattr(e, "errors", None)
            detail = [{"field": ".".join(map(str, x["loc"])), "problem": x["msg"]} for x in errs()[:10]] if errs else None
            raise ApiError(422, "invalid_payload", "Isi permintaan tidak valid.", detail) from None

    async def read_input(request: Request, need_payload: bool = True):
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > s.max_body_bytes:
            raise ApiError(413, "body_too_large", f"Permintaan melebihi {s.max_body_bytes // (1024 * 1024)} MB.")
        ctype = request.headers.get("content-type", "")
        if ctype.startswith("application/json"):
            raw = (await request.body()).decode("utf-8", "replace")
            return parse_request(raw), []
        if not ctype.startswith("multipart/form-data"):
            raise ApiError(415, "unsupported_content_type", "Kirim application/json atau multipart/form-data.")
        try:
            form = await request.form(max_files=s.max_photos, max_fields=10, max_part_size=8 * 1024 * 1024)
        except Exception:  # noqa: BLE001  (MultiPartException: terlalu banyak file / bagian terlalu besar)
            raise ApiError(413, "invalid_form", f"Formulir tidak valid atau melebihi batas ({s.max_photos} foto).") from None
        req = None
        if need_payload:
            payload = form.get("payload")
            if not isinstance(payload, str):
                raise ApiError(422, "invalid_payload", 'Field "payload" (JSON) wajib ada.')
            req = parse_request(payload)
        uploads, total = [], 0
        for f in form.getlist("photos"):
            if not isinstance(f, UploadFile):
                continue
            if not s.photos_enabled:
                raise ApiError(422, "photos_disabled", "Analisis foto belum aktif. Kirim teks saja.")
            data = await f.read(s.max_photo_bytes + 1)
            if len(data) > s.max_photo_bytes:
                raise ApiError(413, "photo_too_large", f"Foto maksimal {s.max_photo_bytes // (1024 * 1024)} MB: {f.filename}")
            total += len(data)
            if total > s.max_total_photo_bytes:
                raise ApiError(413, "photos_too_large", f"Total foto maksimal {s.max_total_photo_bytes // (1024 * 1024)} MB.")
            uploads.append((f.filename or f"foto{len(uploads) + 1}", data))
        return req, uploads

    def run_model(req, uploads, wait_for_slot: bool):
        if not sem.acquire(blocking=wait_for_slot):
            raise ApiError(503, "busy", "Server sedang sibuk. Coba lagi sebentar.", headers={"Retry-After": "10"})
        try:
            return process(req, uploads, s, ad, photo_an if s.photos_enabled else None, fb)
        finally:
            sem.release()

    async def health(request):
        return JSONResponse({"status": "ok", "adapter": s.adapter, "model_version": meta.get("version"), "is_dummy": bool(meta.get("is_dummy"))})

    async def get_meta(request):
        return JSONResponse({**meta, "regions": list(s.regions), "min_reviews": s.min_reviews, "recommended_reviews": s.recommended_reviews, "photos_enabled": s.photos_enabled,
                             "photo_themes": photo_an.choices() if s.photos_enabled else [],
                             "limits": {"max_reviews": s.max_reviews, "max_text_chars": s.max_text_chars, "max_photos": s.max_photos,
                                        "max_photo_bytes": s.max_photo_bytes, "max_total_photo_bytes": s.max_total_photo_bytes}})

    async def profile(request: Request):
        rid, t0 = uuid.uuid4().hex[:8], time.monotonic()
        ok, wait = limiter.check(client_ip(request))
        if not ok:
            raise ApiError(429, "rate_limited", "Terlalu banyak permintaan. Coba lagi nanti.", headers={"Retry-After": str(int(wait))})
        req, uploads = await read_input(request)
        async_mode = request.query_params.get("wait", "true").lower() == "false"
        meta_log = f"rid={rid} reviews={len(req.reviews)} photos={len(uploads)} region={req.region} tier={req.tier}"  # tanpa isi review
        if async_mode:
            jid = jobs.submit(lambda: run_model(req, uploads, True))
            log.info("%s job=%s accepted", meta_log, jid)
            return JSONResponse({"job_id": jid, "poll_url": f"/jobs/{jid}"}, status_code=202, headers={"X-Request-ID": rid})
        try:
            result = await run_in_threadpool(run_model, req, uploads, False)
        except ApiError as e:
            log.info("%s status=%s code=%s ms=%d", meta_log, e.status, e.code, (time.monotonic() - t0) * 1000)
            raise
        log.info("%s status=200 ms=%d", meta_log, (time.monotonic() - t0) * 1000)
        return JSONResponse(result, headers={"X-Request-ID": rid, "Cache-Control": "no-store"})

    async def photos_route(request: Request):
        """Analisis foto saja (tema tiap foto + ringkasan). Memakai model foto sungguhan; tidak memperkirakan bintang."""
        ok, wait = limiter.check(client_ip(request))
        if not ok:
            raise ApiError(429, "rate_limited", "Terlalu banyak permintaan. Coba lagi nanti.", headers={"Retry-After": str(int(wait))})
        if not s.photos_enabled:
            raise ApiError(422, "photos_disabled", "Analisis foto belum aktif.")
        _, uploads = await read_input(request, need_payload=False)
        if not uploads:
            raise ApiError(422, "no_photos", "Kirim minimal satu foto di field \"photos\".")

        def work():
            if not sem.acquire(blocking=False):
                raise ApiError(503, "busy", "Server sedang sibuk. Coba lagi sebentar.", headers={"Retry-After": "10"})
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    try:
                        return photo_an.analyse(list(prepare_photos(uploads, tmp, s).values()))
                    except ApiError as e:
                        if e.status < 500:
                            raise
                        raise ApiError(503, "photo_model_unavailable", "Model foto sedang tidak tersedia. Pilih kategori foto secara manual.",
                                       {"choices": photo_an.choices(), "manual": True}) from None
                    except Exception:  # noqa: BLE001
                        log.exception("model foto gagal")
                        raise ApiError(503, "photo_model_unavailable", "Model foto sedang tidak tersedia. Pilih kategori foto secara manual.",
                                       {"choices": photo_an.choices(), "manual": True}) from None
            finally:
                sem.release()
        return JSONResponse(await run_in_threadpool(work), headers={"Cache-Control": "no-store"})

    async def job(request: Request):
        j = jobs.get(request.path_params["job_id"])
        if j is None:
            raise ApiError(404, "job_not_found", "Pekerjaan tidak ditemukan atau sudah kedaluwarsa.")
        return JSONResponse(j, headers={"Cache-Control": "no-store"})

    async def api_error(request, exc: ApiError):
        return _err(exc.status, exc.code, exc.message, exc.detail, exc.headers)

    async def http_error(request, exc: HTTPException):
        return _err(exc.status_code, "http_error", str(exc.detail))

    async def crash(request, exc: Exception):
        log.exception("galat tak terduga (%s)", type(exc).__name__)
        return _err(500, "internal", "Terjadi galat di server.")

    app = Starlette(
        routes=[Route("/health", health), Route("/meta", get_meta), Route("/profile", profile, methods=["POST"]), Route("/photos", photos_route, methods=["POST"]),
                Route("/jobs/{job_id}", job)]
               + ([Mount("/", app=StaticFiles(directory=s.static_dir, html=True), name="web")] if Path(s.static_dir, "index.html").is_file() else []),
        middleware=[Middleware(CORSMiddleware, allow_origins=list(s.allowed_origins), allow_methods=["GET", "POST", "OPTIONS"],
                               allow_headers=["*"], expose_headers=["X-Request-ID", "Retry-After"], max_age=600)],
        exception_handlers={ApiError: api_error, HTTPException: http_error, Exception: crash},
    )
    app.state.settings, app.state.adapter = s, ad
    return app


app = create_app() if __name__ != "__main__" else None
