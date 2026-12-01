"""Bounded, read-only HTTP for public job-board endpoints, plus a fixture client.

``UrllibClient`` makes one GET with a timeout, a body-size cap, no retries, and
a generic User-Agent that contains no personal data. It records any redirect
chain, so callers can tell a posting-specific page from a redirect to a generic
careers page. ``FixtureHttpClient`` returns saved responses; anything checked
through it is SIMULATED.
"""

from __future__ import annotations

import gzip
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Protocol

USER_AGENT = "ai-apply-course-project/0.3 (read-only public job board client)"
DEFAULT_TIMEOUT = 10.0
MAX_BYTES = 3_000_000
MAX_REDIRECTS = 5
# Response headers kept for diagnosis (never cookies or tokens): who answered and whether it was a bot challenge.
DIAGNOSTIC_HEADERS = ("content-type", "server", "x-amzn-waf-action", "cf-mitigated", "retry-after")


def _diag(headers: Any) -> dict[str, str]:
    if not headers:
        return {}
    return {k: str(headers.get(k))[:120] for k in DIAGNOSTIC_HEADERS if headers.get(k)}


@dataclass
class HttpResponse:
    url: str
    status: int | None  # None when no HTTP status was received (timeout, DNS, TLS...)
    final_url: str
    redirects: list[tuple[int, str]] = field(default_factory=list)
    body: bytes = b""
    error: str | None = None
    retry_after: float | None = None  # seconds, from a Retry-After header on 429/503 responses
    headers: dict[str, str] = field(default_factory=dict)  # diagnostic subset only (DIAGNOSTIC_HEADERS)

    def json(self) -> Any:
        return json.loads(self.body.decode("utf-8"))

    def summary(self) -> dict[str, Any]:
        return {"url": self.url, "status": self.status, "final_url": self.final_url,
                "redirects": [{"status": s, "to": u} for s, u in self.redirects], "error": self.error,
                "bytes": len(self.body), **({"retry_after": self.retry_after} if self.retry_after else {}),
                **({"headers": self.headers} if self.headers else {})}


class HttpClient(Protocol):
    simulated: bool

    def get(self, url: str, accept: str = "application/json", max_bytes: int | None = None) -> HttpResponse: ...


class _Recorder(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def __init__(self) -> None:
        self.chain: list[tuple[int, str]] = []

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: N802 (stdlib signature)
        self.chain.append((code, newurl))
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UrllibClient:
    simulated = False

    def __init__(self, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.timeout = timeout
        self.requests = 0

    def get(self, url: str, accept: str = "application/json", max_bytes: int | None = None) -> HttpResponse:
        """``max_bytes``: a larger cap for one known-large response (a board listing with descriptions); the body,
        after gzip decoding, is never handed to a parser when it exceeds the cap."""
        cap = max_bytes or MAX_BYTES
        if not url.startswith("https://"):
            return HttpResponse(url, None, url, error="refused: only https URLs are fetched")
        self.requests += 1
        rec = _Recorder()
        opener = urllib.request.build_opener(rec)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                                   **({"Accept-Encoding": "gzip"} if max_bytes else {})})
        try:
            with opener.open(req, timeout=self.timeout) as r:
                body = r.read(cap + 1)
                if len(body) <= cap and (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                    try:
                        body = gzip.decompress(body)
                    except (OSError, EOFError) as exc:
                        return HttpResponse(url, r.status, r.geturl(), rec.chain, b"", f"gzip decoding failed: {exc}")
                if len(body) > cap:  # never hand a truncated body to a parser (INC-006)
                    return HttpResponse(url, r.status, r.geturl(), rec.chain, b"",
                                        f"response larger than the {cap:,}-byte cap; not parsed")
                return HttpResponse(url, r.status, r.geturl(), rec.chain, body, headers=_diag(r.headers))
        except urllib.error.HTTPError as e:
            ra = None
            try:
                ra = float(e.headers.get("Retry-After")) if e.headers and e.headers.get("Retry-After") else None
            except (TypeError, ValueError):
                ra = None
            try:
                ebody = e.read(65_536)
            except Exception:  # noqa: BLE001 - the body is only for diagnosis
                ebody = b""
            return HttpResponse(url, e.code, e.geturl() or url, rec.chain, ebody, f"HTTP {e.code}", ra,
                                headers=_diag(e.headers))
        except Exception as e:  # timeout, DNS, TLS, too many redirects
            return HttpResponse(url, None, url, rec.chain, b"", f"{type(e).__name__}: {str(e)[:200]}")


class FixtureHttpClient:
    """Serves saved responses keyed by exact URL. Unknown URLs behave like a network error.

    Route spec: {"status": 200, "json": {...}} | {"status": 404} | {"error": "TimeoutError"}
    | {"status": 200, "redirect_to": "https://..."} | {"status": 429}. A list of specs is
    served in order (the last one repeats), so a fixture can change between calls.
    """

    simulated = True

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = {k: (v if isinstance(v, list) else [v]) for k, v in routes.items()}
        self.calls: dict[str, int] = {}
        self.requests = 0

    def get(self, url: str, accept: str = "application/json", max_bytes: int | None = None) -> HttpResponse:
        self.requests += 1
        specs = self.routes.get(url)
        if specs is None:
            return HttpResponse(url, None, url, error="FixtureError: no saved response for this URL")
        n = self.calls.get(url, 0)
        self.calls[url] = n + 1
        spec = specs[min(n, len(specs) - 1)]
        if "error" in spec:
            return HttpResponse(url, None, url, error=spec["error"])
        status = spec.get("status", 200)
        redirects, final = [], url
        if spec.get("redirect_to"):
            redirects, final = [(302, spec["redirect_to"])], spec["redirect_to"]
        body = json.dumps(spec["json"]).encode("utf-8") if "json" in spec else spec.get("text", "").encode("utf-8")
        return HttpResponse(url, status, final, redirects, body, None if status < 400 else f"HTTP {status}",
                            headers={k.lower(): v for k, v in (spec.get("headers") or {}).items()})
