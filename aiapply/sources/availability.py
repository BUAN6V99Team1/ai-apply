"""Release-time availability check for one specific job-board posting (deterministic; no model).

Design test (the professor's concern): a careers page answering HTTP 200 does not show that
*this* opening still accepts applications. Observed on 2026-11-16: a nonexistent Greenhouse job
URL redirected (302) to ``job-boards.greenhouse.io/<board>?error=true`` and returned 200, and a
nonexistent Samsara role redirected to the generic ``/company/careers/roles`` page and returned
200. The posting-specific API endpoints returned 404 for the same IDs.

The check therefore makes at most two bounded GET requests:

1. **Official board, posting-specific endpoint** (Greenhouse ``/v1/boards/{board}/jobs/{id}``,
   Lever ``/v0/postings/{site}/{id}``). 200 with the same ID means the board lists it; 404 or 410
   means it is **closed**. Anything else (timeout, 429, 5xx, wrong ID) means **unverified**.
2. **The provider's own application link** (Greenhouse ``absolute_url``, Lever ``applyUrl``),
   only if step 1 found the posting. It must answer 200 at a URL that still contains this
   posting's ID. A redirect to a page without the ID (a generic careers page), a 404, or an
   error makes the result **unverified**, never "open".

Result ``open`` requires both. Transient answers (timeouts, connection errors, 429, 5xx and automated-traffic
challenges) are retried a bounded number of times (``RETRIES``, short backoff); no model is involved. Since
2026-12-01 (INC-018) a challenge is named as such: a WAF in front of an employer-hosted careers page (seen: AWS WAF
``x-amzn-waf-action: challenge``, HTTP 202 from CloudFront) answers instead of the page, which says nothing about
whether the posting is open. Every result states ``closed_evidence`` (true only for 404/410 from the official
endpoint) and a plain ``summary``. Neither check is independent corroboration: an employer-hosted
page that carries a Greenhouse ``gh_jid`` delegates to the same ATS, and that is stated in
``corroboration``. Results from the fixture client are labelled SIMULATED.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from aiapply.sources.adapters import SourcePosting, greenhouse_job_url, lever_job_url
from aiapply.sources.http import HttpClient

ATS_HOSTS = {"job-boards.greenhouse.io", "boards.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co"}


def _api_url(sp: SourcePosting) -> str:
    return greenhouse_job_url(sp.board, sp.source_posting_id) if sp.provider == "greenhouse" else lever_job_url(sp.board, sp.source_posting_id)


RETRIES = 2            # extra attempts per request for a transient answer (so at most 3 GETs per step)
BACKOFF_S = (1.0, 2.5)

SUMMARY = {"open": "Posting confirmed open", "unverified": "Availability not confirmed",
           "closed": "Posting closed"}


def challenge_of(r: Any) -> str | None:
    """The automated-traffic challenge that answered instead of the page, if the response shows one."""
    h = getattr(r, "headers", None) or {}
    waf = (h.get("x-amzn-waf-action") or "").lower()
    if waf in ("challenge", "captcha"):
        return f"AWS WAF {waf} (HTTP {r.status}, server {h.get('server') or 'unknown'})"
    if (h.get("cf-mitigated") or "").lower() == "challenge":
        return f"Cloudflare challenge (HTTP {r.status})"
    body = (getattr(r, "body", b"") or b"")[:4096]
    if b"awsWafCookieDomainList" in body or b"gokuProps" in body:
        return f"AWS WAF challenge page (HTTP {r.status})"
    if b"/cdn-cgi/challenge-platform" in body:
        return f"Cloudflare challenge page (HTTP {r.status})"
    return None


def _transient(r: Any) -> bool:
    return (r.status is None or r.status == 429 or (r.status or 0) >= 500 or r.status == 202
            or challenge_of(r) is not None)


def _get(client: HttpClient, url: str, accept: str, retries: int, sleep: Any) -> tuple[Any, list[dict[str, Any]]]:
    """GET with bounded retries of transient answers. Returns the last response and every attempt's summary."""
    attempts: list[dict[str, Any]] = []
    r = None
    for i in range(retries + 1):
        r = client.get(url, accept=accept)
        ch = challenge_of(r)
        attempts.append({"attempt": i + 1, "status": r.status, "error": r.error, **({"challenge": ch} if ch else {})})
        if not _transient(r) or i == retries:
            break
        wait = r.retry_after if r.retry_after and r.retry_after <= 5 else BACKOFF_S[min(i, len(BACKOFF_S) - 1)]
        if sleep is not None:
            sleep(wait)
    return r, attempts


def check_availability(client: HttpClient, sp: SourcePosting, *, retries: int = RETRIES,
                       sleep: Any = time.sleep) -> dict[str, Any]:
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if getattr(client, "simulated", False):
        sleep = None  # fixture responses: nothing to wait for
    out: dict[str, Any] = {
        "identity": sp.identity, "provider": sp.provider, "board": sp.board, "source_posting_id": sp.source_posting_id,
        "application_url": sp.application_url, "checked_at": checked_at,
        "mode": "SIMULATED (fixture responses)" if client.simulated else "LIVE (read-only HTTP)",
        "checks": [],
    }

    def done(result: str, reason: str, closed_evidence: bool = False) -> dict[str, Any]:
        out["result"], out["reason"] = result, reason
        out["summary"] = SUMMARY[result]
        out["closed_evidence"] = closed_evidence
        out["listed_on_board"] = any(c.get("finding") == "listed" for c in out["checks"])
        host = urlparse(sp.application_url).netloc
        out["corroboration"] = (
            f"Both checks rely on {sp.provider}: the application link is the provider-hosted page ({host}). "
            "This is not independent corroboration."
            if host in ATS_HOSTS else
            f"The application link is employer-hosted ({host}) but carries the same {sp.provider} posting ID, "
            "so it delegates to the same ATS. This is not independent corroboration.")
        return out

    # 1. Posting-specific endpoint on the employer's official board.
    r1, a1 = _get(client, _api_url(sp), "application/json", retries, sleep)
    step1: dict[str, Any] = {"step": "official board: posting-specific endpoint", **r1.summary(), "attempts": a1}
    out["checks"].append(step1)
    if r1.status in (404, 410):
        step1["finding"] = "not listed"
        return done("closed", f"The employer's official {sp.provider} board no longer lists posting "
                              f"{sp.source_posting_id} (HTTP {r1.status} from {r1.url}).", closed_evidence=True)
    if r1.status != 200:
        step1["finding"] = "error"
        what = r1.error or f"HTTP {r1.status}"
        return done("unverified", f"The {sp.provider} posting endpoint could not be checked after {len(a1)} attempt(s) "
                                  f"({what}). A failed check is not evidence that the job closed.")
    try:
        got = str(r1.json().get("id"))
    except (ValueError, AttributeError):
        got = None
    if got != sp.source_posting_id:
        step1["finding"] = f"unexpected body (id {got!r})"
        return done("unverified", f"The {sp.provider} posting endpoint answered 200 but did not return posting {sp.source_posting_id}.")
    step1["finding"] = "listed"

    # 2. The provider's own application destination must still identify this posting.
    r2, a2 = _get(client, sp.application_url, "text/html", retries, sleep)
    step2: dict[str, Any] = {"step": "application link (provider's own)", **r2.summary(), "attempts": a2}
    out["checks"].append(step2)
    ch = challenge_of(r2)
    if r2.status == 200 and sp.source_posting_id in r2.final_url and not ch:
        step2["finding"] = "posting-specific page"
        return done("open", f"Posting {sp.source_posting_id} is listed on the official {sp.provider} board, and its "
                            "application link answers 200 at a URL that still identifies this posting.")
    host = urlparse(r2.final_url or sp.application_url).netloc
    if ch:
        step2["finding"] = "automated-traffic challenge"
        step2["challenge"] = ch
        return done("unverified", f"The official {sp.provider} board lists posting {sp.source_posting_id} (HTTP 200, same "
                                  f"ID), but the application page at {host} answered with an automated-traffic "
                                  f"challenge ({ch}) on {len(a2)} attempt(s) instead of the page, so it could not be "
                                  "read. This is not evidence that the job closed; open the posting link to check it "
                                  "yourself.")
    if r2.status == 200:
        step2["finding"] = "redirected to a generic page"
        return done("unverified", f"The board lists the posting, but the application link redirected to {r2.final_url}, which "
                                  "does not identify this posting. A generic careers page answering 200 does not prove the "
                                  "opening accepts applications.")
    step2["finding"] = "error"
    what = r2.error or f"HTTP {r2.status}"
    return done("unverified", f"The board lists the posting, but the application link returned {what} after "
                              f"{len(a2)} attempt(s). Not treated as open or closed.")
