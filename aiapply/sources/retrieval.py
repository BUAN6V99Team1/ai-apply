"""Text retrieval over cached postings: BM25 of each posting's requirements and duties against the whole profile
(retrieval-2026-12-01).

What it decides: only how promising a listing looks for READING, by the overlap between the posting's own requirement
and duty lines and the candidate's whole record (every role, skill, project and degree, not only the latest title).
It never decides qualification: the Scout reads the posting and records every decision. A missing word lowers a
score; it never removes a listing that the title ranking already keeps.

Why BM25 alone (measured in docs/review/fit_retrieval_recheck_2026-12-01.md, section 5): it needs no model download, no new
dependency and a few seconds of CPU per cache refresh, so it runs on the small deployment machine; a BGE-style
embedding model (fastembed + onnxruntime, about 130 MB with the model, minutes of CPU for ~10,000 postings on a shared
core) was considered and not added. LSA was not needed.

Representations are cached: each posting's excerpt and term counts are computed once when its board is downloaded
(``annotate``) and stored in the board cache; the profile query is cached by profile version.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import Any

RETRIEVAL_VERSION = "retrieval-2026-12-01"
EXCERPT_CHARS = 3000
K1, B = 1.2, 0.75
# Words that say nothing about the kind of work (they appear in almost every posting or profile line).
STOP = set("""a an and are as at be been being but by can could do does for from has have having he her his i if in
into is it its may me more most must my no not of on or our out over per she so such than that the their them then
there these they this those to too under up us was we were what when where which while who will with within without
would you your yours about across after all also any around based both each etc every few including like many much
new other own same some via well able ability strong excellent good great preferred required requirement requirements
built build compared documented how why created developed develop managed manage helped see show kept added called
plus bonus nice desired minimum least year years experience experienced work working worked job role roles position
team teams company candidate candidates skill skills knowledge understanding proven track record familiarity
familiar demonstrated using use used help support including e g eg ie i e related relevant similar equivalent field
fields level levels day days time full part ideal ideally qualification qualifications responsibilities
responsibility opportunity opportunities environment environments etc""".split())

_SECTION_WEIGHT = {"role_title": 3.0, "skills": 2.0, "education_title": 2.0, "certifications": 2.0, "projects": 1.5,
                   "role_text": 1.0, "education_text": 0.5}


def tokens(text: str) -> list[str]:
    from aiapply.sources.pool import norm_tokens
    return [t for t in norm_tokens(text or "") if len(t) > 1 and t not in STOP and not t.isdigit()]


def excerpt(title: str, text: str) -> str:
    """The posting's requirement and duty lines (the parts that describe the work and the person), capped; the
    opening of the text when no such section is recognised."""
    from aiapply.scout.requirements import posting_items
    body = text or ""
    try:
        lines = [line for _kind, _heading, line in posting_items(body) if line]
    except Exception:  # an unusual layout never breaks retrieval; fall back to the text itself
        lines = []
    joined = " \n".join(lines) if lines else body
    return (title + "\n" + joined)[:EXCERPT_CHARS]


def term_counts(title: str, text: str) -> str:
    """Compact cached representation: 'term:count term:count ...' (title words count three times)."""
    c = Counter(tokens(excerpt(title, text)))
    for t in tokens(title):
        c[t] += 2
    return " ".join(f"{t}:{n}" for t, n in sorted(c.items()))


def parse_counts(s: str) -> dict[str, int]:
    out = {}
    for part in (s or "").split():
        t, _, n = part.rpartition(":")
        if t and n.isdigit():
            out[t] = int(n)
    return out


def annotate(sp: Any, text: str | None = None) -> Any:
    """Store the posting's term counts in ``sp.extra`` (computed once per download; ``text`` is the full posting
    text when the listing carried it). Returns the same object (``extra`` is mutable)."""
    if sp.extra.get("retrieval_terms") is None:
        body = text if text is not None else (sp.description or "")
        sp.extra["retrieval_terms"] = term_counts(sp.title, body)
        sp.extra["listing_facts"] = listing_facts(body)
        sp.extra["retrieval_text_loaded"] = bool(text or sp.description)
        sp.extra["retrieval_version"] = RETRIEVAL_VERSION
    return sp


_META_LINE = re.compile(r"^\s*-?\s*(?:location|dates?|employer|company)\s*:", re.I)


# an institution line ("University of Texas at Dallas; expected 2026; GPA 4.0") names a place, not the work
_INSTITUTION = re.compile(r"\b(?:university|college|institute|academy|school)\b", re.I)


def _body(text: str) -> str:
    """A record's lines without its heading, location/date lines and institution lines (employer, school and city
    names are not the work)."""
    return "\n".join(ln for ln in (text or "").splitlines() if not ln.lstrip().startswith("#")
                     and not _META_LINE.match(ln) and not _INSTITUTION.search(ln))


def _sections(profile: Any) -> list[tuple[str, str]]:
    from aiapply.sources.pool import role_title
    out: list[tuple[str, str]] = []
    for rec in getattr(profile, "records", None) or []:
        section = (getattr(rec, "section", "") or "").lower()
        title = (getattr(rec, "title", "") or "").lstrip("#").strip()
        text = _body(getattr(rec, "text", "") or "")
        if section.startswith("experience") or section in ("work", "employment", "jobs"):
            out += [("role_title", role_title(rec) or title), ("role_text", text)]
        elif section.startswith("educ"):
            out += [("education_title", title), ("education_text", text)]
        elif section.startswith("skill"):
            out.append(("skills", text))
        elif section.startswith("cert"):
            out.append(("certifications", text))
        elif section.startswith("proj"):
            out.append(("projects", title + "\n" + text))
        else:
            out.append(("role_text", title + "\n" + text))
    return out


@lru_cache(maxsize=64)
def _query_cached(version: str, sections: tuple[tuple[str, str], ...]) -> tuple[tuple[str, float], ...]:
    w: Counter = Counter()
    for kind, text in sections:
        for t in tokens(text):
            w[t] += _SECTION_WEIGHT.get(kind, 1.0)
    return tuple((t, 1.0 + math.log(v)) for t, v in w.items() if v > 0)  # dampened: many mentions, modest gain


def profile_query(profile: Any) -> dict[str, float]:
    """Term weights from the whole profile (roles, skills, projects, degrees, certifications), cached by version."""
    return dict(_query_cached(getattr(profile, "version", ""), tuple(_sections(profile))))


def bm25(docs: dict[str, dict[str, int]], query: dict[str, float]) -> dict[str, float]:
    """BM25 of each document against the weighted query, scaled to 0..1 by the best document (0 when none matches)."""
    n = len(docs)
    if not n:
        return {}
    df: Counter = Counter()
    for counts in docs.values():
        df.update(counts.keys())
    lengths = {k: sum(v.values()) for k, v in docs.items()}
    avg = (sum(lengths.values()) / n) or 1.0
    idf = {t: math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) for t in query if df.get(t)}
    raw = {}
    for k, counts in docs.items():
        norm = K1 * (1 - B + B * lengths[k] / avg)
        s = 0.0
        for t, i in idf.items():
            f = counts.get(t)
            if f:
                s += query[t] * i * f * (K1 + 1) / (f + norm)
        raw[k] = s
    top = max(raw.values()) or 1.0
    return {k: v / top for k, v in raw.items()}


def matched_terms(counts: dict[str, int], query: dict[str, float], n: int = 6) -> list[str]:
    """The profile terms a posting shares, strongest first (shown as why_ranked; not an assessment)."""
    shared = [(query[t] * min(c, 3), t) for t, c in counts.items() if t in query]
    return [t for _w, t in sorted(shared, reverse=True)[:n]]


_CLEARANCE = re.compile(r"\b(?:security clearance|clearance|ts/sci|top secret|secret clearance)\b", re.I)
_CITIZEN = re.compile(r"\b(?:u\.?s\.? citizen\w*|u\.?s\.? persons?\b|itar\b|export[- ]control\w*)", re.I)
_YEARS_ASKED = re.compile(r"\b(\d{1,2})\s*\+?\s*(?:(?:-|–|to)\s*\d{1,2}\s*\+?\s*)?years?\b", re.I)


def listing_facts(text: str) -> dict[str, Any]:
    """Facts the posting's own requirement lines state, for the listing row (never a decision): a clearance or
    citizenship/export-control condition, and the most years any required line asks. Live 2026-12-01: 6 of 10 decisions
    in one search were defense roles read in full and then paused on a clearance question."""
    from aiapply.scout.requirements import posting_items
    try:
        req = [line for kind, _h, line in posting_items(text or "") if kind == "required"]
    except Exception:
        req = []
    out: dict[str, Any] = {}
    hay = " \n".join(req) or ""
    if _CLEARANCE.search(hay):
        out["clearance"] = True
    if _CITIZEN.search(hay):
        out["citizenship_or_export_control"] = True
    yrs = [int(m.group(1)) for line in req for m in _YEARS_ASKED.finditer(line) if 0 < int(m.group(1)) <= 25]
    if yrs:
        out["years_asked"] = max(yrs)
    return out


def facts_line(facts: dict[str, Any] | None) -> list[str]:
    f = facts or {}
    out = []
    if f.get("clearance"):
        out.append("a required line mentions a security clearance")
    if f.get("citizenship_or_export_control"):
        out.append("a required line mentions U.S. citizenship, U.S.-person status or export control")
    if f.get("years_asked"):
        out.append(f"required lines ask up to {f['years_asked']} years")
    return out
