"""Greenhouse Job Board API and Lever Postings API adapters (public, read-only GET endpoints).

Documented endpoints, read 2026-11-16:
* Greenhouse (https://docs.greenhouse.io/job-board.html; "authentication is not required for any GET endpoints"):
  ``GET https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true`` and ``.../jobs/{id}``.
* Lever (https://github.com/lever/postings-api): ``GET https://api.lever.co/v0/postings/{site}?mode=json``
  and ``.../postings/{site}/{id}``. Only published postings are visible.

Adapters fetch and normalize facts. They never judge fit or choose what to read.
Identity is ``provider:board:source_posting_id``, so a renamed title or a tracking
parameter in a URL never turns an existing opening into a new one, while two
openings with the same title but different IDs stay distinct. The provider's own
application link is kept as given.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from aiapply.sources.http import HttpClient, HttpResponse

MAX_DESCRIPTION_CHARS = 15_000
GREENHOUSE_API = "https://boards-api.greenhouse.io/v1/boards"
LEVER_API = "https://api.lever.co/v0/postings"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def html_to_text(raw: str) -> str:
    text = html.unescape(html.unescape(raw or ""))  # Greenhouse content is entity-escaped HTML
    text = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", text)
    text = re.sub(r"(?i)<\s*li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"[ \t ]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


@dataclass(frozen=True)
class SourcePosting:
    provider: str  # greenhouse | lever
    board: str
    source_posting_id: str
    employer: str
    title: str
    location: str
    description: str
    posting_url: str
    application_url: str
    retrieved_at: str
    simulated: bool = False
    extra: dict[str, Any] = field(default_factory=dict, compare=False)

    @property
    def identity(self) -> str:
        return f"{self.provider}:{self.board}:{self.source_posting_id}"

    def source_block(self) -> dict[str, Any]:
        return {"identity": self.identity, "provider": self.provider, "board": self.board,
                "source_posting_id": self.source_posting_id, "employer": self.employer,
                "posting_url": self.posting_url, "application_url": self.application_url,
                "retrieved_at": self.retrieved_at,
                "retrieval": "SIMULATED fixture response" if self.simulated else "LIVE provider response"}


@dataclass
class BoardFetch:
    ok: bool
    provider: str
    board: str
    employer: str
    request: dict[str, Any]
    postings: list[SourcePosting] = field(default_factory=list)
    error: str | None = None


def _truncate(text: str) -> str:
    return text if len(text) <= MAX_DESCRIPTION_CHARS else text[:MAX_DESCRIPTION_CHARS] + "\n[description truncated by AI Apply]"


def greenhouse_list_url(board: str, content: bool = False) -> str:
    # Without content=true: descriptions are fetched per posting when the Scout reads one (INC-006: a large board's
    # listing with content exceeded the response-size cap). With content=true (retrieval-2026-12-01) the listing is
    # read once under its own larger cap only to compute each posting's retrieval terms; the text itself is not kept.
    return f"{GREENHOUSE_API}/{board}/jobs" + ("?content=true" if content else "")


LIST_CONTENT_MAX_BYTES = 64_000_000  # measured 2026-12-01: Anduril 47 MB of JSON (2,604 postings), Databricks 9.7 MB
LIST_CONTENT_TIMEOUT_S = 60.0
# One listing with descriptions is downloaded and parsed at a time (the other boards' plain work continues), so the
# extra memory is bounded by the largest single board on the 1 GB deployment machine.
import threading as _threading
_CONTENT_LOCK = _threading.Lock()


def greenhouse_job_url(board: str, posting_id: str) -> str:
    return f"{GREENHOUSE_API}/{board}/jobs/{posting_id}"


def lever_list_url(board: str) -> str:
    return f"{LEVER_API}/{board}?mode=json"


def lever_job_url(board: str, posting_id: str) -> str:
    return f"{LEVER_API}/{board}/{posting_id}"


def _fail(provider: str, board: str, employer: str, resp: HttpResponse, why: str) -> BoardFetch:
    return BoardFetch(False, provider, board, employer, resp.summary(), error=why)


def _content_listing(client: HttpClient, board: str) -> list[dict[str, Any]] | None:
    """The board listing with descriptions, or None (then the plain listing is used and retrieval falls back to
    titles for this board). A fixture client answers only when it has that route."""
    url = greenhouse_list_url(board, content=True)
    if getattr(client, "simulated", False) and url not in (getattr(client, "routes", None) or {}):
        return None
    with _CONTENT_LOCK:
        old = getattr(client, "timeout", None)
        try:
            if old is not None:
                client.timeout = max(old, LIST_CONTENT_TIMEOUT_S)
            resp = client.get(url, max_bytes=LIST_CONTENT_MAX_BYTES)
        except TypeError:  # a client without the larger-cap parameter
            return None
        finally:
            if old is not None:
                client.timeout = old
        if resp.status != 200 or resp.error:
            return None
        try:
            return resp.json()["jobs"]
        except (ValueError, KeyError, TypeError):
            return None


def fetch_greenhouse(client: HttpClient, board: str, employer: str) -> BoardFetch:
    from aiapply.sources.retrieval import RETRIEVAL_VERSION, listing_facts, term_counts
    jobs = _content_listing(client, board)
    keep_text = jobs is None  # a plain listing's own content (if any) stays the description, as before
    if jobs is None:
        resp = client.get(greenhouse_list_url(board))
        if resp.status != 200 or resp.error:
            return _fail("greenhouse", board, employer, resp, resp.error or f"HTTP {resp.status}")
        try:
            jobs = resp.json()["jobs"]
        except (ValueError, KeyError, TypeError) as exc:
            return _fail("greenhouse", board, employer, resp, f"unexpected response shape: {exc}")
        request = resp.summary()
    else:
        request = {"url": greenhouse_list_url(board, content=True), "status": 200, "final_url": None, "redirects": [],
                   "error": None, "postings": len(jobs), "note": "listing with descriptions; text used for retrieval "
                                                                 "terms only, then discarded"}
    at = _now()
    postings = []
    for j in jobs:
        if j.get("id") is None:
            continue
        title = j.get("title", "").strip()
        has_text = bool(j.get("content"))
        extra = {"updated_at": j.get("updated_at"), "internal_job_id": j.get("internal_job_id"),
                 "description_loaded": keep_text and has_text}
        if has_text:  # cached representation for ranking; the description itself is fetched when the Scout reads it
            body = html_to_text(j["content"])
            extra.update(retrieval_terms=term_counts(title, body), retrieval_text_loaded=True,
                         retrieval_version=RETRIEVAL_VERSION, listing_facts=listing_facts(body))
        postings.append(SourcePosting(
            provider="greenhouse", board=board, source_posting_id=str(j["id"]), employer=employer, title=title,
            location=(j.get("location") or {}).get("name", "") or "",
            description=_truncate(html_to_text(j["content"])) if keep_text and has_text else "",
            posting_url=j.get("absolute_url", ""), application_url=j.get("absolute_url", ""),
            retrieved_at=at, simulated=client.simulated, extra=extra))
    return BoardFetch(True, "greenhouse", board, employer, request, postings)


LEVER_PAGE = 100
LEVER_MAX_PAGES = 30


def _lever_pages(client: HttpClient, board: str) -> tuple[list | None, HttpResponse, str | None]:
    """Documented ``skip``/``limit`` paging, used only when the whole listing exceeds the response-size cap."""
    items: list = []
    resp = None
    for page in range(LEVER_MAX_PAGES):
        resp = client.get(f"{LEVER_API}/{board}?mode=json&skip={page * LEVER_PAGE}&limit={LEVER_PAGE}")
        if resp.status != 200 or resp.error:
            return None, resp, resp.error or f"HTTP {resp.status}"
        try:
            chunk = resp.json()
        except ValueError as exc:
            return None, resp, f"unexpected response shape: {exc}"
        if not isinstance(chunk, list):
            return None, resp, "unexpected response shape: expected a JSON list"
        items += chunk
        if len(chunk) < LEVER_PAGE:
            return items, resp, None
    return items, resp, None  # capped at LEVER_MAX_PAGES pages


def fetch_lever(client: HttpClient, board: str, employer: str) -> BoardFetch:
    resp = client.get(lever_list_url(board))
    items = None
    if resp.status == 200 and resp.error and "larger than" in resp.error:
        items, resp, err = _lever_pages(client, board)  # INC-006 pattern: never parse a truncated body
        if items is None:
            return _fail("lever", board, employer, resp, err)
    elif resp.status != 200 or resp.error:
        return _fail("lever", board, employer, resp, resp.error or f"HTTP {resp.status}")
    try:
        if items is None:
            items = resp.json()
        if not isinstance(items, list):
            raise TypeError("expected a JSON list")
    except (ValueError, TypeError) as exc:
        return _fail("lever", board, employer, resp, f"unexpected response shape: {exc}")
    at = _now()
    postings = []
    for p in items:
        if not p.get("id"):
            continue
        parts = [p.get("descriptionPlain") or html_to_text(p.get("description", ""))]
        for lst in p.get("lists") or []:
            parts.append(f"{lst.get('text', '')}\n{html_to_text(lst.get('content', ''))}")
        parts.append(p.get("additionalPlain") or "")
        postings.append(SourcePosting(
            provider="lever", board=board, source_posting_id=p["id"], employer=employer,
            title=(p.get("text") or "").strip(), location=(p.get("categories") or {}).get("location", "") or "",
            description=_truncate("\n\n".join(x.strip() for x in parts if x and x.strip())),
            posting_url=p.get("hostedUrl", ""), application_url=p.get("applyUrl", "") or p.get("hostedUrl", ""),
            retrieved_at=at, simulated=client.simulated,
            extra={"workplaceType": p.get("workplaceType"), "commitment": (p.get("categories") or {}).get("commitment"),
                   "country": p.get("country"), "description_loaded": True},
        ))
    return BoardFetch(True, "lever", board, employer, resp.summary(), postings)


FETCHERS = {"greenhouse": fetch_greenhouse, "lever": fetch_lever}


def fetch_greenhouse_detail(client: HttpClient, sp: SourcePosting) -> tuple[SourcePosting | None, dict[str, Any], str | None]:
    """Fetch one Greenhouse posting's description from the posting-specific endpoint."""
    import dataclasses

    resp = client.get(greenhouse_job_url(sp.board, sp.source_posting_id))
    if resp.status != 200 or resp.error:
        return None, resp.summary(), resp.error or f"HTTP {resp.status}"
    try:
        j = resp.json()
    except ValueError as exc:
        return None, resp.summary(), f"unexpected response shape: {exc}"
    if str(j.get("id")) != sp.source_posting_id:
        return None, resp.summary(), "posting endpoint returned a different posting"
    return dataclasses.replace(sp, description=_truncate(html_to_text(j.get("content", ""))),
                               extra={**sp.extra, "description_loaded": True}), resp.summary(), None


def to_posting(sp: SourcePosting):
    """The runtime Posting the agents read. ``posting_id`` is the stable identity."""
    from aiapply.postings import Posting

    return Posting(
        posting_id=sp.identity, title=sp.title, employer=sp.employer, location=sp.location,
        employment_type=str(sp.extra.get("commitment") or ""), posted_date=str(sp.extra.get("updated_at") or ""),
        source=f"{sp.provider} job board ({'SIMULATED fixture' if sp.simulated else 'LIVE'})", text=sp.description,
    )
