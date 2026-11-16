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

Result ``open`` requires both. Neither check is independent corroboration: an employer-hosted
page that carries a Greenhouse ``gh_jid`` delegates to the same ATS, and that is stated in
``corroboration``. Results from the fixture client are labelled SIMULATED.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse

from aiapply.sources.adapters import SourcePosting, greenhouse_job_url, lever_job_url
from aiapply.sources.http import HttpClient

ATS_HOSTS = {"job-boards.greenhouse.io", "boards.greenhouse.io", "jobs.lever.co", "jobs.eu.lever.co"}


def _api_url(sp: SourcePosting) -> str:
    return greenhouse_job_url(sp.board, sp.source_posting_id) if sp.provider == "greenhouse" else lever_job_url(sp.board, sp.source_posting_id)


def check_availability(client: HttpClient, sp: SourcePosting) -> dict[str, Any]:
    checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out: dict[str, Any] = {
        "identity": sp.identity, "provider": sp.provider, "board": sp.board, "source_posting_id": sp.source_posting_id,
        "application_url": sp.application_url, "checked_at": checked_at,
        "mode": "SIMULATED (fixture responses)" if client.simulated else "LIVE (read-only HTTP)",
        "checks": [],
    }

    def done(result: str, reason: str) -> dict[str, Any]:
        out["result"], out["reason"] = result, reason
        host = urlparse(sp.application_url).netloc
        out["corroboration"] = (
            f"Both checks rely on {sp.provider}: the application link is the provider-hosted page ({host}). "
            "This is not independent corroboration."
            if host in ATS_HOSTS else
            f"The application link is employer-hosted ({host}) but carries the same {sp.provider} posting ID, "
            "so it delegates to the same ATS. This is not independent corroboration.")
        return out

    # 1. Posting-specific endpoint on the employer's official board.
    r1 = client.get(_api_url(sp))
    step1: dict[str, Any] = {"step": "official board: posting-specific endpoint", **r1.summary()}
    out["checks"].append(step1)
    if r1.status in (404, 410):
        step1["finding"] = "not listed"
        return done("closed", f"The employer's official {sp.provider} board no longer lists posting "
                              f"{sp.source_posting_id} (HTTP {r1.status} from {r1.url}).")
    if r1.status != 200:
        step1["finding"] = "error"
        return done("unverified", f"The {sp.provider} posting endpoint could not be checked ({r1.error or f'HTTP {r1.status}'}). "
                                  "A failed check is not evidence that the job closed.")
    try:
        got = str(r1.json().get("id"))
    except (ValueError, AttributeError):
        got = None
    if got != sp.source_posting_id:
        step1["finding"] = f"unexpected body (id {got!r})"
        return done("unverified", f"The {sp.provider} posting endpoint answered 200 but did not return posting {sp.source_posting_id}.")
    step1["finding"] = "listed"

    # 2. The provider's own application destination must still identify this posting.
    r2 = client.get(sp.application_url, accept="text/html")
    step2: dict[str, Any] = {"step": "application link (provider's own)", **r2.summary()}
    out["checks"].append(step2)
    if r2.status == 200 and sp.source_posting_id in r2.final_url:
        step2["finding"] = "posting-specific page"
        return done("open", f"Posting {sp.source_posting_id} is listed on the official {sp.provider} board, and its "
                            "application link answers 200 at a URL that still identifies this posting.")
    if r2.status == 200:
        step2["finding"] = "redirected to a generic page"
        return done("unverified", f"The board lists the posting, but the application link redirected to {r2.final_url}, which "
                                  "does not identify this posting. A generic careers page answering 200 does not prove the "
                                  "opening accepts applications.")
    step2["finding"] = "error"
    return done("unverified", f"The board lists the posting, but the application link returned "
                              f"{r2.error or f'HTTP {r2.status}'}. Not treated as open or closed.")
