import threading
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    """Batas permintaan per kunci (IP) dalam 60 detik. Dalam memori: cukup untuk satu proses/worker."""

    def __init__(self, per_minute: int, window_s: float = 60.0):
        self.limit, self.window = per_minute, window_s
        self.hits = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str):
        """(diizinkan, detik_tunggu)"""
        if self.limit <= 0:
            return True, 0.0
        now = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and now - q[0] > self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False, max(1.0, self.window - (now - q[0]))
            q.append(now)
            if len(self.hits) > 10000:  # jaga memori
                for k in [k for k, v in self.hits.items() if not v]:
                    del self.hits[k]
            return True, 0.0
