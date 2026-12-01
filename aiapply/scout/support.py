"""Support for required items a recommendation marks "met" (support-2026-11-28).

For each required item marked met, ``recommend_posting`` records the posting's wording, the evidence reference(s), a
short exact passage from each cited record, a short explanation and, optionally, the exact posting wording of an
alternative the posting accepts. Two kinds of check follow; NEITHER decides qualification.

1. **Contract (mechanical; always refused until fixed).** The requirement wording is copied from the posting, every
   support reference is one of the item's cited references and resolves, every passage is copied from its record,
   an explanation is given, and any ``posting_alternative`` is copied from the requirement. A passage that exists in a
   record is NOT proof that it supports the requirement; these checks only make the claim inspectable.
   A required item whose passages are all structurally empty (only dates, an evidence ID, or a generic heading such
   as "Experience") is refused with a concise observation; a short specific passage (a degree, certification, role
   title or named system) is accepted. Dates support duration only together with content that names the role or
   work. This is structural, not a check of semantic support.

2. **Qualifier signals (a screening heuristic; one reminder, then held).** These cover named systems, industries or
   environments, credentials, legal eligibility, travel and years of experience. When the quoted passages do not show
   the requirement's specific qualifier (or a listed synonym or abbreviation), or the quoted dates do not cover the
   stated years, the Scout is told once, concisely. If it recommends again with the qualifier still not shown, the
   recommendation is recorded as held, not eligible.
   - Example lists ("such as", "e.g.", "i.e.", "like", "including", "etc.", "or similar") and clauses marked
     preferred / "a plus" / "nice to have" are not qualifiers.
   - "X and/or Y", "X or Y", "or similar/equivalent/comparable" need any one of them; otherwise every named term in
     a group is needed ("Oracle ERP" needs Oracle). "X and Y" (or ", and") are groups that each need their own
     support. This is a heuristic reading of the wording, so it can be wrong (a reason it only reminds).
   - An alternative the Scout quotes from the posting replaces the earlier branch of the requirement.
   - A missing word is a signal, not a failure: the Scout may answer with a synonym's passage or the posting's
     stated alternative.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

SUPPORT_VERSION = "support-2026-12-01"  # b: structurally empty support is refused; 11-30: answers checked for scope
# 12-01 (live cost review): an exact excerpt is accepted at any length up to MAX_PASSAGE (300-character refusals of exact
# skill lines cost a full re-sent assessment each); a qualifier the cited record shows outside the quoted part is
# shown (the record is cited and the software reads it); "extensive/several years" is a years qualifier.
MAX_PASSAGE = 1200
MAX_EXPLANATION = 500

# category -> {canonical term: [patterns that show it in evidence]}; requirement detection uses the same patterns.
_SYSTEMS = {
    "ERP": [r"\berps?\b", r"enterprise resource planning"], "CRM": [r"\bcrm\b", r"customer relationship management"],
    "WMS": [r"\bwms\b", r"warehouse management system"], "TMS": [r"\btms\b", r"transportation management system"],
    "MRP": [r"\bmrp\b", r"material requirements? planning"], "SAP": [r"\bsap\b"], "Oracle": [r"\boracle\b"],
    "NetSuite": [r"\bnet ?suite\b"], "Salesforce": [r"\bsalesforce\b"], "Workday": [r"\bworkday\b"],
    "Coupa": [r"\bcoupa\b"], "Tableau": [r"\btableau\b"], "Power BI": [r"\bpower ?bi\b"], "Looker": [r"\blooker\b"],
    "Qlik": [r"\bqlik\w*"], "Snowflake": [r"\bsnowflake\b"], "SQL": [r"\bsql\b"], "Python": [r"\bpython\b"],
    "Excel": [r"(?-i:\bExcel\b)(?!\s+at\b)", r"\bspreadsheets?\b"], "Blue Yonder": [r"\bblue yonder\b"],
    "JIRA": [r"\bjira\b"], "Odoo": [r"\bodoo\b"], "Kinaxis": [r"\bkinaxis\b"], "AutoCAD": [r"\bautocad\b"],
    "SolidWorks": [r"\bsolidworks\b"],
    # named methods and standards (2026-11-30: "Proficient in GD&T" was marked met with passages that never name it)
    "GD&T": [r"\bgd&t\b", r"geometric dimensioning", r"\basme y14\.5\b"], "FMEA": [r"\bp?fmea\b", r"failure mode"],
    "SPC": [r"\bspc\b", r"statistical process control"], "PPAP": [r"\bppap\b"], "ISO 9001": [r"\biso ?9001\b"],
    "CATIA": [r"\bcatia\b"], "Creo": [r"\bcreo\b"], "Siemens NX": [r"\bsiemens nx\b"]}
_INDUSTRY = {
    "manufacturing": [r"\bmanufactur\w*"], "assemblies": [r"\bassembl\w*"], "production": [r"\bproduction\b"],
    "hardware": [r"\bhardware\b"], "aerospace": [r"\baerospace\b"], "defense": [r"\bdefen[cs]e\b", r"\bdod\b"],
    "automotive": [r"\bautomotive\b"], "healthcare": [r"\bhealth ?care\b", r"\bhospital\w*", r"\bclinical\b"],
    "pharmaceutical": [r"\bpharma\w*"], "semiconductor": [r"\bsemiconductor\w*"], "e-commerce": [r"\be-?commerce\b"],
    "freight forwarding": [r"\bfreight forward\w*"], "government": [r"\bgovernment\b", r"\bfederal\b"],
    "insurance": [r"\binsurance\b"], "banking": [r"\bbanking\b"]}
_CREDENTIAL = {
    "bachelor's degree": [r"\bbachelor\w*", r"\bb\.?\s?s\.?(?=[\s,;)]|$)", r"\bb\.?\s?a\.?(?=[\s,;)/]|$)", r"\bbsc\b",
                          r"\bba/bs\b", r"\bbs/ba\b"],
    "master's degree": [r"\bmaster\w*", r"\bm\.?s\.?(?=[\s,;)])", r"\bmba\b", r"\bmsc\b"], "doctorate": [r"\bph\.?d\b"],
    "certification": [r"\bcertif\w*"], "licence": [r"\blicen[cs]\w*"], "CPA": [r"\bcpa\b"], "PMP": [r"\bpmp\b"],
    "CSCP": [r"\bcscp\b"], "CPIM": [r"\bcpim\b"], "Green Belt": [r"\bgreen belt\b"], "Black Belt": [r"\bblack belt\b"],
    "CDL": [r"\bcdl\b"]}
_LEGAL = {"citizenship / U.S. person / clearance / work authorization": [
    r"\bcitizen\w*", r"\bu\.?s\.? persons?\b", r"\bclearance\b", r"\bwork authori[sz]\w*", r"\bauthori[sz]ed to work\b",
    r"\bitar\b", r"\bexport[- ]control\w*"]}
_TRAVEL = {"travel": [r"\btravel\w*"]}
# Evidence of a member product shows the category ("SAP S/4HANA" shows ERP); never the other way round.
_MEMBERS = {"ERP": [r"\bsap\b", r"\boracle\b", r"\bnet ?suite\b", r"\bodoo\b", r"\bdynamics 365\b", r"\bepicor\b"],
            "CRM": [r"\bsalesforce\b", r"\bhubspot\b", r"\bdynamics 365\b"]}
# Evidence-side wording that shows an industry or environment without naming it (never used to detect a requirement).
_EVIDENCE_EXTRA = {"manufacturing": [r"\bplant\b", r"\bfactory\b", r"\bproduction (?:line|floor|employees)\b",
                                     r"\bpackaging lines?\b"],
                   "pharmaceutical": [r"\bbiotech\w*", r"\bclinical (?:trial|research|stud)\w*", r"\bphase [123]\b",
                                      r"\bcro\b"],
                   "healthcare": [r"\bpatients?\b"]}
_LEARN = re.compile(r"\b(?:ability|able|willing\w*|eager|readiness)\s+to\s+(?:quickly\s+)?learn\b", re.I)
CATEGORIES = {"named_system": _SYSTEMS, "industry_environment": _INDUSTRY, "credential": _CREDENTIAL,
              "legal_eligibility": _LEGAL, "travel": _TRAVEL}

_YEARS = re.compile(r"\b(\d+)\s*\+?\s*(?:(?:-|–|to)\s*\d+\s*\+?\s*)?years?\b|\b(?:minimum|at least)\s+(?:of\s+)?(\d+)\s+years?\b",
                    re.I)
# unquantified durations (live 2026-12-01: "Extensive years of hands-on industry data science experience" was marked met
# from a role that began in 2026): read as a minimum, so the quoted or cited dates must show more than a short period
_VAGUE_YEARS = re.compile(r"\b(several|multiple|many|extensive|significant|substantial)\s+(?:[\w-]+\s+){0,2}?years?\b",
                          re.I)
_VAGUE_MIN = {"several": 3, "multiple": 2, "many": 5, "extensive": 5, "significant": 3, "substantial": 3}
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20}
_STATED = re.compile(r"\b(\d+|" + "|".join(_WORD_NUM) + r")\s*\+?\s*years?\b", re.I)
_MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                           "dec"))}
_POINT = r"(?:(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+)?((?:19|20)\d\d)"
_RANGE = re.compile(_POINT + r"\s*(?:-|–|—|to)\s*(?:(present|current|now)|" + _POINT + r")", re.I)

_EXAMPLES_PAREN = re.compile(r"\((?:[^()]*?(?:\be\.?g\.?|\bi\.?e\.?|such as|including|etc\.?|or similar|or equivalent|"
                             r"preferred|a plus|nice to have)[^()]*)\)", re.I)
_PAREN_LIST = re.compile(r"\(([^()]*,[^()]*)\)")
_EXAMPLES_TAIL = re.compile(r"\b(?:such as|like|e\.g\.,?|i\.e\.,?|including|for example)\b[^;()]*", re.I)
_OPTIONAL_CLAUSE = re.compile(r"[^;]*\b(?:a plus|preferred|nice to have|bonus|desired)\b[^;]*", re.I)


# Structurally empty support (support-2026-11-28b): a passage made only of dates, an evidence ID, or a generic
# section heading names no qualification. A short specific passage (a degree, certification, role title, a named
# system) is NOT empty. This is a structural check only; it does not judge whether content supports a requirement.
_GENERIC_WORDS = {
    "experience", "experiences", "education", "skills", "skill", "summary", "profile", "projects", "project", "work",
    "history", "employment", "professional", "certifications", "certification", "licenses", "other", "additional",
    "qualifications", "background", "career", "overview", "about", "details", "dates", "date", "present", "current",
    "now", "to", "and", "of", "the", "full", "part", "time", "fulltime", "parttime", "jan", "feb", "mar", "apr", "may",
    "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "january", "february", "march", "april", "june", "july",
    "august", "september", "october", "november", "december", "section", "information", "selected", "relevant"}
_EVIDENCE_ID = re.compile(r"\b(?:pv-[0-9a-f]+:)?(?:job|edu|proj|cert|skill|other)-\d+\b|\bpv-[0-9a-f]+\b", re.I)


def structurally_empty(passage: str) -> bool:
    """True when a passage contains nothing but dates, evidence IDs or generic heading words."""
    t = _EVIDENCE_ID.sub(" ", passage or "")
    t = re.sub(r"\b(?:19|20)\d\d\b|\b\d{1,2}/\d{2,4}\b", " ", t)
    words = re.findall(r"[A-Za-z][A-Za-z.+#/&-]*", t)
    return not [w for w in words if re.sub(r"[^a-z]", "", w.lower()) not in _GENERIC_WORDS
                and len(re.sub(r"[^a-z]", "", w.lower())) >= 2]


def norm(text: str) -> str:
    t = (text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r"[–—‑]", "-", t)
    t = re.sub(r"[*_#`]", "", t)
    return re.sub(r"\s+", " ", t).strip().lower()


def quoted_in(passage: str, text: str) -> bool:
    p = norm(passage).strip(" .;,-")
    return bool(p) and p in norm(text)


REPAIR_RATIO = 0.85


def repair_quote(passage: str, record_text: str) -> str | None:
    """The record line (bullet marker removed) that a near-exact quote was taken from, or None. Only a close match is
    repaired (SequenceMatcher ratio >= REPAIR_RATIO on normalized text, a line no more than twice as long as the
    quote); the result is the record's own wording, never the model's."""
    import difflib
    p = norm(passage).strip(" .;,-")
    if len(p) < 12 or "..." in passage or "…" in passage:
        return None
    # a quote that stitches the record's heading to a line ("B.S. in Mechanical Engineering, University of ...;
    # completed 2015"; live 2026-12-01) is repaired to the heading, which names the credential exactly
    for line in (record_text or "").splitlines():
        if line.lstrip().startswith("#"):
            head = line.strip().lstrip("#").strip()
            if len(norm(head)) >= 8 and p.startswith(norm(head).strip(" .;,-")) and quoted_in(head, record_text):
                return head
    best, score = None, 0.0
    for line in (record_text or "").splitlines():
        raw = line.strip().lstrip("-*# ").strip()
        n = norm(raw)
        if not n or len(n) > 2 * len(p) + 20:
            continue
        r = difflib.SequenceMatcher(None, p, n).ratio()
        if r > score:
            best, score = raw, r
    return best if best and score >= REPAIR_RATIO and quoted_in(best, record_text) else None


def _shown(patterns: list[str], text: str) -> bool:
    return any(re.search(p, text, re.I) for p in patterns)


def qualifier_groups(requirement: str, posting_alternative: str | None = None) -> list[dict[str, Any]]:
    """The qualifier groups a requirement states (each group needs its own support)."""
    text = requirement
    if posting_alternative and norm(posting_alternative) in norm(requirement):
        # the quoted alternative replaces the branch before it ("A ... or B"): keep the alternative and what follows
        i = norm(requirement).find(norm(posting_alternative))
        before = norm(requirement)[:i]
        if re.search(r"(?:\bor|and/or|,)\s*$", before) or re.match(r"\s*(?:or|and/or)\b", norm(posting_alternative)):
            text = norm(requirement)[i:]
    text = _EXAMPLES_PAREN.sub(" ", text)
    # a bare parenthetical list names kinds or alternatives ("a problem-solving role (consulting, tech, banking)",
    # live 2026-11-30): it is read as an "or" list, so one unverifiable item never becomes a mandatory qualifier
    text = _PAREN_LIST.sub(lambda m: "(" + (m.group(1) if re.search(r"\b(?:or|and)\b", m.group(1))
                                            else ", or ".join(m.group(1).rsplit(",", 1))) + ")", text)
    text = _OPTIONAL_CLAUSE.sub(" ", text) if ";" in text or re.search(r"a plus|nice to have", text, re.I) else text
    groups = []
    for part in re.split(r",?\s+and\s+|;\s*", text):  # "and/or" has no space after "and", so it never splits
        part = _EXAMPLES_TAIL.sub(" ", part)
        g: dict[str, Any] = {"text": part.strip(), "categories": {}}
        for cat, terms in CATEGORIES.items():
            hit = [name for name, pats in terms.items() if _shown(pats, part)]
            if cat == "named_system" and _LEARN.search(part):
                hit = []  # the ability to learn a system is a general ability, not prior use of it
            if " or " in part:  # "operations, manufacturing, or distribution": one short item of an "or" list
                items = [x.strip() for x in re.split(r",\s*|\s+or\s+|\s+and/or\s+", part) if x.strip()]
                hit = [n for n in hit if not any(len(x.split()) <= 2 and _shown(terms[n], x)
                                                 and any(not _shown(sum(terms.values(), []), y) for y in items if y != x)
                                                 for x in items)]
            if hit:
                g["categories"][cat] = hit
        m = _YEARS.search(part)
        if m:
            g["years"] = int(m.group(1) or m.group(2))
        else:
            v = _VAGUE_YEARS.search(part)
            if v:
                g["years"] = _VAGUE_MIN[v.group(1).lower()]
        if g["categories"] or "years" in g:
            groups.append(g)
    return groups


def _months(mon: str | None, year: str) -> int:
    return int(year) * 12 + (_MONTHS.get((mon or "jan")[:3].lower(), 1) - 1)


def duration_years(passages: list[str], today: date | None = None) -> float | None:
    """Years covered by the date ranges quoted in the passages (overlapping periods counted once); otherwise the
    largest duration a passage states ("ten years"); None when the passages show neither."""
    today = today or date.today()
    spans = []
    for p in passages:
        for m in _RANGE.finditer(p):
            start = _months(m.group(1), m.group(2))
            end = today.year * 12 + today.month - 1 if m.group(3) else _months(m.group(4), m.group(5))
            if end >= start:
                spans.append((start, end))
    if spans:
        spans.sort()
        total, (cs, ce) = 0, spans[0]
        for s, e in spans[1:]:
            if s <= ce:
                ce = max(ce, e)
            else:
                total += ce - cs
                cs, ce = s, e
        total += ce - cs
        return round(total / 12, 1)
    stated = [int(m.group(1)) if m.group(1).isdigit() else _WORD_NUM[m.group(1).lower()]
              for p in passages for m in _STATED.finditer(p)]
    return float(max(stated)) if stated else None


def signals(requirement: str, passages: list[str], posting_alternative: str | None = None,
            today: date | None = None, headings: list[str] | None = None) -> list[str]:
    """Short descriptions of qualifiers the quoted passages do not show (empty: nothing to remind about). A credential
    may also be shown by the heading of a cited record ("B.S. in Mechanical Engineering" above "University of New
    Hampshire; completed 2015"; live 2026-11-30); every other qualifier must be in the quoted passages."""
    joined = " \n ".join(passages)
    with_heads = joined + " \n " + " \n ".join(headings or [])
    out = []
    for g in qualifier_groups(requirement, posting_alternative):
        for cat, names in g["categories"].items():
            terms = CATEGORIES[cat]
            hay = with_heads if cat == "credential" else joined
            shown = [_shown(terms[n] + _MEMBERS.get(n, []) + _EVIDENCE_EXTRA.get(n, []), hay) for n in names]
            # several named terms are alternatives only when the wording offers one ("Oracle ERP" needs Oracle)
            either = re.search(r"\bor\b|and/or|similar|equivalent|comparable", g["text"], re.I)
            if not (any(shown) if either else all(shown)):
                out.append(f"{cat.replace('_', ' ')}: {' / '.join(names)}")
        if "years" in g:
            yrs = duration_years(passages, today)
            if yrs is None:
                out.append(f"{g['years']}+ years: no dated record or stated duration is quoted")
            elif yrs + 0.05 < g["years"]:
                out.append(f"{g['years']}+ years: the quoted dates cover about {yrs:g} years")
    return out


def _answer_signals(i: int, req: dict[str, Any], resolve, answers: set[str], today: date | None,
                    problems: list[str]) -> dict[str, Any] | None:
    """A required item confirmed by a saved answer (memory scope, 2026-11-30). The answer establishes what its question
    and answer state, nothing broader: its qualifiers (travel, years, credentials, named systems ...) are read from the
    question and the answer (or the quoted part of the answer), exactly as for a profile record. Live 2026-11-30: a
    driver's-license answer was cited for "work independently in the field and travel between sites"."""
    label = f"requirements[{i}] ({(req.get('requirement') or '?')[:80]!r})"
    refs = [r for r in req.get("evidence_refs") or [] if r in answers]
    if not refs:
        return None
    passages, heads = [], []
    quoted = {(s or {}).get("ref"): (s or {}).get("passage") or "" for s in req.get("support") or []}
    for ref in refs:
        try:
            rec = resolve(ref)
        except (ValueError, LookupError, KeyError):
            continue
        heads.append(getattr(rec, "title", "") or "")
        passage = quoted.get(ref, "")
        if passage and not quoted_in(passage, rec.text):
            problems.append(f"{label}: the passage is not an exact excerpt of the answer {ref}; copy it from the "
                            "answer, or leave support empty to rely on the whole answer")
            return None
        passages.append(passage or getattr(rec, "answer", "") or rec.text)
    # the question is the answer's context for every qualifier (a "Yes." to "Can you travel weekly?")
    sig = signals(req.get("requirement", ""), passages + heads, req.get("posting_alternative"), today)
    # a clearance held NOW is not shown by eligibility to obtain one (live 2026-12-01: "eligible to obtain and maintain
    # a Secret clearance" was cited for "Currently possesses ... an active U.S. Secret security clearance")
    if _CURRENT_CLEARANCE.search(req.get("requirement", "")) and not _ELIGIBLE_ONLY.search(req.get("requirement", "")):
        recs = [resolve(r) for r in refs if _safe(resolve, r)]
        said = " ".join(getattr(x, "answer", "") or "" for x in recs)
        # a plain "yes" counts when its question asked only about a clearance held now ("Do you currently hold ...?"),
        # never when the question also offered "or are you able to obtain"
        asked_now = any(_CURRENT_CLEARANCE.search(getattr(x, "title", "") or "") and
                        not _ELIGIBLE_ONLY.search(getattr(x, "title", "") or "") for x in recs)
        holds = _HOLDS.search(said) or (asked_now and re.match(r"\s*(?:\w[^:]*:\s*)?yes\b", said, re.I))
        if not holds or _ELIGIBLE_ONLY.search(said):
            sig = list(sig) + ["current clearance: the answer states eligibility, not a clearance held now"]
    return {"index": i, "requirement": req["requirement"], "not_shown": sig} if sig else None


_CURRENT_CLEARANCE = re.compile(r"\b(?:currently (?:hold|has|have|possess)\w*|possess\w*|hold(?:s|ing)?|active)\b"
                                r"[^;]{0,140}?\bclearance\b", re.I)  # dots allowed: "U.S." sits inside the phrase
_HOLDS = re.compile(r"\b(?:i (?:currently )?(?:hold|have|possess)|currently (?:hold|have|possess))\b[^;]{0,140}?"
                    r"\bclearance", re.I)
_ELIGIBLE_ONLY = re.compile(r"\b(?:eligible|able) to obtain\b", re.I)


def _safe(resolve, ref) -> bool:
    try:
        resolve(ref)
        return True
    except (ValueError, LookupError, KeyError):
        return False


def check(requirements: list[dict[str, Any]], posting_text: str, resolve, today: date | None = None,
          answers: set[str] | frozenset = frozenset(),
          per_item: dict[int, list[str]] | None = None) -> tuple[list[str], list[dict[str, Any]]]:
    """(contract problems, qualifier signals per item) for the required items marked met, and for required items
    confirmed by a saved answer (``answers``: the citable answer refs). ``resolve(ref)`` returns the cited record (with
    ``text``) or raises."""
    problems: list[str] = []
    flagged: list[dict[str, Any]] = []
    for i, req in enumerate(requirements):
        if req.get("required") and req.get("status") == "candidate_confirmed":
            f = _answer_signals(i, req, resolve, set(answers), today, problems)
            if f:
                flagged.append(f)
            continue
        if not req.get("required") or req.get("status") != "met":
            continue
        label = f"requirements[{i}] ({(req.get('requirement') or '?')[:80]!r})"
        start = len(problems)
        if posting_text and not quoted_in(req.get("requirement", ""), posting_text):
            problems.append(f"{label}: copy the requirement from the posting, keeping its alternatives and qualifiers")
        support = req.get("support") or []
        if not support:
            problems.append(f"{label}: a required item marked met needs support (ref and an exact passage from it)")
            continue
        passages, heads, records = [], [], []
        for s in support:
            ref, passage = (s or {}).get("ref") or "", (s or {}).get("passage") or ""
            if ref not in (req.get("evidence_refs") or []):
                problems.append(f"{label}: support ref {ref!r} is not one of this item's evidence_refs")
                continue
            try:
                rec = resolve(ref)
            except (ValueError, LookupError, KeyError):
                problems.append(f"{label}: support ref {ref!r} does not resolve")
                continue
            if not passage.strip():
                problems.append(f"{label}: the support passage from {ref} is empty; quote a short exact excerpt")
            elif len(passage) > MAX_PASSAGE:
                hint = ""
                if quoted_in(passage, getattr(rec, "text", "") or ""):  # live 2026-11-30: the same long quote was resent
                    cut = passage[:MAX_PASSAGE]
                    cut = cut[:max(cut.rfind(", "), cut.rfind("; "), 40)].rstrip(" ,;")
                    hint = f' For example, this exact excerpt fits: "{cut}"'
                problems.append(f"{label}: the support passage from {ref} is {len(passage)} characters; quote a shorter "
                                f"exact excerpt of that record (at most {MAX_PASSAGE} characters) that still shows the "
                                "requirement." + hint)
            elif not quoted_in(passage, getattr(rec, "text", "") or "") and \
                    (fixed := repair_quote(passage, getattr(rec, "text", "") or "")) is not None:
                # 2026-12-01: a near-exact quote (punctuation, a dropped word) cost a full re-sent assessment; it is
                # replaced by the record's own line, so what is shown is always the record's exact wording
                s["passage"] = fixed
                req["support_repaired"] = True
                passages.append(fixed)
                heads.append((getattr(rec, "title", "") or "").lstrip("#").strip())
                if getattr(rec, "text", None) and rec.text not in records:
                    records.append(rec.text)
            elif not quoted_in(passage, getattr(rec, "text", "") or ""):
                why = ("an ellipsis is not part of the record; quote one continuous excerpt" if ("..." in passage or "…" in passage)
                       else "copy it character for character from the record's text (a heading line begins with '### '); lines "
                       "that are not next to each other go in separate support entries with the same ref")
                problems.append(f"{label}: the passage is not an exact excerpt of {ref}; {why}")
            else:
                passages.append(passage)
                heads.append((getattr(rec, "title", "") or "").lstrip("#").strip())
                if getattr(rec, "text", None) and rec.text not in records:
                    records.append(rec.text)
        if passages and all(structurally_empty(x) for x in passages):
            problems.append(f"{label}: the quoted passages give only dates, an evidence ID or a generic heading, which "
                            "names no qualification. Quote the text that shows it (a role title, credential, system, or "
                            "the line describing the work); dates count only toward duration")
            passages = []
        expl = (req.get("explanation") or "").strip()
        if not expl or len(expl) > MAX_EXPLANATION:
            problems.append(f"{label}: give a short explanation (at most {MAX_EXPLANATION} characters) of how the "
                            "passages establish this requirement")
        alt = req.get("posting_alternative")
        if alt and not quoted_in(alt, req.get("requirement", "")):
            # an alternative that is not the requirement's own wording is not used (2026-12-01: refusing it cost a full
            # re-sent assessment); the item's qualifiers are then checked without it
            req["posting_alternative"] = None
            alt = None
        if passages and len(problems) == start:
            sig = signals(req["requirement"], passages, alt, today, headings=heads)
            if sig and records:
                # the cited records are read in full: a qualifier they show outside the quoted part is shown (the quote
                # stays what the reader sees); dates count toward years only from the records actually cited
                sig = signals(req["requirement"], passages + records, alt, today, headings=heads)
            if sig:
                flagged.append({"index": i, "requirement": req["requirement"], "not_shown": sig})
        if per_item is not None and len(problems) > start:
            per_item[i] = problems[start:]
    return problems, flagged


def scripted_support(profile, requirements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """SCRIPTED fixtures and samples only (written by a test author, never used for a live decision): add support to
    each required "met" item from its own cited records, quoting the record heading (for dates) and the first line
    that shows one of the requirement's qualifiers, so scripted plans satisfy the recommendation contract."""
    out = []
    for req in requirements:
        req = dict(req)
        if req.get("required") and req.get("status") == "met" and "support" not in req:
            sup = []
            groups = qualifier_groups(req["requirement"])
            wanted = [CATEGORIES[cat][n] + _MEMBERS.get(n, []) + _EVIDENCE_EXTRA.get(n, [])
                      for g in groups for cat, names in g["categories"].items() for n in names]
            years = any("years" in g for g in groups)
            for ref in req.get("evidence_refs") or []:
                lines = [ln.strip(" -#*") for ln in profile.resolve(ref).text.splitlines() if ln.strip(" -#*")]
                pick = lines[:1]
                for pats in wanted:  # one line per qualifier the record shows
                    hit = next((ln for ln in lines if any(re.search(p, ln, re.I) for p in pats)), None)
                    if hit and hit not in pick:
                        pick.append(hit)
                if years:
                    dated = next((ln for ln in lines if _RANGE.search(ln)), None)
                    if dated and dated not in pick:
                        pick.append(dated)
                sup += [{"ref": ref, "passage": x[:MAX_PASSAGE]} for x in pick]
            req.update(support=sup, explanation="SCRIPTED: the quoted record covers this requirement.",
                       posting_alternative=None)
        out.append(req)
    return out


def with_support(profile, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """SCRIPTED plans only: ``scripted_support`` applied to every scripted recommend_posting step."""
    out = []
    for s in steps:
        if s.get("call") == "recommend_posting":
            s = {**s, "arguments": {**s["arguments"],
                                    "requirements": scripted_support(profile, s["arguments"].get("requirements") or [])}}
        out.append(s)
    return out
