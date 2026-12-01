import json
import time


class TimingMiddleware:
    def __init__(self, app, log_path=None):
        self.app = app
        self.log = open(log_path, "a", encoding="utf-8", buffering=1) if log_path else None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        state = {"status": 0, "first_byte_ms": 0.0}

        async def send_with_timing(message):
            if message["type"] == "http.response.start":
                elapsed = (time.perf_counter() - started) * 1000
                state["status"] = message["status"]
                state["first_byte_ms"] = elapsed
                headers = list(message.get("headers", []))
                headers.append((b"server-timing", f"app;dur={elapsed:.1f}".encode()))
                message = {**message, "headers": headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_timing)
        finally:
            if self.log:
                route = scope.get("route")
                self.log.write(json.dumps({
                    "ts": round(time.time(), 3),
                    "method": scope["method"],
                    "path": scope["path"],
                    "route": getattr(route, "path", scope["path"]),
                    "status": state["status"],
                    "first_byte_ms": round(state["first_byte_ms"], 2),
                    "total_ms": round((time.perf_counter() - started) * 1000, 2),
                }) + "\n")
