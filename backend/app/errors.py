class ApiError(Exception):
    """Galat yang dikembalikan ke klien sebagai {"error": {"code", "message", "detail"}}."""

    def __init__(self, status: int, code: str, message: str, detail=None, headers=None):
        super().__init__(message)
        self.status, self.code, self.message, self.detail, self.headers = status, code, message, detail, headers or {}
