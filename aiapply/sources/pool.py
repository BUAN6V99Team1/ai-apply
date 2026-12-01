"""Fetch every configured board (cached, concurrent, bounded) and build a ranked candidate pool. No model calls.

Fetching (``prefetch``)
    One listing request per board through the existing Greenhouse/Lever adapters, at most ``MAX_WORKERS`` at a
    time, each with the client's timeout. A timeout, 429, or 5xx is retried at most ``RETRIES`` times, waiting
    the provider's ``Retry-After`` (capped at ``MAX_WAIT_S``) or a short backoff. One failing board is reported
    and never discards the others. Listings are cached per board under ``<data root>/cache/boards/`` for
    ``CACHE_TTL_S``; ``refresh=True`` refetches. Identities are ``provider:board:id``; duplicates are dropped.

Ranking (``CandidatePool``, ranking-2026-11-28; details in the ranking section below)
    Postings whose location is clearly outside the U.S. are filtered out ("unknown" stays, labelled). The rest are
    scored from the candidate's own role titles, a small occupation vocabulary, role fit and seniority, with every
    component returned. This only decides what to show the Scout first; the Scout still judges fit from the full
    posting and the evidence. Batches take the best remaining rows with at most ``PER_EMPLOYER`` rows from one
    employer per batch, then fill any free slots by rank, so diversity is offered but never forced.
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
SCREEN_BATCH_SIZE = 40   # listing screening: compact rows, one model verdict each
SCREEN_PER_EMPLOYER = 6  # at most 15% of one screening batch from one employer (then filled by rank)
SCORE_BAND = 2.0         # listings within one band are interleaved across employers and occupations
OCCUPATION_SHARE = 0.25  # at most 25% of a screening batch from one occupation group (then filled by rank)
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
                from aiapply.sources.retrieval import RETRIEVAL_VERSION
                # a copy saved before retrieval terms existed (or by an older version) is downloaded again
                if _now() - d["fetched_ts"] < ttl_s and d.get("retrieval_version") == RETRIEVAL_VERSION:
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
        from aiapply.sources.retrieval import annotate
        seen, unique = set(), []
        for p in fetch.postings:
            if p.identity not in seen:
                seen.add(p.identity)
                unique.append(annotate(p))  # retrieval terms computed once per download (kept in the cache)
        fetch.postings = unique
        registry.preload(name, fetch)
        ts = _now()
        if fetch.ok and path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            from aiapply.sources.retrieval import RETRIEVAL_VERSION
            tmp.write_text(json.dumps({"fetched_ts": ts, "fetched_at": _iso(ts), "request": fetch.request,
                                       "retrieval_version": RETRIEVAL_VERSION,
                                       "postings": [_to_json(p) for p in unique]}, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        return BoardStatus(name, cfg["provider"], cfg["board"], fetch.ok, _iso(ts) if fetch.ok else None, False,
                           len(unique), attempts, fetch.error)

    with ThreadPoolExecutor(MAX_WORKERS) as ex:
        return list(ex.map(one, names))


# --- ranking and batches (ranking-2026-11-28) -------------------------------------------------------------------
#
# What this decides: only the ORDER in which listings are offered to the Scout (and which listings enter the pool at
# all). It never decides qualification; the Scout reads the full posting and records the disposition. Every score
# component is returned so a ranking can be inspected.
#
# 1. Occupation signals come from the candidate's own ROLE TITLES (the role part only: employer names, cities, dates and
#    month names are never terms) and from the vocabulary below. Role titles are found in the record title by role
#    noun, whatever the separator ("Role | Employer, City | dates", "Employer — Role", "Role at Employer"), or in the
#    record's first lines when the heading names only the employer ("Logistics Coordinator, March 2022 – Present").
#    Internships, part-time and seasonal jobs do not set the candidate's occupation or level.
# 2. Matching is by whole words and phrases after a documented normalization: lower case, "&" -> "and", a few British
#    spellings (centre -> center, fulfilment -> fulfillment, labour -> labor, organisation -> organization), and
#    plural "s"/"ies" removed (not "ss", "us", "is", "ics"). "Control" never matches "Contract"; "County" never
#    matches "Country".
# 3. OCCUPATION_VOCABULARY groups related phrases (warehouse / distribution center / fulfillment ...). A group is a
#    *strong* signal when it appears in the candidate's role titles or role focus, *weak* when it appears only in
#    skills, projects or certifications. Retrieval signals only, never proof of qualification.
# 4. Role fit: a listing whose role noun the candidate has held scores higher; a technical or unrelated role noun
#    the candidate has never held (engineer, scientist, recruiter, counsel ...) is pushed down. Seniority compares
#    the listing's level with the highest level held (manager experience keeps "manager" listings relevant).
# 5. Ties: equal scores are interleaved across employers (employer order and order within an employer come from a
#    fixed hash, never from the alphabet), and listings not yet offered in an earlier session come first within a
#    tie. Employer diversity therefore never outranks a higher score.

RANKING_VERSION = "ranking-2026-12-01"
# ranking-2026-12-01 (retrieval): each listing's requirement and duty text is compared with the whole profile (BM25,
# aiapply/sources/retrieval.py). Text relevance above TEXT_FLOOR adds up to TEXT_POINTS and lets a listing whose title
# names no profile term enter the pool; every role, level, internship and domain rule below still applies to it.
TEXT_FLOOR = 0.45
TEXT_POINTS = 1.5  # with a title signal: a tie-breaker within the title's band (measured: larger weights pushed
#                    held IT roles down behind data-science-heavy text for a data-science-heavy profile)
TEXT_ONLY_POINTS = 4.0  # no title signal: admitted on the posting text alone, below strong title matches

_SPELLING = {"centre": "center", "centres": "centers", "fulfilment": "fulfillment", "labour": "labor",
             "organisation": "organization", "programme": "program", "catalogue": "catalog", "analyse": "analyze",
             "modelling": "modeling", "optimisation": "optimization"}

OCCUPATION_VOCABULARY: dict[str, tuple[str, ...]] = {
    "warehouse / distribution": ("warehouse", "warehousing", "distribution center", "distribution", "fulfillment",
                                 "fulfillment center", "cross dock", "crossdock", "outbound", "inbound", "shipping",
                                 "receiving", "dock", "yard"),
    "inventory / materials": ("inventory", "inventory control", "cycle count", "material management", "materials",
                              "material", "stock control"),
    "transportation / logistics": ("transportation", "logistics", "freight", "carrier", "linehaul", "dispatch",
                                   "parcel", "shipment"),
    "supply chain / planning": ("supply chain", "s and op", "demand planning", "capacity planning", "labor planning",
                                "workforce planning", "production planning", "labor standard", "material planner",
                                "production planner", "supply planner", "demand planner", "master scheduler"),
    "operations analysis": ("operation analyst", "operation analytics", "business operation", "strategy and operation",
                            "operation research", "planning analyst"),
    "data analysis": ("data analyst", "analytics", "business intelligence", "bi", "reporting", "business analyst",
                      "analytics engineer", "data analytics"),
    "continuous improvement": ("continuous improvement", "lean", "six sigma", "operational excellence",
                               "process improvement", "industrial engineer", "industrial engineering",
                               "process engineer"),
    "manufacturing / production": ("manufacturing", "production", "plant"),
    "data science / machine learning": ("data scientist", "data science", "machine learning", "ml engineer",
                                        "applied scientist", "statistician", "quantitative analyst", "ai engineer",
                                        "artificial intelligence", "decision scientist"),
    "it / business systems": ("it", "information technology", "system administrator", "systems administrator",
                              "sysadmin", "help desk", "service desk", "desktop support", "business system",
                              "systems analyst", "system analyst", "erp", "plm", "mes", "microsoft 365", "m365",
                              "endpoint", "identity and access", "network administrator", "enterprise application"),
    "mechanical engineering": ("mechanical engineer", "mechanical engineering", "mechanical design", "hvac",
                               "mechanical"),
    "quality / reliability": ("quality engineer", "quality engineering", "supplier quality", "quality assurance",
                              "reliability engineer", "reliability", "quality"),
    "clinical programming": ("statistical programmer", "sas", "clinical programming", "biostatistic", "cdisc", "sdtm",
                             "adam"),
}
# Domain groups name an occupation's field and count fully; function groups ("operations analysis", "data analysis")
# describe kinds of work found in many fields and count less, so "Operations Analyst" alone never outranks a domain match.
_FUNCTION_GROUPS = {"operations analysis", "data analysis"}
# Occupations next to one the candidate has held (ranking-2026-11-29): a production engineer is a plausible reader of
# quality, industrial/process and planning roles; a data scientist of data-analysis roles; an IT administrator of
# business-systems roles. A listing in an adjacent group scores between a held occupation and a skills-only signal.
ADJACENT_GROUPS: dict[str, set[str]] = {
    "data science / machine learning": {"data analysis", "operations analysis"},
    "manufacturing / production": {"quality / reliability", "continuous improvement", "supply chain / planning",
                                   "operations analysis"},
    "mechanical engineering": {"manufacturing / production", "quality / reliability"},
    "it / business systems": {"data analysis"},
    "warehouse / distribution": {"inventory / materials", "transportation / logistics"},
}
# Functional fields outside the candidate's roles. A title naming one of them is usually a different job that shares
# a generic or occupation word ("Sales Operations Analyst", "Supply Chain Security Analyst", "Recruiting Manager,
# Warehousing"), so it moves down a little (-2), never out. A field word in the candidate's own role titles is exempt.
_OTHER_DOMAINS = ("sale", "sales", "finance", "financial", "legal", "security", "marketing", "revenue", "people", "hr",
                  "recruiting", "product", "software", "account", "contract", "government", "site reliability", "brand",
                  "creative", "design", "research", "clinical", "medical", "pricing", "tax", "audit", "communications",
                  "procurement", "sourcing", "purchasing", "erp", "engineering", "mission")
# role nouns, by family and level (level: 0 intern ... 7 executive)
ROLE_LEVELS = {"intern": 0, "associate": 1, "specialist": 1, "coordinator": 1, "assistant": 1, "clerk": 1,
               "handler": 1, "driver": 1, "operator": 1, "trainer": 1, "representative": 1, "administrator": 1,
               "analyst": 2, "planner": 2, "scheduler": 2, "engineer": 2, "scientist": 2, "programmer": 2,
               "developer": 2, "designer": 2, "technician": 1, "inspector": 1, "recruiter": 2, "consultant": 2,
               "accountant": 2, "counsel": 3, "attorney": 3, "nurse": 2, "statistician": 2, "architect": 3,
               "lead": 3, "leader": 3, "supervisor": 3, "foreman": 3, "manager": 4, "gm": 4, "superintendent": 4,
               "director": 6, "head": 6, "vp": 7, "chief": 7, "president": 7}
ROLE_NOUNS = set(ROLE_LEVELS)
_FAMILY = {**{n: "management" for n in ("lead", "leader", "supervisor", "foreman", "manager", "gm", "superintendent",
                                       "director", "head", "vp", "chief", "president")},
           **{n: "analysis" for n in ("analyst", "planner", "scheduler", "statistician")},
           **{n: "support" for n in ("associate", "specialist", "coordinator", "assistant", "clerk", "administrator",
                                     "handler", "driver", "operator", "trainer", "intern")},
           **{n: "technical" for n in ("engineer", "scientist", "programmer", "developer", "designer", "technician",
                                       "architect", "inspector")},
           **{n: "other" for n in ("recruiter", "representative", "consultant", "accountant", "counsel", "attorney",
                                   "nurse")}}
_ENTRY = re.compile(r"\b(intern|internship|co-?op|early career|new grad|graduates?|graduate program|apprentice|"
                    r"20\d\d grads?)\b", re.IGNORECASE)
_MINOR_ROLE = re.compile(r"\b(intern|internship|co-?op|part[- ]time|seasonal|summer|student|volunteer)\b", re.IGNORECASE)
_HOURLY = re.compile(r"\b(part[- ]time|seasonal|weekend shift|1st shift|2nd shift|3rd shift)\b", re.IGNORECASE)
_SENIOR_MOD = re.compile(r"\b(senior|sr\.?)\b", re.IGNORECASE)
_SENIOR_TITLE = re.compile(r"\b(senior|sr\.?|staff|lead|principal)\b", re.IGNORECASE)
SENIOR_TITLE_MIN_YEARS = 3
STAFF_TITLE_MIN_YEARS = 8  # staff / principal titles usually ask for about 8+ years in that occupation
_STAFF_TITLE = re.compile(r"\b(staff|principal)\b", re.IGNORECASE)
_SEGMENT = re.compile(r"\s*(?:\||—|–|\s-\s|,|;|\(|\)|\bat\b)\s*", re.IGNORECASE)
_SKILL_WORDS = ("sql", "python", "tableau", "power bi", "excel", "sas", "r", "wms", "sap", "netsuite")


def _singular(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is", "ics")):
        return w[:-1]
    return w


def norm_tokens(text: str) -> list[str]:
    """Whole words after the documented normalization (see the section comment)."""
    t = (text or "").casefold().replace("&", " and ").replace("’", "'")
    return [_singular(_SPELLING.get(w, w)) for w in re.findall(r"[a-z][a-z0-9+#]*", t)]


def _phrase_in(phrase: tuple[str, ...], tokens: list[str]) -> bool:
    n = len(phrase)
    return any(tuple(tokens[i:i + n]) == phrase for i in range(len(tokens) - n + 1))


_VOCAB = {g: [tuple(norm_tokens(p)) for p in ps] for g, ps in OCCUPATION_VOCABULARY.items()}


def occupation_groups(text: str) -> list[str]:
    toks = norm_tokens(text)
    return [g for g, phrases in _VOCAB.items() if any(_phrase_in(p, toks) for p in phrases)]


def _role_nouns(tokens: list[str]) -> list[str]:
    return [w for w in tokens if w in ROLE_NOUNS]


def role_title(record: Any) -> str | None:
    """The role part of a work record: a structured ``role`` field if the record has one, else the title segment
    holding a role noun, else the first short body line holding one. None when no role can be found."""
    structured = getattr(record, "role", None)
    if structured:
        return str(structured).strip()
    for seg in _SEGMENT.split(record.title or ""):
        if seg and _role_nouns(norm_tokens(seg)):
            return seg.strip()
    for line in [l for l in (record.text or "").splitlines() if l.strip()][1:4]:
        line = re.sub(r"^[-*•]\s+|\*\*[^*]+:\*\*\s*", "", line.strip())
        first = _SEGMENT.split(line)[0] if line else ""
        if first and len(first) <= 60 and _role_nouns(norm_tokens(first)):
            return first.strip()
    return None


def _level(tokens: list[str]) -> float | None:
    nouns = _role_nouns(tokens)
    if not nouns:
        return None
    # the head noun is the highest-level one; "associate manager" is a junior manager, "sr associate" a senior associate
    head = max(nouns, key=lambda n: ROLE_LEVELS[n])
    lv = float(ROLE_LEVELS[head])
    if head != "associate" and "associate" in tokens and tokens.index("associate") < tokens.index(head):
        lv -= 0.5
    if _SENIOR_MOD.search(" ".join(tokens)) or "staff" in tokens or "principal" in tokens:
        lv += 0.5 if head in ("manager", "associate", "analyst", "specialist") else 1.0
    return lv


@dataclass
class ProfileSignals:
    roles: list[str]                       # role titles held (not internships / part-time)
    held_phrases: list[tuple[str, ...]]    # normalized role phrases, e.g. ("inventory","control","supervisor")
    held_pairs: list[tuple[str, ...]]      # their last two words, e.g. ("control","supervisor")
    held_nouns: set[str]
    held_families: set[str]
    strong: set[str]                       # occupation groups from role titles and role focus
    weak: set[str]                         # from skills, projects, certifications only
    level: float
    years: int
    skills: set[str]
    noun_years: dict[str, int] = field(default_factory=dict)  # role noun -> years spent in roles with that noun
    group_years: dict[str, int] = field(default_factory=dict)  # occupation group -> years in roles of that group
    adjacent: set[str] = field(default_factory=set)            # groups next to a held occupation (not held)

    @classmethod
    def build(cls, profile: Any, role_focus: str = "") -> "ProfileSignals":
        roles, minor_years, years = [], [], []
        noun_years: dict[str, int] = {}
        group_years: dict[str, int] = {}
        now_year = datetime.now(timezone.utc).year
        for r in profile.records:
            if r.section != "work":
                continue
            role = role_title(r)
            text = f"{r.title}\n{r.text}"
            found = [int(y) for y in re.findall(r"(?:19|20)\d\d", text)]
            if role and not _MINOR_ROLE.search(f"{role} {r.title}"):
                roles.append(role)
                if found:
                    years.append(min(found))
                    end = now_year if re.search(r"\bpresent|current\b", text, re.IGNORECASE) else max(found)
                    for n in set(_role_nouns(norm_tokens(role))):
                        noun_years[n] = noun_years.get(n, 0) + max(0, end - min(found))
                    for g in set(occupation_groups(role)):
                        group_years[g] = group_years.get(g, 0) + max(0, end - min(found))
            elif found:
                minor_years.append(min(found))
        drop = {"senior", "sr", "junior", "jr", "i", "ii", "iii", "iv"}
        phrases = []
        for role in roles:
            toks = [t for t in norm_tokens(role) if t not in drop]
            if toks:
                phrases.append(tuple(toks))
        focus = role_focus.split(";")[0]  # the occupation part; trailing notes such as "detailed career profile" are not
        focus_nouns = _role_nouns(norm_tokens(focus))
        nouns = {n for p in phrases for n in _role_nouns(list(p))} | set(focus_nouns)
        strong = set(occupation_groups(" ; ".join(roles + [focus])))
        weak_text = " ; ".join(f"{r.title} {r.text if r.section == 'skill' else ''}" for r in profile.records
                               if r.section in ("project", "certification", "skill"))
        adjacent = {a for g in strong for a in ADJACENT_GROUPS.get(g, ())} - strong
        weak = set(occupation_groups(weak_text)) - strong - adjacent
        levels = [lv for p in phrases if (lv := _level(list(p))) is not None]
        levels += [float(ROLE_LEVELS[n]) for n in focus_nouns]
        end = datetime.now(timezone.utc).year
        skill_text = " ".join(norm_tokens(" ".join(r.text for r in profile.records if r.section == "skill")))
        skills = {s for s in _SKILL_WORDS if _phrase_in(tuple(norm_tokens(s)), skill_text.split())}
        return cls(roles=roles, held_phrases=phrases, held_pairs=[p[-2:] for p in phrases if len(p) >= 2],
                   held_nouns=nouns, held_families={_FAMILY[n] for n in nouns if n in _FAMILY}, strong=strong,
                   weak=weak, level=max(levels) if levels else 2.0, years=max(0, end - min(years)) if years else 0,
                   skills=skills, noun_years=noun_years, group_years=group_years, adjacent=adjacent)


_SITE = re.compile(r"\b(warehouse|distribution cent(?:er|re)|fulfil+ment cent(?:er|re)|cross-?dock|dc)\b", re.IGNORECASE)
_GENERIC_WORK = {"operation", "planning", "process", "supply", "logistic", "inventory"}


def score_listing(title: str, eligibility: str, sig: ProfileSignals, location: str = "",
                  text: float | None = None, shared: list[str] | None = None) -> tuple[float, dict[str, Any]]:
    """(score, components). Score 0 means the listing does not enter the pool (no occupation, role or text signal).
    ``location``: the listing's location text; a workplace named there ("Dallas Warehouse") is a weak signal.
    ``text``: the posting text's relevance to the whole profile (0..1, retrieval.bm25); ``shared``: the profile terms
    it shares (shown in why_ranked)."""
    toks = norm_tokens(title)
    comp: dict[str, Any] = {}
    score = 0.0
    rel = (text - TEXT_FLOOR) / (1 - TEXT_FLOOR) if text is not None and text > TEXT_FLOOR else 0.0
    groups = occupation_groups(title)
    strong = [g for g in groups if g in sig.strong]
    weak = [g for g in groups if g in sig.weak]
    if strong:
        dom = [g for g in strong if g not in _FUNCTION_GROUPS]
        score += (4 if dom else 2) + 2 * (len(dom) > 1) + (1 if dom and len(strong) > len(dom) else 0)
        comp["occupation"] = strong
    adjacent = [g for g in groups if g in sig.adjacent]
    if adjacent and not strong:
        score += 4
        comp["adjacent"] = adjacent
    if weak:
        score += 1.5
        comp["related"] = weak
    held = next((p for p in sig.held_phrases if _phrase_in(p, toks)), None)
    pair = None if held else next((p for p in sig.held_pairs if _phrase_in(p, toks)), None)
    if held or pair:
        phrase = held or pair
        specific = bool(occupation_groups(" ".join(phrase)) and
                        set(occupation_groups(" ".join(phrase))) - _FUNCTION_GROUPS)  # names a field, not just a function
        score += (5 if held else 3) if specific else (2 if held else 1)
        comp["held_role" if held else "held_role_words"] = " ".join(phrase)
    skills = [s for s in sig.skills if _phrase_in(tuple(norm_tokens(s)), toks)]
    if skills:
        score += min(len(skills), 2)
        comp["skills"] = skills
    if location and _SITE.search(location) and "warehouse / distribution" in sig.strong and not strong:
        score += 2
        comp["workplace"] = "the listing's location names a warehouse or distribution site"
    if rel > 0:  # the posting's own text against the whole profile (retrieval-2026-12-01)
        score += round((TEXT_POINTS if score > 0 else TEXT_ONLY_POINTS) * rel, 2)
        comp["text"] = f"posting text matches the profile ({text:.2f}" + (f": {', '.join(shared[:5])})" if shared else ")")
    nouns_held = set(_role_nouns(toks)) & sig.held_nouns
    if score <= 0 and nouns_held and set(toks) & _GENERIC_WORK:
        score += 1  # a role the candidate has held, in generic operations wording: low, but in the pool
        comp["generic"] = "held role noun with generic operations wording"
    if score <= 0:
        return 0.0, {}
    held_words = {w for p in sig.held_phrases for w in p}
    other = [d for d in _OTHER_DOMAINS if _phrase_in(tuple(norm_tokens(d)), toks)
             and not set(norm_tokens(d)) & held_words]
    if other:
        score -= 2
        comp["domain"] = "names a field outside the candidate's roles: " + ", ".join(other)
    nouns = _role_nouns(toks)
    if nouns:
        if set(nouns) & sig.held_nouns:
            score += 2
            comp["role"] = "held: " + ", ".join(sorted(set(nouns) & sig.held_nouns))
        else:
            fams = {_FAMILY.get(n) for n in nouns}
            if fams & sig.held_families:
                score += 1
                comp["role"] = "related family"
            elif fams <= {"technical", "other"}:
                score -= 6
                comp["role"] = "role never held: " + ", ".join(sorted(set(nouns)))
    if sig.years >= 2 and _ENTRY.search(title):
        score -= 8
        comp["seniority"] = "internship / new-graduate listing"
    else:
        lv = _level(toks)
        if lv is not None:
            diff = lv - sig.level
            ceiling = 0.5 if sig.years >= 8 else 0.0  # a long manager career reaches "senior manager" without penalty
            if diff - ceiling >= 2:
                pen = 2.5 * (diff - ceiling - 1)
                score -= pen
                comp["seniority"] = f"above the highest level held (-{pen:g})"
            elif diff <= -2:
                pen = min(3.0, 1.5 * (-diff - 1))
                score -= pen
                comp["seniority"] = f"below the highest level held (-{pen:g})"
                if strong and score < 0.5:
                    score = 0.5  # the candidate's own field at a lower level: kept, at the bottom
        # Seniority by role, not by total career: a senior/staff/lead title in a kind of role the candidate has held
        # only briefly ranks lower; one held for years is not penalised (relevant experience is per occupation).
        in_groups = [sig.group_years[g] for g in groups if g in sig.group_years]
        held_for = max(in_groups) if in_groups else (
            max((sig.noun_years.get(n, 0) for n in nouns if n in sig.held_nouns), default=None) if nouns else None)
        if not in_groups and (adjacent or weak):
            held_for = 0  # an occupation never held as a role: a senior title there is above the candidate
        if held_for is not None and held_for < SENIOR_TITLE_MIN_YEARS and _STAFF_TITLE.search(title):
            score -= 8  # staff / principal in an occupation held under three years
            comp["seniority"] = (comp.get("seniority", "") + "; " if comp.get("seniority") else "") + \
                f"staff/principal title in an occupation held about {held_for} year(s)"
        elif held_for is not None and SENIOR_TITLE_MIN_YEARS <= held_for < STAFF_TITLE_MIN_YEARS \
                and _STAFF_TITLE.search(title):
            score -= 3
            comp["seniority"] = (comp.get("seniority", "") + "; " if comp.get("seniority") else "") + \
                f"staff/principal title in an occupation held about {held_for} year(s)"
        elif held_for is not None and held_for < SENIOR_TITLE_MIN_YEARS and _SENIOR_TITLE.search(title):
            score -= 4 if held_for >= 1 else 6
            comp["seniority"] = (comp.get("seniority", "") + "; " if comp.get("seniority") else "") + \
                f"senior title in an occupation held about {held_for} year(s)"
        if sig.level >= 3 and _HOURLY.search(title):
            score -= 2
            comp["schedule"] = "part-time / seasonal / shift listing"
    if eligibility == "unknown":
        score -= 1
        comp["location"] = "location not confirmed as U.S."
    score = round(score, 2)
    comp["score"] = score
    return (score if score > 0 else 0.0), comp


def candidate_roles(profile: Any) -> list[str]:
    """The candidate's role history and degrees as short facts for listing screening (live 2026-11-29: titles were
    screened before any evidence was loaded and every data and IT title was set aside as 'a different occupation').
    Role titles, their dates and occupation groups, and degree headings; never an assessment."""
    out = []
    for r in profile.records:
        if r.section == "work":
            role = role_title(r) or (r.title or "").strip()
            dates = re.search(r"(?:19|20)\d\d\s*(?:[–-]\s*(?:[A-Za-z]+\.?\s+)?(?:(?:19|20)\d\d|present|current))?",
                              r.text or "", re.IGNORECASE)
            groups = occupation_groups(role)
            out.append(f"{role}" + (f" ({dates.group(0)})" if dates else "") + (f": {', '.join(groups)}" if groups else ""))
        elif r.section == "education":
            head = (r.title or "").strip().lstrip("#").strip()
            when = re.search(r"(expected|completed)\s+(?:[A-Za-z]+\.?\s+)?(?:19|20)\d\d", r.text or "", re.IGNORECASE)
            if head:
                out.append(head + (f" ({when.group(0)})" if when else ""))
    return out[:10]


SCREENING_VERSION = "screening-2026-11-30"


def candidate_groups(profile: Any) -> dict[str, list[str]]:
    """Occupation groups the profile includes (held as a role, or adjacent to one) -> the record IDs behind them.
    Used only for the screening consistency rule (a title in one of these fields is not 'a different occupation')."""
    out: dict[str, list[str]] = {}
    for r in profile.records:
        if r.section != "work":
            continue
        role = role_title(r) or (r.title or "")
        for g in occupation_groups(role):
            out.setdefault(g, []).append(r.evidence_id)
            for a in ADJACENT_GROUPS.get(g, ()):
                out.setdefault(a, []).append(r.evidence_id)
    return {g: sorted(set(ids)) for g, ids in out.items()}


def candidate_context(profile: Any, max_chars: int = 6200) -> str:
    """A compact, source-linked summary of the profile for listing screening (facts copied from the records, with
    their IDs; never an assessment): roles with dates and their first lines, degrees, skill lines, project titles, and
    years per occupation (so specialist experience is not inferred from total career length)."""
    def bullets(text: str) -> list[str]:
        out = []
        for ln in (text or "").splitlines():
            ln = ln.strip()
            if ln.startswith("- ") and not re.match(r"-\s*(location|dates)\s*:", ln, re.IGNORECASE):
                out.append(re.sub(r"\*\*", "", ln[2:]).strip())
        return out
    work, edu, skills, projects = [], [], [], []
    for r in profile.records:
        head = (r.title or "").strip().lstrip("#").strip()
        if r.section == "work":
            dates = re.search(r"(?:19|20)\d\d\s*(?:[–-]\s*(?:[A-Za-z]+\.?\s+)?(?:(?:19|20)\d\d|present|current))?",
                              r.text or "", re.IGNORECASE)
            lines = bullets(r.text)[:10]  # every line of a role (a combined role covers both of its fields)
            work.append(f"[{r.evidence_id}] {head}" + (f" ({dates.group(0)})" if dates else "") + ": "
                        + " / ".join(x[:95] for x in lines))
        elif r.section == "education":
            when = re.search(r"(expected|completed)\s+(?:[A-Za-z]+\.?\s+)?(?:19|20)\d\d", r.text or "", re.IGNORECASE)
            edu.append(f"[{r.evidence_id}] {head}" + (f" ({when.group(0)})" if when else ""))
        elif r.section == "skill":
            line = (bullets(r.text) or [head])[0]
            skills.append(f"[{r.evidence_id}] {line[:200]}")
        elif r.section in ("project", "certification"):
            projects.append(f"[{r.evidence_id}] {head[:70]}")
    sig = ProfileSignals.build(profile)
    years = "; ".join(f"{g} about {y} year(s)" for g, y in sorted(sig.group_years.items(), key=lambda x: -x[1]))
    parts = ["Years in roles by occupation (role dates only; projects and coursework are not years of experience): "
             + years, "Roles: " + " | ".join(work), "Education: " + " | ".join(edu), "Skills: " + " | ".join(skills),
             "Projects and certifications: " + " | ".join(projects)]
    text = "\n".join(parts)
    return text if len(text) <= max_chars else text[:max_chars - 1] + "…"


# compatibility names (the Scout's search_postings ordering and older callers)
def profile_terms(profile: Any, role_focus: str = "") -> ProfileSignals:
    return ProfileSignals.build(profile, role_focus)


def score_title(title: str, terms: ProfileSignals, eligibility: str = "us") -> tuple[float, list[str]]:
    s, comp = score_listing(title, eligibility, terms)
    return s, [k for k in ("occupation", "held_role", "held_role_words", "skills") if comp.get(k)]


def _h(text: str) -> str:
    import hashlib
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _interleave(items: list["Candidate"], offered_before: dict[str, int]) -> list["Candidate"]:
    """Order one equal-score tier: not-yet-offered first, then round-robin across employers (hash order, not name)."""
    out: list[Candidate] = []
    for fresh in (True, False):
        part = [c for c in items if (offered_before.get(c.identity, 0) == 0) == fresh]
        by: dict[str, list[Candidate]] = {}
        for c in sorted(part, key=lambda c: (-c.score, _h(c.identity))):  # best first within an employer
            occ = ((c.components or {}).get("occupation") or (c.components or {}).get("adjacent") or ["other"])[0]
            by.setdefault(f"{occ}|{c.employer}", []).append(c)
        order = sorted(by, key=_h)
        while any(by[e] for e in order):
            for e in order:
                if by[e]:
                    out.append(by[e].pop(0))
    return out


@dataclass
class Candidate:
    identity: str
    employer: str
    title: str
    location: str
    eligibility: str
    score: float
    matched: list[str]
    components: dict[str, Any] = field(default_factory=dict)
    offered_before: int = 0
    facts: dict[str, Any] = field(default_factory=dict)  # stated in the posting text (retrieval.listing_facts)

    def summary(self) -> dict[str, Any]:
        from aiapply.sources.retrieval import facts_line
        loc, n = concise_location(self.location)
        out = {"posting_id": self.identity, "title": self.title, "employer": self.employer, "location": loc,
               "us_location_eligibility": self.eligibility, "why_ranked": _why(self.components)}
        stated = facts_line(self.facts)
        if stated:
            out["posting_states"] = stated
        if n > 1:
            out["locations_listed"] = n
        if self.offered_before:
            out["offered_in_earlier_session"] = True
        return out


def _why(comp: dict[str, Any]) -> list[str]:
    out = []
    if comp.get("occupation"):
        out.append("occupation: " + ", ".join(comp["occupation"]))
    if comp.get("held_role"):
        out.append(f"same role as held: {comp['held_role']}")
    elif comp.get("held_role_words"):
        out.append(f"role words held: {comp['held_role_words']}")
    for k in ("adjacent", "related", "skills", "text", "workplace", "generic"):
        if comp.get(k):  # lists are joined; a single description is kept whole (never split into characters)
            v = comp[k]
            out.append(f"{k}: " + (", ".join(v) if isinstance(v, (list, tuple, set)) else str(v)))
    for k in ("domain", "role", "seniority", "schedule", "location"):
        if comp.get(k):
            out.append(f"{k}: {comp[k]}")
    return out


@dataclass
class CandidatePool:
    candidates: list[Candidate]
    stats: dict[str, dict[str, int]]
    offered: list[str] = field(default_factory=list)
    batches: list[dict[str, Any]] = field(default_factory=list)
    ranking_version: str = RANKING_VERSION

    @classmethod
    def build(cls, registry: Any, profile: Any, role_focus: str, exclude: set[str] | None = None,
              priority: set[str] | None = None, offered_before: dict[str, int] | None = None) -> "CandidatePool":
        """``exclude``: completed, still-valid assessments (never offered again). ``priority``: read in an earlier
        session but not decided (offered first). ``offered_before``: identity -> times offered in earlier sessions
        without being assessed; such listings stay in the pool (offered is not assessed) but follow fresh ones of
        the same score."""
        sig = ProfileSignals.build(profile, role_focus)
        exclude, priority, offered_before = exclude or set(), priority or set(), offered_before or {}
        cands, stats = [], {}
        text, shared = text_relevance(registry, profile)
        for name, fetch in registry.fetches.items():
            st = stats.setdefault(name, {"fetched": len(fetch.postings), "outside_us": 0, "us_or_unknown": 0,
                                         "title_match": 0, "already_assessed": 0})
            for sp in fetch.postings:
                el = us_eligibility(sp.location, sp.extra)
                if el == "non_us":
                    st["outside_us"] += 1
                    continue
                st["us_or_unknown"] += 1
                score, comp = score_listing(sp.title, el, sig, sp.location or "", text.get(sp.identity),
                                            shared.get(sp.identity))
                if not score:
                    continue
                st["title_match"] += 1
                if sp.identity in exclude:
                    st["already_assessed"] += 1
                    continue
                cands.append(Candidate(sp.identity, name, sp.title, sp.location, el, score,
                                       [k for k in ("occupation", "held_role", "held_role_words", "skills") if comp.get(k)],
                                       comp, offered_before.get(sp.identity, 0), sp.extra.get("listing_facts") or {}))
        return cls(order_candidates(cands, priority, offered_before), stats)

    def remaining(self, decided: set[str] | None = None) -> list[Candidate]:
        decided = decided or set()
        return [c for c in self.candidates if c.identity not in self.offered and c.identity not in decided]

    def next_batch(self, size: int = BATCH_SIZE, per_employer: int = PER_EMPLOYER,
                   decided: set[str] | None = None, occupation_share: float | None = None) -> list[Candidate]:
        """At most ``size`` presentation rows. Listings with the same employer and the same title (distinct openings,
        usually in different locations) travel together in one row that keeps every posting ID; each is still a
        separate job for assessment."""
        rest = self.remaining(decided)
        rows: list[list[Candidate]] = []
        taken: set[str] = set()
        per: dict[str, int] = {}
        per_occ: dict[str, int] = {}
        share = occupation_share if occupation_share is not None else (OCCUPATION_SHARE if size >= 20 else 1.0)
        occ_cap = max(1, int(size * share))

        def occ(c: Candidate) -> str:
            comp = c.components or {}
            return (comp.get("occupation") or comp.get("adjacent") or comp.get("related") or ["other"])[0]

        def group(c: Candidate) -> list[Candidate]:
            key = (c.employer, tuple(norm_tokens(c.title)))
            return [x for x in rest if x.identity not in taken and (x.employer, tuple(norm_tokens(x.title))) == key]

        # First pass: at most per_employer rows per employer and occ_cap rows per occupation group, so one employer
        # or one occupation cannot fill a batch; then fill by rank.
        for capped in (True, False):
            for c in rest:
                if len(rows) >= size:
                    break
                if c.identity in taken or (capped and (per.get(c.employer, 0) >= per_employer
                                                       or per_occ.get(occ(c), 0) >= occ_cap)):
                    continue
                g = group(c)
                rows.append(g)
                taken |= {x.identity for x in g}
                per[c.employer] = per.get(c.employer, 0) + 1
                per_occ[occ(c)] = per_occ.get(occ(c), 0) + 1
        batch = [x for g in rows for x in g]
        self.offered += [c.identity for c in batch]
        self._rows = rows
        return batch

    def last_rows(self) -> list[list[Candidate]]:
        return getattr(self, "_rows", [])


def text_relevance(registry: Any, profile: Any) -> tuple[dict[str, float], dict[str, list[str]]]:
    """BM25 relevance (0..1) of every U.S. or unknown-location listing's cached terms to the whole profile, and the
    profile terms each shares. Listings without cached terms (an older cache) are scored on their titles."""
    from aiapply.sources import retrieval as R
    docs = {}
    for fetch in registry.fetches.values():
        for sp in fetch.postings:
            if us_eligibility(sp.location, sp.extra) == "non_us":
                continue
            terms = sp.extra.get("retrieval_terms")
            docs[sp.identity] = R.parse_counts(terms) if terms is not None else                 R.parse_counts(R.term_counts(sp.title, sp.description or ""))
    q = R.profile_query(profile)
    rel = R.bm25(docs, q)
    return rel, {k: R.matched_terms(v, q) for k, v in docs.items() if rel.get(k, 0) > TEXT_FLOOR}


def order_candidates(cands: list[Candidate], priority: set[str] | None = None,
                     offered_before: dict[str, int] | None = None) -> list[Candidate]:
    """Score descending; within one score, the tie rule (see the section comment). ``priority`` first."""
    priority, offered_before = priority or set(), offered_before or {}
    first = [c for c in cands if c.identity in priority]
    rest = [c for c in cands if c.identity not in priority]
    tiers: dict[float, list[Candidate]] = {}
    for c in rest:  # bands of SCORE_BAND points: diversity never outranks a clearly higher score
        tiers.setdefault(float(int(c.score // SCORE_BAND)), []).append(c)
    out = sorted(first, key=lambda c: -c.score)
    for s in sorted(tiers, reverse=True):
        out += _interleave(tiers[s], offered_before)
    return out


def rank_listings_for_profile(listings: list[dict[str, Any]], profile: Any, role_focus: str, batches: int = 9,
                              size: int = BATCH_SIZE, per_employer: int = PER_EMPLOYER) -> tuple[list[dict], int]:
    """Offline helper (evaluation and the discovery comparison): the batch order the Scout would be shown for saved
    listing dicts (identity, employer, title, location, eligibility). Returns (listings in offer order, pool size)."""
    sig = ProfileSignals.build(profile, role_focus)
    by_id = {x["identity"]: x for x in listings}
    cands = []
    for x in listings:
        if x.get("eligibility") == "non_us":
            continue
        s, comp = score_listing(x["title"], x.get("eligibility", "us"), sig, x.get("location") or "")
        if s:
            cands.append(Candidate(x["identity"], x["employer"], x["title"], x.get("location") or "",
                                   x.get("eligibility", "us"), s, [], comp))
    pool = CandidatePool(order_candidates(cands), {})
    out: list[dict] = []
    for _ in range(batches):
        out += [by_id[c.identity] for c in pool.next_batch(size=size, per_employer=per_employer)]
    return out, len(cands)
