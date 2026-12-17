"""HTTP health checks and guarded release activation."""
from __future__ import annotations

import urllib.error
import urllib.request
from urllib.parse import urlsplit


class HealthCheckError(ValueError):
    """Raised when a health endpoint is invalid or unhealthy."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_http_health(url: str, *, timeout: float = 5.0) -> dict[str, int | str | bool]:
    """Check one explicit HTTP(S) endpoint without following redirects."""
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0.2 <= timeout <= 30:
        raise HealthCheckError("Timeout must be between 0.2 and 30 seconds.")
    parsed = urlsplit(url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        raise HealthCheckError("Health URL must be an HTTP(S) URL without credentials or fragment.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise HealthCheckError("Health URL has an invalid port.") from exc
    if port is not None and not 1 <= port <= 65535:
        raise HealthCheckError("Health URL has an invalid port.")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "BamDeploy-HealthCheck/1", "Accept": "*/*"},
        method="GET",
    )
    opener = urllib.request.build_opener(_NoRedirect())
    try:
        with opener.open(request, timeout=float(timeout)) as response:
            status = response.status
            healthy = 200 <= status < 300
            return {"healthy": healthy, "status": status, "url": url}
    except urllib.error.HTTPError as exc:
        return {"healthy": False, "status": exc.code, "url": url}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return {"healthy": False, "status": 0, "url": url, "error": str(exc)[:300]}
