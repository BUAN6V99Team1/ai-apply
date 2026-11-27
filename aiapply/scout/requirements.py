"""Consistency checks between a posting's stated hard requirements and the Scout's own assessment (no model).

The model interprets each requirement and the evidence. Python only enforces consistency with that structured
assessment:

* ``unresolved_mandatory``: hard requirements the assessment itself marks ``not_established`` or ``contradicted``
  (or lists as not yet assessed). A job with any of them cannot be recommended or prepared; a focused question
  (ask_candidate) or a skip is the consistent action.
* A correction may record a requirement's category: required, preferred, or ``duty`` (something the job involves,
  listed under a duties heading, that the posting does not state as a prior qualification). Only required items gate.
* ``unassessed_hard_requirements``: bullet lines under a posting's required-qualifications heading ("Requirements",
  "Minimum qualifications", "You should have", "What you'll need", ...) or explicitly marked "(required)" that no
  assessed requirement covers. Matching is one-to-one by shared keywords, so two posting bullets cannot both be
  "covered" by one broad summary. Lines under preferred/bonus headings, or marked preferred, are not required.
"""

from __future__ import annotations

import re
from typing import Any

UNRESOLVED = ("not_established", "contradicted")
STATUS_PREFERENCE = "accepted_by_preference"  # a location condition covered by the user's U.S.-wide search scope
_REQ_HEAD = re.compile(r"(qualification|requirement|you should have|you will need|you'll need|you’ll need|what you need|"
                       r"must[- ]have|what we're looking for|what we’re looking for|who you are|about you|you have|"
                       r"^you\s*:$|what you bring)",
                       re.IGNORECASE)
LOCATION = re.compile(r"relocat|commut|\blocal to\b|on-?site|onsite|in-office|in office|based in|work location|"
                      r"located in|live in|reside", re.IGNORECASE)
_PREF = re.compile(r"(preferred|bonus|nice[- ]to[- ]have|a plus|is a plus|desired|plusses|pluses|optional)", re.IGNORECASE)
_STOP = {"and", "the", "for", "with", "you", "your", "our", "are", "have", "has", "will", "can", "who", "that", "this",
         "from", "into", "such", "including", "include", "etc", "other", "related", "able", "ability", "strong", "years",
         "year", "experience", "demonstrated", "proven", "working", "work", "knowledge", "understanding", "skills",
         "skill", "solid", "excellent", "good", "great", "deep", "plus", "least", "equivalent", "relevant", "similar",
         "required", "preferred", "must", "should", "like", "tools", "e.g", "within", "across", "using"}


_CONCRETE = re.compile(
    r"\d+\s*\+?\s*(?:years|yrs)|degree|bachelor|master|ph\.?d|certif|licen[cs]e|clearance|citizen|itar|authoriz|"
    r"eligib|\bsql\b|python|excel|tableau|power ?bi|\bsas\b|\br\b|\(required\)|experience (?:with|in|of|working with)|"
    r"expertise|proficien|knowledge of|understanding of|familiar|economics|procurement|modeling|modelling|programming|"
    r"analytics|statistic|accounting|finance|travel|relocat|on-?site|shift|lift",
    re.IGNORECASE)
_SOFT = re.compile(
    r"mindset|attitude|self-?starter|self-?motivated|motivated|attention to detail|teamwork|team player|relationship|"
    r"curious|adapt|feedback|problem[- ]solv|organi[sz]ational|energized|passion|ownership|communicat|ambigu|"
    r"fast-paced|growth|emotional intelligence|collaborat|integrity|influence|instinct|thrive|enthusias",
    re.IGNORECASE)


def bare_evidence_ids(ids: list[str], version: str) -> tuple[list[str], str]:
    """Accept bare IDs ('job-01') or full refs of the loaded profile version ('pv-…:job-01'); a ref for another
    profile version is refused (it may name a different record)."""
    out, wrong = [], []
    for i in ids or []:
        if ":" in i:
            ver, _, eid = i.partition(":")
            if ver != version:
                wrong.append(i)
            else:
                out.append(eid)
        else:
            out.append(i)
    if wrong:
        return out, (f"references {wrong} belong to another profile version; the loaded version is {version}. "
                     "Use bare IDs such as 'job-01' or refs of this version.")
    return out, ""


def is_material(bullet: str) -> bool:
    """A concrete qualification (experience, knowledge, credential, condition), not a trait or attitude."""
    return bool(_CONCRETE.search(bullet)) and not _SOFT.search(bullet)


def _kw(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z][a-z0-9+#]*", (text or "").lower()) if len(w) > 2 and w not in _STOP}


_DUTY_HEAD = ("you will", "you'll", "what you will do", "what you'll do", "responsibilities", "in this role",
              "the role", "day to day", "day-to-day", "your impact", "duties", "what you'll be doing",
              "what you will be doing")
_BULLET = re.compile(r"^(?:[-*•·]|\d+[.)])\s+(.*)$")
CATEGORIES = ("required", "preferred", "duty")


def heading_kind(line: str) -> str | None:
    """The kind of a posting heading: "required" (exactly the headings whose bullets gate preparation as stated hard
    requirements), else "preferred", else "duty" (what the job involves, not a qualification), else None."""
    h = re.sub(r"[#*_:]+", " ", line or "").strip().lower().replace("’", "'")
    if _REQ_HEAD.search(line or "") and not _PREF.search(line or ""):
        return "required"
    if _PREF.search(line or ""):
        return "preferred"
    if any(h.startswith(k) for k in _DUTY_HEAD):
        return "duty"
    return None


def posting_items(text: str) -> list[tuple[str | None, str, str]]:
    """(heading kind, heading, item) for every bullet of the posting text. A non-bullet line of up to 70 characters
    is a heading and switches the section. This one walk is used both for the gate (stated_hard_requirements) and
    for the UI's grouping hints, so the two cannot place an item under different headings."""
    out: list[tuple[str | None, str, str]] = []
    kind, heading = None, ""
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        bullet = _BULLET.match(line)
        if not bullet:
            if len(line) <= 70:
                kind, heading = heading_kind(line), re.sub(r"[#*_:]+", " ", line).strip()
            continue
        out.append((kind, heading, bullet.group(1).strip()))
    return out


def stated_hard_requirements(text: str) -> list[str]:
    """Bullet lines stated as required in the posting text."""
    return [item for kind, _, item in posting_items(text)
            if "(required)" in item.lower() or (kind == "required" and not _PREF.search(item))]


def requirement_category(req: dict[str, Any]) -> str:
    """The classification preparation uses: a recorded category (from a correction), else required / preferred from
    the assessment's own flag. Only "required" can block eligibility."""
    cat = req.get("category")
    if cat in CATEGORIES:
        return cat
    return "required" if req.get("required") else "preferred"


def unassessed_hard_requirements(text: str, requirements: list[dict[str, Any]]) -> list[str]:
    bullets = stated_hard_requirements(text)
    reqs = [(i, _kw(r.get("requirement", ""))) for i, r in enumerate(requirements or [])]
    pairs = []
    for b, bt in enumerate(bullets):
        bk = _kw(bt)
        for i, rk in reqs:
            n = len(bk & rk)
            if n >= 2 or (n == 1 and len(rk) <= 2):
                pairs.append((n, b, i))
    used_b, used_r = set(), set()
    for n, b, i in sorted(pairs, reverse=True):
        if b not in used_b and i not in used_r:
            used_b.add(b)
            used_r.add(i)
    return [bt for b, bt in enumerate(bullets) if b not in used_b and is_material(bt)]


def unresolved_mandatory(requirements: list[dict[str, Any]], unassessed: list[str] | None = None) -> list[str]:
    out = [r["requirement"] for r in requirements or [] if r.get("required") and r.get("status") in UNRESOLVED]
    return out + [f"not yet assessed: {u}" for u in unassessed or []]


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def current_state(disposition: str, requirements: list[dict[str, Any]], unassessed: list[str] | None,
                  corrections: list[dict[str, Any]]) -> dict[str, Any]:
    """A job's current state: the historical assessment with later corrections applied (the original is unchanged).

    A recommended job with an unresolved hard requirement is not eligible ("held") unless a correction records
    another disposition (needs_answer when a focused question could resolve it, skipped when clearly unqualified)."""
    reqs = [dict(r) for r in requirements or []]
    pending_unassessed = list(unassessed or [])
    for c in corrections:
        if c["kind"] != "requirement":
            continue
        hit = next((r for r in reqs if _norm(r.get("requirement")) == _norm(c["requirement"])), None)
        cat = c.get("category")
        required = (cat == "required") if cat in CATEGORIES else (bool(c["required"]) if c["required"] is not None
                                                                   else True)
        new = {"requirement": c["requirement"], "required": required, "category": cat if cat in CATEGORIES else None,
               "status": c["status"], "evidence_refs": c["evidence_refs"], "corrected": c["note"]}
        if hit is not None:
            hit.update({k: v for k, v in new.items() if v is not None})
        else:
            reqs.append(new)
            pending_unassessed = [u for u in pending_unassessed if _norm(u)[:40] != _norm(c["requirement"])[:40]
                                  and not (_kw(u) & _kw(c["requirement"]) and len(_kw(u) & _kw(c["requirement"])) >= 3)]
    unresolved = unresolved_mandatory(reqs, pending_unassessed)
    current = disposition
    disp = [c for c in corrections if c["kind"] == "disposition"]
    if disp:
        current = disp[-1]["disposition"]
    elif disposition == "recommended" and unresolved:
        current = "held"
    if current == "recommended" and unresolved:
        current = "held"  # Python keeps the state consistent with the assessment
    return {"requirements": reqs, "unresolved": unresolved, "current_disposition": current,
            "corrections": corrections}
