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
                       r"^you\s*:$|what you bring|what we require|we require|"
                       r"you(?:'|’)ll bring|you will bring|bring to the (?:role|team|table)|what we look for|"
                       r"we(?:'|’)re looking for|we are looking for)",
                       re.IGNORECASE)
LOCATION = re.compile(r"relocat|commut|\blocal to\b|on-?site|onsite|in-office|in office|in the office|in an office|"
                      r"in-?person|hybrid|based in|work location|located in|live in|reside|anywhere in the (?:country|"
                      r"u\.?s\.?|united states)|situated", re.IGNORECASE)
_PREF = re.compile(r"(preferred|bonus|nice[- ]to[- ]have|a plus|is a plus|desired|plusses|pluses|optional)", re.IGNORECASE)
_STOP = {"and", "the", "for", "with", "you", "your", "our", "are", "have", "has", "will", "can", "who", "that", "this",
         "from", "into", "such", "including", "include", "etc", "other", "related", "able", "ability", "strong", "years",
         "year", "experience", "demonstrated", "proven", "working", "work", "knowledge", "understanding", "skills",
         "skill", "solid", "excellent", "good", "great", "deep", "plus", "least", "equivalent", "relevant", "similar",
         "required", "preferred", "must", "should", "like", "tools", "e.g", "within", "across", "using"}


_CONCRETE = re.compile(
    r"\d+\s*\+?\s*(?:years|yrs)|degree|bachelor|master|ph\.?d|certif|licen[cs]e|clearance|citizen|itar|authoriz|"
    r"eligib|\bsql\b|python|\bexcel\b|tableau|power ?bi|\bsas\b|\br\b|\(required\)|experience (?:with|in|of|working with)|"
    r"expertise|proficien|knowledge of|understanding of|familiar|economics|procurement|modeling|modelling|programming|"
    r"analytics|statistic|accounting|finance|travel|relocat|on-?site|shift|lift|"
    # an explicit statement of prior use is a concrete capability whatever the topic (2026-11-28; the saved DashMart
    # bullet "You are AI native. ... have used AI tools like Claude, Cursor, Gemini ... to enhance ... your workflows")
    r"\bha(?:ve|s) used\b|experience using|hands-on (?:use|experience)|tools? (?:like|such as)",
    re.IGNORECASE)
_SOFT = re.compile(
    r"mindset|attitude|self-?starter|self-?motivated|motivated|attention to detail|teamwork|team player|relationship|"
    r"curious|adapt|feedback|problem[- ]solv|organi[sz]ational|energized|passion|ownership|communicat|ambigu|"
    r"fast-paced|growth|emotional intelligence|collaborat|integrity|influence|instinct|thrive|enthusias",
    re.IGNORECASE)


def bare_evidence_ids(ids: list[str], version: str) -> tuple[list[str], str]:
    """Accept bare IDs ('job-01') or full refs of the loaded profile version ('pv-…:job-01'); a ref for another
    profile version is refused (it may name a different record)."""
    out, wrong, empty, answers = [], [], 0, []
    for i in ids or []:
        i = str(i or "").strip()
        if not i:
            empty += 1
        elif i.startswith("ae:"):
            answers.append(i)  # a saved answer, not a profile record: it is never looked up here
        elif ":" in i:
            ver, _, eid = i.partition(":")
            if ver != version:
                wrong.append(i)
            else:
                out.append(eid)
        else:
            out.append(i)
    problems = []
    if empty:
        problems.append(f"{empty} empty evidence ID(s) were given")
    if answers:
        problems.append(f"{answers} are saved answers, not profile records; saved answers are supplied separately "
                        "(as additional_evidence, with their question) and are cited by those refs directly")
    if wrong:
        problems.append(f"references {wrong} name a different profile version than the loaded one ({version})")
    if problems:
        return out, "; ".join(problems) + ". Ask for profile records by bare IDs such as 'job-01' or refs of this version."
    return out, ""


def item_preferred(line: str) -> bool:
    """True when a posting item as a whole is marked preferred: the marker is in its first sentence (outside a
    multi-word parenthesis). A marker in a later sentence ("... Logistics experience is a plus.") or inside a longer
    parenthesis ("(Snowflake preferred)") qualifies only part of the item, which stays as listed. Used by both the
    gate and the display."""
    first = re.split(r"(?<=[.!?])\s+", (line or "").strip(), maxsplit=1)[0]
    first = re.split(r";", first, maxsplit=1)[0]  # "3D CAD; Siemens NX preferred": only the later clause is preferred
    first = re.sub(r"\([^)]*\s[^)]*\)", "", first)
    return bool(_PREF.search(first))


def is_material(bullet: str) -> bool:
    """A concrete qualification (experience, knowledge, credential, condition), not a trait or attitude. Judged per
    sentence (revised 2026-11-28): a bullet is material when at least one of its sentences states something concrete
    without trait wording, so a concrete requirement is not ignored because a neighbouring sentence describes a trait
    ("You are AI native. You ... have used AI tools like ..."). A sentence mixing both stays non-material."""
    sentences = [x for x in re.split(r"(?<=[.!?])\s+", (bullet or "").strip()) if x]
    return any(_CONCRETE.search(x) and not _SOFT.search(x) for x in sentences or [bullet or ""])


def listed_as_preferred(requirement: str, posting_text: str) -> str | None:
    """The preferred heading of the posting item this requirement text corresponds to, when the posting lists it
    under a preferred heading (or marks the item preferred) and no required item matches it as well. A fact from the
    posting's own structure, used to keep an assessment consistent with it; never a qualification judgment."""
    rk = _kw(requirement)
    if len(rk) < 2:
        return None
    best: tuple[int, str | None, str] | None = None
    for kind, heading, item in posting_items(posting_text):
        n = len(rk & _kw(item))
        k = "preferred" if (kind == "preferred" or item_preferred(item)) else kind
        if best is None or n > best[0] or (n == best[0] and k == "required"):
            best = (n, k, heading)
    if best and best[1] == "preferred" and best[0] >= max(2, (len(rk) + 1) // 2):
        return best[2] or "preferred"
    return None


def _kw(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z][a-z0-9+#]*", (text or "").lower()) if len(w) > 2 and w not in _STOP}


_DUTY_HEAD = ("you will", "you'll", "what you will do", "what you'll do", "responsibilities", "in this role",
              "the role", "day to day", "day-to-day", "your impact", "duties", "what you'll be doing",
              "what you will be doing", "core responsibilities", "key responsibilities", "job responsibilities",
              "primary responsibilities", "the impact you will have", "the impact you'll have", "your impact will")
_BULLET = re.compile(r"^(?:[-*•·]|\d+[.)])\s+(.*)$")
CATEGORIES = ("required", "preferred", "duty")
# A neutral sub-heading names a topic, not a requirement type ("Hard Skills", "Technical skills", "Education",
# "Tools & systems"). Under a typed section it keeps the parent's type; on its own it states no type.
_NEUTRAL_HEAD = re.compile(
    r"^(?:(?:hard|soft|technical|tech|core|key|functional|interpersonal|people|leadership|domain|analytical|business|"
    r"communication|professional|personal|general|other|additional)\s+)?"
    r"(?:skills?|skill ?set|competenc(?:y|ies)|abilities|knowledge|tools?|tools (?:and|&) (?:systems|technologies)|"
    r"systems|software|technolog(?:y|ies)|tech stack|education|certifications?|licen[cs]es?|languages?|experience|"
    r"background|traits|attributes|qualities)$", re.IGNORECASE)
# A heading that clearly closes the qualification part of a posting (company, pay, benefits, legal notices).
_END_HEAD = re.compile(
    r"^(?:about\b|who we are|why\b|life at|our\b|benefits|perks|compensation|salary|pay\b|total rewards|"
    r"(?:the )?annual base|us salary|equal|commitment to|accommodation|data privacy|global data privacy|"
    r"protecting yourself|fraudulent|belonging|flexible working|diversity|this is an authentic|to learn more|"
    r"see below|we expect this position|li-|[-$])", re.IGNORECASE)
# A neutral sub-heading that names traits ("Soft Skills", "Interpersonal skills"): its bullets keep the section's type
# but are traits, which the existing materiality policy never treats as hard requirements (see is_material).
_TRAIT_HEAD = re.compile(r"(?:^|> )(?:soft|interpersonal|people|personal)\s+skills?\b|(?:^|> )(?:traits|attributes|qualities)$",
                         re.IGNORECASE)
# Kinds an item can have: "required", "preferred", "duty"; "review" (under a heading the code cannot classify that
# follows a required section, so it may still be a requirement: shown for review, never silently dropped); None.
ITEM_KINDS = ("required", "preferred", "duty", "review")


def _clean_heading(line: str) -> str:
    return re.sub(r"[#*_:]+", " ", line or "").strip()


def heading_kind(line: str) -> str | None:
    """The kind a posting heading states: "required" (the headings whose bullets gate preparation as stated hard
    requirements), else "preferred", else "duty" (what the job involves, not a qualification), else "neutral" (a
    topic sub-heading such as "Hard Skills"), else "end" (company, pay, benefits, notices), else None (unknown)."""
    h = _clean_heading(line).lower().replace("’", "'")
    if _REQ_HEAD.search(line or "") and not _PREF.search(line or ""):
        return "required"
    if _PREF.search(line or ""):
        return "preferred"
    if any(h.startswith(k) for k in _DUTY_HEAD):
        return "duty"
    if _NEUTRAL_HEAD.match(h):
        return "neutral"
    if _END_HEAD.match(h):
        return "end"
    return None


def posting_items(text: str) -> list[tuple[str | None, str, str]]:
    """(item kind, heading, item) for every bullet of the posting text. A non-bullet line of up to 70 characters
    is a heading. This one walk is used both for the gate (stated_hard_requirements) and for the UI's grouping
    hints, so the two cannot place an item under different headings.

    * A typed heading (required, preferred, duty) starts a section of that type.
    * A neutral sub-heading ("Hard Skills", "Soft Skills", "Education") keeps the enclosing section's type, so
      "Requirements > Hard Skills > bullets" stays required and "Preferred qualifications > Hard Skills" preferred.
    * A closing heading (About us, Benefits, Salary, notices) ends the section.
    * Any other heading after a required section is ambiguous: its bullets get kind "review" (they may be
      requirements; they are shown and reported, not dropped). Elsewhere an unknown heading states no type (None).
    The reported heading is the parent's followed by the sub-heading ("Requirements > Hard Skills")."""
    out: list[tuple[str | None, str, str]] = []
    section, parent, kind, heading = None, "", None, ""
    pending_bullet = False
    for raw in (text or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if re.fullmatch(r"[-*•·]", line):
            # 2026-11-29 (Figure AI posting): a bullet mark alone on its line; the item text is on the next line
            pending_bullet = True
            continue
        bullet = _BULLET.match(line)
        if pending_bullet and not bullet:
            pending_bullet = False
            out.append((kind, heading, line))
            continue
        pending_bullet = False
        if not bullet:
            if len(line) <= 70:
                hk, name = heading_kind(line), _clean_heading(line)
                if hk in CATEGORIES:
                    section, parent, kind, heading = hk, name, hk, name
                elif hk == "neutral":
                    kind = section
                    heading = f"{parent} > {name}" if section else name
                elif hk == "end":
                    section, parent, kind, heading = None, "", None, name
                else:  # unknown heading
                    kind = "review" if section == "required" else None
                    heading = f"{parent} > {name}" if kind == "review" else name
                    if section != "required":
                        section, parent = None, ""
            continue
        out.append((kind, heading, bullet.group(1).strip()))
    return out


def stated_hard_requirements(text: str) -> list[str]:
    """Bullet lines stated as required in the posting text."""
    return [item for kind, _, item in posting_items(text)
            if ("(required)" in item.lower() or (kind == "required" and not item_preferred(item)))
            and not is_application_instruction(item)]


def review_lines(text: str) -> list[str]:
    """Material bullet lines under an ambiguous heading after a required section (kind "review"): possibly
    requirements, so they must be classified by a person or covered by the assessment, never silently ignored."""
    return [item for kind, heading, item in posting_items(text)
            if kind == "review" and "(required)" not in item.lower() and not item_preferred(item) and is_material(item)
            and not _TRAIT_HEAD.search(heading)]


def requirement_category(req: dict[str, Any]) -> str:
    """The classification preparation uses: a recorded category (from a correction), else required / preferred from
    the assessment's own flag. Only "required" can block eligibility."""
    cat = req.get("category")
    if cat in CATEGORIES:
        return cat
    return "required" if req.get("required") else "preferred"


def material_hard_requirements(text: str) -> list[str]:
    """Stated hard requirements that are concrete qualifications: not traits (is_material), and not listed under a
    trait sub-heading such as "Requirements > Soft Skills"."""
    return [item for kind, heading, item in posting_items(text)
            if ("(required)" in item.lower() or (kind == "required" and not item_preferred(item)))
            and is_material(item) and not _TRAIT_HEAD.search(heading)]


def unassessed_hard_requirements(text: str, requirements: list[dict[str, Any]]) -> list[str]:
    material = set(material_hard_requirements(text))
    return [b for b in _uncovered(stated_hard_requirements(text), requirements) if b in material]


def unassessed_review_lines(text: str, requirements: list[dict[str, Any]]) -> list[str]:
    """Review lines (see review_lines) that no assessed requirement covers."""
    return _uncovered(review_lines(text), requirements)


def _uncovered(bullets: list[str], requirements: list[dict[str, Any]]) -> list[str]:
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
    return [bt for b, bt in enumerate(bullets) if b not in used_b]


_APPLICATION = re.compile(
    r"(\b(include|submit|attach|send|upload|provide|share|link)\b[^.;]{0,60}\b(portfolio|cover letter|r[eé]sum[eé]|"
    r"\bcv\b|writing samples?|work samples?|code samples?|transcripts?|references|links? to your work|github)\b"
    r"|\bwith your application\b|\bin your application\b|\bwhen you apply\b)", re.IGNORECASE)


def is_application_instruction(text: str) -> bool:
    """What to send with an application (a portfolio, cover letter, work samples), not a qualification. Kept as an
    application requirement to address later; never evidence that the candidate lacks something (2026-11-30)."""
    return bool(_APPLICATION.search(text or ""))


FIT_POLICY = "fit-2026-11-30"
FIT_CATEGORIES = ("strong", "reasonable", "stretch")
LEGACY_FIT = {"moderate": "reasonable", "partial": "stretch"}
_LEGAL_PREREQ = re.compile(
    r"citizen\w*|\bu\.?s\.? persons?\b|\bsecurity clearance\b|\bclearance\b|\bwork authori[sz]\w*|"
    r"\bauthori[sz]ed to work\b|\bitar\b|\bexport[- ]control\w*|\bvisa sponsorship\b|"
    r"\bvalid\b[^.;]{0,40}\blicen[cs]e\b|\blicensed (?:as|to practice)\b", re.IGNORECASE)
_TRAVEL_ITEM = re.compile(r"\btravel\w*", re.IGNORECASE)


def is_legal_prerequisite(text: str) -> bool:
    """A legal or licensing prerequisite (citizenship, U.S.-person status, clearance, work authorization, export
    control, a legally required licence). Never inferred; unknown stays pending. Ordinary certifications and employer
    preferences are not legal prerequisites."""
    return bool(_LEGAL_PREREQ.search(text or ""))


def _open(r: dict[str, Any]) -> bool:
    return bool(r.get("required")) and r.get("status") in UNRESOLVED and not is_application_instruction(r.get("requirement", ""))


def fit_gaps(requirements: list[dict[str, Any]]) -> list[str]:
    """Hard requirements the assessment records as not established or contradicted that are ordinary experience,
    skill, tool or credential gaps (fit-2026-11-30): disclosed with the match, never a bar to showing or preparing it."""
    return [r["requirement"] for r in requirements or [] if _open(r) and not is_legal_prerequisite(r.get("requirement", ""))
            and not (r.get("status") == "not_established" and _TRAVEL_ITEM.search(r.get("requirement", "")))]


def to_confirm(requirements: list[dict[str, Any]]) -> list[str]:
    """Unknown conditions only the candidate can confirm that do not bar preparation (travel): pending, not absent."""
    return [r["requirement"] for r in requirements or [] if _open(r) and r.get("status") == "not_established"
            and _TRAVEL_ITEM.search(r.get("requirement", "")) and not is_legal_prerequisite(r.get("requirement", ""))]


def unresolved_mandatory(requirements: list[dict[str, Any]], unassessed: list[str] | None = None) -> list[str]:
    """What blocks a match and preparation (fit-2026-11-30): an unknown or contradicted legal/licensing prerequisite,
    a "met" claim whose support was not shown, and stated hard requirements not yet assessed. Ordinary gaps
    (fit_gaps) and unknown travel (to_confirm) are disclosed instead."""
    out = [r["requirement"] for r in requirements or [] if _open(r) and is_legal_prerequisite(r.get("requirement", ""))]
    # a "met" claim whose quoted support did not show its qualifier is no longer a blocker: current_state records it
    # as not established ("support not shown") and it is disclosed as a gap (fit-2026-11-30)
    out += [f"{r['requirement']} (support not shown)" for r in requirements or []
            if r.get("required") and r.get("status") == "met" and r.get("support_shown") is False
            and is_legal_prerequisite(r.get("requirement", ""))]
    return out + [f"not yet assessed: {u}" for u in unassessed or []]


def reject_unsupported_claims(requirements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A required item the Scout recorded as met but whose quoted support did not show it (after the one reminder) is
    not treated as met anywhere: it becomes not_established with a note, so it is a disclosed gap, never a claim."""
    out = []
    for r in requirements or []:
        if r.get("required") and r.get("status") == "met" and r.get("support_shown") is False:
            r = {**r, "status": "not_established", "support_not_shown": True,
                 "note": "claimed as met, but the quoted evidence did not show it"}
        elif r.get("required") and r.get("status") == "candidate_confirmed" and r.get("support_shown") is False:
            # memory scope (2026-11-30): the cited answer does not state this; unknown, never a "no"
            r = {**r, "status": "not_established", "support_not_shown": True,
                 "note": "cited a saved answer that does not state this"}
        out.append(r)
    return out


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def current_state(disposition: str, requirements: list[dict[str, Any]], unassessed: list[str] | None,
                  corrections: list[dict[str, Any]], posting_text: str | None = None) -> dict[str, Any]:
    """A job's current state: the historical assessment with later corrections applied (the original is unchanged).

    With the saved posting text, stated hard requirements are re-read with the current heading walk (the same one the
    display uses) and added to the recorded "not yet assessed" list; recorded items are never dropped. Lines under an
    ambiguous heading after a required section are returned as "review" (shown for a person to classify; they do
    not gate, because the posting does not state that they are required).

    A recommended job with an unresolved hard requirement is not eligible ("held") unless a correction records
    another disposition (needs_answer when a focused question could resolve it, skipped when clearly unqualified)."""
    reqs = [dict(r) for r in requirements or []]
    pending_unassessed = list(unassessed or [])
    review: list[str] = []
    if posting_text:
        pending_unassessed += [u for u in unassessed_hard_requirements(posting_text, reqs) if u not in pending_unassessed]
        review = unassessed_review_lines(posting_text, reqs)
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
            hit.pop("support_shown", None)  # a reviewed correction replaces the unsupported claim
        else:
            reqs.append(new)
            covered = lambda u: (_norm(u)[:40] == _norm(c["requirement"])[:40]  # noqa: E731
                                 or len(_kw(u) & _kw(c["requirement"])) >= 3)
            pending_unassessed = [u for u in pending_unassessed if not covered(u)]
            review = [u for u in review if not covered(u)]
    reqs = reject_unsupported_claims(reqs)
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
            "corrections": corrections, "review": review, "gaps": fit_gaps(reqs), "to_confirm": to_confirm(reqs)}
