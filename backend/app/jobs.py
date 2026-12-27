"""Pekerjaan latar belakang untuk inferensi yang lama (foto + OpenCLIP). Dalam memori, satu proses saja."""
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from .errors import ApiError


class JobStore:
    def __init__(self, workers: int, ttl_s: int, max_jobs: int):
        self.pool = ThreadPoolExecutor(max_workers=max(1, workers), thread_name_prefix="job")
        self.ttl, self.max_jobs = ttl_s, max_jobs
        self.jobs, self.lock = {}, threading.Lock()

    def _gc(self):
        now = time.time()
        for k in [k for k, j in self.jobs.items() if now - j["created"] > self.ttl]:
            del self.jobs[k]

    def submit(self, fn) -> str:
        with self.lock:
            self._gc()
            if len(self.jobs) >= self.max_jobs:
                raise ApiError(503, "busy", "Antrean penuh. Coba lagi sebentar.", headers={"Retry-After": "30"})
            jid = uuid.uuid4().hex
            self.jobs[jid] = {"status": "queued", "created": time.time()}

        def run():
            self._set(jid, status="running")
            try:
                self._set(jid, status="done", result=fn())
            except ApiError as e:
                self._set(jid, status="error", error={"code": e.code, "message": e.message, "detail": e.detail})
            except Exception:  # noqa: BLE001
                self._set(jid, status="error", error={"code": "internal", "message": "Terjadi galat di server."})

        self.pool.submit(run)
        return jid

    def _set(self, jid, **kw):
        with self.lock:
            if jid in self.jobs:
                self.jobs[jid].update(kw)

    def get(self, jid: str):
        with self.lock:
            self._gc()
            j = self.jobs.get(jid)
            return None if j is None else {k: v for k, v in j.items() if k != "created"}
