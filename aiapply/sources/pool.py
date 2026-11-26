"""Fetch every configured board (cached, concurrent, bounded) and build a ranked candidate pool. No model calls.

Fetching (``prefetch``)
    One listing request per board through the existing Greenhouse/Lever adapters, at most ``MAX_WORKERS`` at a
    time, each with the client's timeout. A timeout, 429, or 5xx is retried at most ``RETRIES`` times, waiting
    the provider's ``Retry-After`` (capped at ``MAX_WAIT_S``) or a short backoff. One failing board is reported
    and never discards the others. Listings are cached per board under ``<data root>/cache/boards/`` for
    ``CACHE_TTL_S``; ``refresh=True`` refetches. Identities are ``provider:board:id``; duplicates are dropped.

Ranking (``CandidatePool``)
    Postings whose location is clearly outside the U.S. are filtered out ("unknown" stays, labelled). The rest are
    scored by how many of the profile's own terms (role focus, record titles, skills) appear in the job title, and
    only postings with at least one match form the pool. This only decides what to show the Scout first; the
    Scout still judges fit from the full posting and the evidence. Batches take the best remaining candidates with
    at most ``PER_EMPLOYER`` from one employer per batch, then fill any free slots with the next best regardless of
    employer, so diversity is offered but never forced.
"""

from __future__ import annotations

import dataclasses
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.sources.adapters import FETCHERS, BoardFetch, SourcePosting
from aiapply.sources.location import us_eligibility

MAX_WORKERS = 6
RETRIES = 1
MAX_WAIT_S = 5.0
CACHE_TTL_S = 6 * 3600
BATCH_SIZE = 12
PER_EMPLOYER = 3
_STOP = {"and", "the", "for", "with", "of", "a", "an", "to", "in", "on", "at", "by", "or", "ii", "iii", "i", "iv", "sr",
         "jr", "senior", "junior", "lead", "staff", "principal", "associate", "assistant", "manager", "specialist", "head",
         "director", "vp", "intern", "remote", "hybrid", "team", "new", "us", "u", "s", "based", "level", "phase",
         "using", "use", "used", "from", "into", "about", "years", "year", "work", "role", "full", "time", "per", "via",
         "support", "program", "programs", "general", "group", "global", "safety", "services", "service", "business",
         "customer", "experience", "systems", "system", "tools", "power", "early", "career"}


def _now() -> float:
    return time.time()


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z][a-z0-9+#]*", (text or "").casefold()) if len(w) > 2 and w not in _STOP}


def stems(text: str) -> set[str]:
    """Crude 5-letter stems so "analytics"/"analyst" and "operations"/"operational" meet; ranking only."""
    return {w[:5] for w in words(text)}


def concise_location(location: str | None) -> tuple[str, int]:
    """("Multiple U.S. locations", n) for multi-location postings; otherwise the location itself."""
    loc = (location or "").strip()
    parts = [p.strip() for p in re.split(r";|\|", loc) if p.strip()]
    if len(parts) <= 1:
        return (loc or "Not stated"), 1
    us = [p for p in parts if us_eligibility(p) in ("us", "us_remote")]
    if len(us) == len(parts):
        return f"Multiple U.S. locations ({len(parts)})", len(parts)
    if us:
        return f"Multiple locations, {len(us)} in the U.S.", len(parts)
    return f"Multiple locations ({len(parts)})", len(parts)


# --- fetching with a cache -------------------------------------------------------------------------------

@dataclass
class BoardStatus:
    employer: str
    provider: str
    board: str
    ok: bool
    fetched_at: str | None
    from_cache: bool
    postings: int
    attempts: int
    error: str | None = None


def _to_json(sp: SourcePosting) -> dict[str, Any]:
    return dataclasses.asdict(sp)


def _from_json(d: dict[str, Any]) -> SourcePosting:
    return SourcePosting(**d)


def _fetch_once(cfg: dict[str, Any], client: Any) -> tuple[BoardFetch, int]:
    attempts = 0
    while True:
        attempts += 1
        fetch = FETCHERS[cfg["provider"]](client, cfg["board"], cfg["employer"])
        status = (fetch.request or {}).get("status")
        retryable = not fetch.ok and (status is None or status == 429 or (status or 0) >= 500)
        if fetch.ok or not retryable or attempts > RETRIES:
            return fetch, attempts
        wait = getattr(fetch, "retry_after", None) or (fetch.request or {}).get("retry_after") or 0.5 * attempts
        time.sleep(min(float(wait), MAX_WAIT_S))


def prefetch(registry: Any, cache_dir: Path | None, *, refresh: bool = False, ttl_s: float = CACHE_TTL_S,
             employers: list[str] | None = None) -> list[BoardStatus]:
    """Fill ``registry`` with every configured board's listing (from the cache when fresh). Never raises for a board."""
    names = employers or list(registry.by_name)

    def one(name: str) -> BoardStatus:
        cfg = registry.by_name[name]
        path = cache_dir / f"{cfg['provider']}-{cfg['board']}.json" if cache_dir else None
        if path is not None and path.exists() and not refresh:
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
                if _now() - d["fetched_ts"] < ttl_s:
                    fetch = BoardFetch(True, cfg["provider"], cfg["board"], name, d["request"],
                                       [_from_json(x) for x in d["postings"]])
                    registry.preload(name, fetch)
                    return BoardStatus(name, cfg["provider"], cfg["board"], True, d["fetched_at"], True,
                                       len(fetch.postings), 0)
            except (ValueError, KeyError, TypeError):
                pass  # a damaged cache file is refetched
        client = registry.client_for(name)
        if client is None:
            return BoardStatus(name, cfg["provider"], cfg["board"], False, None, False, 0, 0,
                               "network access is disabled for this run")
        fetch, attempts = _fetch_once(cfg, client)
        seen, unique = set(), []
        for p in fetch.postings:
            if p.identity not in seen:
                seen.add(p.identity)
                unique.append(p)
        fetch.postings = unique
        registry.preload(name, fetch)
        ts = _now()
        if fetch.ok and path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"fetched_ts": ts, "fetched_at": _iso(ts), "request": fetch.request,
                                       "postings": [_to_json(p) for p in unique]}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        return BoardStatus(name, cfg["provider"], cfg["board"], fetch.ok, _iso(ts) if fetch.ok else None, False,
                           len(unique), attempts, fetch.error)

    with ThreadPoolExecutor(MAX_WORKERS) as ex:
        return list(ex.map(one, names))


# --- ranking and batches ---------------------------------------------------------------------------------

ROLE_NOUNS = {"analyst", "engineer", "scientist", "programmer", "manager", "specialist", "associate", "coordinator",
              "technician", "developer", "designer", "representative", "executive", "accountant", "planner",
              "administrator", "consultant", "supervisor", "operator", "researcher", "statistician", "architect"}
_SENIOR = re.compile(r"\b(senior|sr\.?|lead|staff|manager)\b", re.IGNORECASE)
_ENTRY = re.compile(r"\b(intern|internship|early career|new grad|graduate program|apprentice)\b", re.IGNORECASE)
_VERY_SENIOR = re.compile(r"\b(principal|director|head|vp|vice president|chief)\b", re.IGNORECASE)


def _experience_years(profile: Any) -> int:
    years: list[int] = []
    end = datetime.now(timezone.utc).year
    for r in profile.records:
        if r.section != "work":
            continue
        found = [int(y) for y in re.findall(r"(?:19|20)\d\d", r.text)]
        if found:
            years.append(min(found))
    return max(0, end - min(years)) if years else 0


def profile_terms(profile: Any, role_focus: str = "") -> tuple[set[str], set[str], set[str], int]:
    """(core stems, supporting stems, role nouns held, years of experience). Core: the role focus and job titles
    held; supporting: skills and projects; role nouns: e.g. "analyst" from the candidate's own job titles."""
    core = stems(role_focus)
    support: set[str] = set()
    roles = {w for w in re.findall(r"[a-z]+", role_focus.lower()) if w in ROLE_NOUNS}
    for r in profile.records:
        if r.section == "work":
            title = r.title.split("—")[-1] if "—" in r.title else r.title
            core |= stems(title)
            roles |= {w for w in re.findall(r"[a-z]+", title.lower()) if w in ROLE_NOUNS}
        elif r.section in ("project", "certification", "skill"):
            support |= stems(r.title + " " + (r.text if r.section == "skill" else ""))
    return core, support - core, roles, _experience_years(profile)


def score_title(title: str, terms: tuple) -> tuple[int, list[str]]:
    """3 points per core stem in the title, 1 per supporting stem; 0 unless at least one core or two supporting hits.
    Then, from the profile itself (no employer or title lists): -3 for a senior/lead/manager title when the profile
    shows under six years of experience (-5 for director/principal/head titles), and -2 when the title's role noun
    (e.g. "engineer") is not one the candidate has held (e.g. "analyst"). Ranking only; the Scout decides fit."""
    core, support = terms[0], terms[1]
    roles, years = (terms[2], terms[3]) if len(terms) > 2 else (set(), 99)
    t = stems(title)
    c, s = sorted(t & core), sorted(t & support)
    if not c and len(s) < 2:
        return 0, []
    score = 3 * min(len(c), 2) + min(len(s), 2)  # two shared core terms already mean a strong title match
    if years >= 2 and _ENTRY.search(title):
        score -= 3  # internships and early-career programs do not fit an experienced profile
    if years < 6 and _VERY_SENIOR.search(title):
        score -= 5
    elif years < 6 and _SENIOR.search(title):
        score -= 3
    title_roles = {w for w in re.findall(r"[a-z]+", title.lower()) if w in ROLE_NOUNS}
    if roles and title_roles and not (title_roles & roles):
        score -= 2
    return max(score, 1), c + s


@dataclass
class Candidate:
    identity: str
    employer: str
    title: str
    location: str
    eligibility: str
    score: int
    matched: list[str]

    def summary(self) -> dict[str, Any]:
        loc, n = concise_location(self.location)
        out = {"posting_id": self.identity, "title": self.title, "employer": self.employer, "location": loc,
               "us_location_eligibility": self.eligibility, "title_terms_matching_profile": self.matched}
        if n > 1:
            out["locations_listed"] = n
        return out


@dataclass
class CandidatePool:
    candidates: list[Candidate]
    stats: dict[str, dict[str, int]]
    offered: list[str] = field(default_factory=list)
    batches: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def build(cls, registry: Any, profile: Any, role_focus: str, exclude: set[str] | None = None,
              priority: set[str] | None = None) -> "CandidatePool":
        terms = profile_terms(profile, role_focus)
        exclude = exclude or set()
        cands, stats = [], {}
        for name, fetch in registry.fetches.items():
            st = stats.setdefault(name, {"fetched": len(fetch.postings), "outside_us": 0, "us_or_unknown": 0,
                                         "title_match": 0, "already_assessed": 0})
            for sp in fetch.postings:
                el = us_eligibility(sp.location, sp.extra)
                if el == "non_us":
                    st["outside_us"] += 1
                    continue
                st["us_or_unknown"] += 1
                score, hit = score_title(sp.title, terms)
                if not score:
                    continue
                st["title_match"] += 1
                if sp.identity in exclude:
                    st["already_assessed"] += 1
                    continue
                cands.append(Candidate(sp.identity, name, sp.title, sp.location, el, score, hit))
        priority = priority or set()  # read in an earlier session but not yet decided: finish those first
        cands.sort(key=lambda c: (c.identity not in priority, -c.score, c.eligibility == "unknown", c.employer, c.title,
                                  c.identity))
        return cls(cands, stats)

    def remaining(self, decided: set[str] | None = None) -> list[Candidate]:
        decided = decided or set()
        return [c for c in self.candidates if c.identity not in self.offered and c.identity not in decided]

    def next_batch(self, size: int = BATCH_SIZE, per_employer: int = PER_EMPLOYER,
                   decided: set[str] | None = None) -> list[Candidate]:
        rest = self.remaining(decided)
        batch: list[Candidate] = []
        per: dict[str, int] = {}
        for c in rest:
            if len(batch) >= size:
                break
            if per.get(c.employer, 0) < per_employer:
                batch.append(c)
                per[c.employer] = per.get(c.employer, 0) + 1
        for c in rest:  # free slots: next best regardless of employer (diversity is offered, not forced)
            if len(batch) >= size:
                break
            if c not in batch:
                batch.append(c)
        self.offered += [c.identity for c in batch]
        return batch
