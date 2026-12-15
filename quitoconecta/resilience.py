from time import monotonic

from fastapi import HTTPException
from fastapi.responses import JSONResponse


class Circuit:
    def __init__(self, threshold=5, cooldown=8, now=monotonic):
        self.threshold = threshold
        self.cooldown = cooldown
        self.now = now
        self.failures = 0
        self.until = 0
        self.probe = False

    def acquire(self):
        if self.until:
            if self.now() < self.until or self.probe:
                raise HTTPException(503, "Servicio interno en recuperación")
            self.probe = True

    def finish(self, failed):
        if failed:
            self.failures += 1
            if self.probe or self.failures >= self.threshold:
                self.until = self.now() + self.cooldown
        else:
            self.failures = 0
            self.until = 0
        self.probe = False


class RateLimit:
    """Fixed windows per peer for a loopback laboratory gateway."""
    def __init__(self, app):
        self.app = app
        self.buckets = {}

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] == "http" and scope["method"] == "POST" and (
            path.startswith("/v1/auth/") or path == "/v1/reports"
        ):
            peer = scope["client"][0] if scope.get("client") else "unknown"
            minute = int(monotonic()) // 60
            self.buckets = {key: value for key, value in self.buckets.items() if key[2] == minute}
            key = (peer, path, minute)
            limit = 30 if path == "/v1/reports" else 12
            count = self.buckets.get(key, 0)
            if count >= limit:
                response = JSONResponse({"detail": "Demasiadas solicitudes"}, 429, headers={"Retry-After": str(60-int(monotonic())%60)})
                await response(scope, receive, send)
                return
            self.buckets[key] = count + 1
        await self.app(scope, receive, send)
