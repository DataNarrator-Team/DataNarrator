from collections import deque
from threading import Lock
from time import monotonic

from flask import request
from werkzeug.exceptions import RequestEntityTooLarge


def configure_uat(app):
    app.config.update(DEBUG=False, MAX_CONTENT_LENGTH=8 * 1024 * 1024)
    limits = {"auth": 30, "ai": 30, "work": 40, "all": 180}
    windows = {name: deque() for name in limits}
    lock = Lock()

    @app.before_request
    def limit_requests():
        if request.path == "/dataset/test-upload":
            return {"error": "Sign in to upload a dataset during testing."}, 403

        groups = ["all"]
        if request.path in ("/login", "/register", "/forgot-password", "/reset-password"):
            groups.append("auth")
        elif request.path in ("/analysis/ai-recommend", "/analysis/generate-insights", "/analysis/execute") or request.path.endswith(
            ("/quick-examples", "/ai-recommend-columns")
        ):
            groups.append("ai")
        elif request.path == "/dataset/upload" or request.path.startswith("/analysis/export/") or request.path.endswith("/apply-cleaning"):
            groups.append("work")

        # One shared budget for this small UAT session. Forwarded IPs are not trusted.
        with lock:
            now = monotonic()
            for group in groups:
                times = windows[group]
                while times and now - times[0] >= 60:
                    times.popleft()
            for group in groups:
                times = windows[group]
                if len(times) >= limits[group]:
                    retry = max(1, int(60 - (now - times[0])) + 1)
                    return {"error": "Too many requests. Please try again shortly."}, 429, {"Retry-After": str(retry)}
            for group in groups:
                windows[group].append(now)

    @app.errorhandler(RequestEntityTooLarge)
    def upload_too_large(_error):
        return {"error": "Requests are limited to 8 MiB during testing."}, 413

    @app.after_request
    def prevent_api_caching(response):
        response.headers["Cache-Control"] = "no-store"
        return response
