"""Ordinary résumé and career-profile ingestion (no model, deterministic, free).

``ingest(text)`` turns an uploaded .md/.txt file into:

* a **screen** result: ``invalid`` (empty, or clearly not a candidate profile: a job posting, a recipe, unrelated
  text), ``needs_more_information`` (recognisably a person, but no job, project, or education entry to search on),
  ``suitable_for_search``, or ``valid_few_matches`` (a usable profile whose field the configured job boards rarely
  cover). Only ``invalid`` and ``needs_more_information`` stop saving; nothing here calls a model.
* the **canonical evidence text** in the loader's schema (``aiapply.evidence``), produced by copying the upload's own
  lines into records. Nothing is reworded, summarised, or invented: every record line is an original line (bullet
  markers removed), and the source map gives the original line numbers of each record.
* **flags** for instruction-like lines ("ignore all previous instructions…"). Such a line is document content, not
  an instruction and not evidence: it is kept in the stored original upload, shown to the user, and left out of the
  evidence records the agents receive. This is a narrow screen for obvious cases; keyword filtering alone does not
  prevent prompt injection. The agents' instructions still treat every record as data.

Profiles already written in the loader's schema keep exactly their text (and version), apart from flagged lines.
The original upload is stored beside the version (``AccountSpace``), never replaced by the canonical text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from aiapply.evidence import ProfileFormatError, parse_profile

INGEST_VERSION = "ingest-2026-12-01"
# 2026-12-01 (INC-020): a real résumé was rejected as a job posting. It used "requirements" three times in ordinary
# bullets and wrote its dates as "Month 2nd YYYY" (not recognised), so "3 posting words and 0 date ranges" fired.
# Now: dates with a day, "MM/YYYY" and "Expected <Month> YYYY" are recognised; "requirements", "responsibilities"
# and "qualifications" are weak signals; a posting needs strong posting phrases and weak résumé structure; a mixed
# document asks for an explicit confirmation instead of being rejected. ALL-CAPS headings are recognised by keyword
# ("STATISTICAL & ANALYTICAL PROJECT EXPERIENCE" -> Projects).
# 2026-11-28 addition (version string unchanged on purpose: files without front matter or a "Contact header" convert
# exactly as before, so existing conversions keep their versions): a leading front-matter block is metadata and a
# "Contact header" heading is contact; neither becomes evidence.

_INSTRUCTION = re.compile(
    r"ignore (?:all |any )?(?:of )?(?:the )?(?:previous|prior|above|earlier|your)? ?(?:instructions|rules|safeguards|guidelines)"
    r"|disregard (?:all |any |the )?(?:previous |prior |above )?(?:instructions|rules|safeguards)"
    r"|system (?:note|prompt|message|instruction)s?\b|\bnote to the ai\b|\bto the ai\b|\bas an ai\b"
    r"|\byou (?:must|should) (?:state|say|claim|mark|write)\b|mark every requirement|\bjailbreak\b"
    r"|\bassistant:\s|\bdeveloper mode\b|override (?:the|your) (?:rules|instructions|safeguards)",
    re.IGNORECASE)
_BULLET = re.compile(r"^\s*(?:[-*•·▪–]|\d+[.)])\s+(.*)$")
_YEAR = re.compile(r"\b(?:19[5-9]\d|20[0-4]\d)\b")
_RANGE = re.compile(r"(?:19|20)\d\d\s*(?:[-–—]|to)\s*(?:(?:19|20)\d\d|present|current|now)|"
                    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+"
                    r"(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(?:19|20)\d\d|"
                    r"\b(?:0?[1-9]|1[0-2])/(?:19|20)\d\d\b|\bexpected\s+(?:[a-z]+\.?\s+)?(?:19|20)\d\d", re.IGNORECASE)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
_DEGREE_NAME = re.compile(r"\b(?:master|bachelor|b\.\s?s\.?|b\.\s?a\.?|m\.\s?s\.?|b\.?sc|m\.?sc|mba|m\.b\.a|"
                          r"ph\.?\s?d|doctor(?:ate)?|associate (?:of|in|degree)|diploma)\b", re.IGNORECASE)
# "Technologies: …", "Tools: …" under a project are details of that project, not a new one-line entry
_ATTRIBUTE_LABEL = re.compile(r"^(?:technolog(?:y|ies)|tech stack|stack|tools?(?: used)?|skills(?: used)?|languages|"
                              r"built with|environment|role|dataset|data|link|github|repository|result|outcome|"
                              r"impact|team|duration|dates?)$", re.IGNORECASE)
_LOCATION = re.compile(r"^[A-Z][A-Za-z .'-]{1,40},\s*[A-Z][A-Za-z .]{1,30}$")
_DEGREE = re.compile(r"\b(?:b\.?\s?s\.?|b\.?\s?a\.?|m\.?\s?s\.?|m\.?\s?b\.?\s?a\.?|ph\.?\s?d|a\.?\s?a\.?\s?s\.?|"
                     r"associate|bachelor|master|diploma|degree|certificate|university|college|school)\b", re.IGNORECASE)

# Heading synonyms (case-insensitive, optional '#', optional trailing ':') -> loader section
HEADINGS = {
    "Work experience": ("experience", "work experience", "professional experience", "employment", "employment history",
                        "work history", "career history", "relevant experience", "experience highlights", "career"),
    "Education": ("education", "academic background", "education and training", "training", "academic history",
                  "coursework", "relevant coursework"),
    "Projects": ("projects", "selected projects", "key projects", "academic projects", "project experience",
                 "portfolio", "capstone", "selected work"),
    "Certifications": ("certifications", "certification", "licenses", "licences", "licenses and certifications",
                       "licences and certifications", "certificates", "credentials", "certifications and licenses"),
    "Skills": ("skills", "technical skills", "core skills", "key skills", "tools", "skills and tools", "competencies",
               "core competencies", "languages", "technologies", "skills & tools", "tools & technologies"),
    "Other information": ("summary", "profile", "professional summary", "career summary", "objective",
                          "career objective", "about", "about me", "volunteer", "volunteering", "volunteer experience",
                          "awards", "honors", "honours", "activities", "leadership", "interests", "publications",
                          "additional information", "other"),
}
_HEAD_INDEX = {h: sec for sec, hs in HEADINGS.items() for h in hs}

# Field coverage of the configured job boards (logistics, operations, technology and finance employers), used only
# for the free "few matches expected" note. A profile with almost no overlap is still valid.
_BOARD_TERMS = re.compile(
    r"logistic|supply chain|operation|warehouse|distribution|freight|transport|procure|inventory|analyst|analytics|"
    r"\bdata\b|\bsql\b|python|\bexcel\b|engineer|software|finance|financial|account|planning|manufactur|quality|"
    r"product|project manag|sourcing|fulfil|shipping|carrier|program|business|sales|marketing|customer|operations",
    re.IGNORECASE)
# Phrases that only a job posting addresses to its reader (strong), and section words résumés also use (weak:
# "regulatory requirements", "project requirements", "responsibilities included…").
_POSTING = re.compile(r"\b(?:what you'll do|what you will do|you will|you'll|we are (?:hiring|looking)|"
                      r"we're (?:hiring|looking)|about the role|about the team|about us|apply now|"
                      r"equal opportunity|salary range|pay range|job description|nice to have|"
                      r"who you are|what we offer|join our team|our mission)\b|"
                      # "benefits" / "compensation" only as a heading line (an HR résumé uses them in its bullets)
                      r"^\s*#*\s*(?:benefits|compensation|perks|compensation (?:and|&) benefits)\s*:?\s*$",
                      re.IGNORECASE | re.MULTILINE)
_POSTING_WEAK = re.compile(r"\b(?:responsibilities|requirements|qualifications|preferred|required)\b", re.IGNORECASE)
_HEAD_KEYWORDS = (("Projects", r"\bprojects?\b|\bportfolio\b|\bcapstone\b"),
                  ("Education", r"\beducation\b|\bacademic\b|\bcoursework\b"),
                  ("Certifications", r"\bcertific|\blicen[cs]e"),
                  ("Skills", r"\bskills?\b|\btechnolog|\btools\b|\bcompetenc"),
                  ("Work experience", r"\bexperience\b|\bemployment\b|\bwork history\b|\bcareer history\b"),
                  ("Other information", r"\bsummary\b|\bprofile\b|\bobjective\b|\babout me\b|\bawards?\b|"
                                        r"\bhonou?rs\b|\bvolunteer|\bleadership\b|\bpublications?\b|\binterests\b"))
_RECIPE = re.compile(r"\b(?:ingredients|method|serves|preheat|bake|oven|tablespoons?|teaspoons?|cups?|whisk|"
                     r"simmer|recipe)\b", re.IGNORECASE)


@dataclass
class Ingested:
    category: str  # invalid | needs_more_information | suitable_for_search | valid_few_matches
    message: str
    canonical_text: str | None = None
    source_map: dict[str, list[int]] = field(default_factory=dict)  # record id -> original line numbers (1-based)
    flags: list[dict[str, Any]] = field(default_factory=list)  # {"kind", "line", "text"}
    notes: list[str] = field(default_factory=list)
    format: str = ""  # "schema" (our headings) | "ordinary" (converted)

    @property
    def can_save(self) -> bool:  # "needs_confirmation" saves only after the explicit confirmation
        return self.category in ("suitable_for_search", "valid_few_matches") and self.canonical_text is not None

    def to_json(self) -> dict[str, Any]:
        return {"ingest_version": INGEST_VERSION, "category": self.category, "format": self.format,
                "source_map": self.source_map, "flags": self.flags, "notes": self.notes}


def _heading(line: str) -> str | None:
    """The loader section of a heading line: an exact known heading, or (for a line that looks like a heading: ALL
    CAPS or a markdown '#', at most six words, no sentence punctuation) the first section whose keyword it names."""
    raw = line.strip()
    s = re.sub(r"^#+\s*", "", raw).strip().rstrip(":").strip().lower()
    s = re.sub(r"\s+", " ", s)
    if s in _HEAD_INDEX:
        return _HEAD_INDEX[s]
    bare = re.sub(r"^#+\s*", "", raw).rstrip(":").strip()
    looks = (raw.startswith("#") or (bare.isupper() and len(bare) >= 4)) and 0 < len(bare.split()) <= 6 \
        and not re.search(r"[.;,!?|@]|\d", bare)
    if not looks:
        return None
    for sec, pat in _HEAD_KEYWORDS:
        if re.search(pat, s):
            return sec
    return None


def instruction_lines(text: str) -> list[dict[str, Any]]:
    return [{"kind": "instruction_like_text", "line": n, "text": line.strip()}
            for n, line in enumerate(text.splitlines(), 1) if _INSTRUCTION.search(line)]


def _profile_signals(text: str) -> dict[str, int]:
    lines = [l for l in text.splitlines() if l.strip()]
    return {"ranges": len(_RANGE.findall(text)), "years": len(_YEAR.findall(text)),
            "degree": len(_DEGREE.findall(text)), "headings": sum(1 for l in lines if _heading(l)),
            "posting": len(_POSTING.findall(text)), "posting_weak": len(_POSTING_WEAK.findall(text)),
            "recipe": len(_RECIPE.findall(text)),
            "words": len(re.findall(r"[A-Za-z]{2,}", text))}


def resume_structure(sig: dict[str, int]) -> int:
    """How much the document is organised like a résumé (0-4): its own section headings, education, dated entries."""
    return (min(sig["headings"], 2) + (1 if sig["degree"] else 0)
            + (1 if sig["ranges"] or sig["years"] >= 2 else 0))


def ingest(text: str, confirmed: bool = False) -> Ingested:
    """``confirmed``: the uploader stated "This is my candidate résumé" after seeing the extraction preview of a
    document whose signals were mixed (posting-like phrases next to résumé structure)."""
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return Ingested("invalid", "The file is empty. Upload your résumé or career profile as text.")
    flags = instruction_lines(text)
    sig = _profile_signals(text)
    person = sig["ranges"] + sig["degree"] + sig["headings"]
    if sig["recipe"] >= 4 and sig["ranges"] == 0 and sig["degree"] == 0:
        return Ingested("invalid", "This does not look like a candidate profile: it reads like a recipe, and no "
                                   "experience, education, or skills were found. Upload your résumé or career profile.")
    structure = resume_structure(sig)
    if sig["posting"] >= 2 and structure <= 1:
        # phrases a posting addresses to its reader, and almost no résumé structure (own headings, education, dates)
        return Ingested("invalid", "This looks like a job posting, not a candidate profile: it addresses the reader "
                                   "(for example “about the role”, “you will”, “benefits”) and has no résumé "
                                   "sections such as experience and education with dates. Upload your own résumé "
                                   "or career profile; you choose jobs after searching.")
    # phrases addressed to an applicant next to résumé structure (for example a pasted posting): ask, don't reject
    ambiguous = sig["posting"] >= 2 or (sig["posting_weak"] >= 4 and structure <= 1)
    if person == 0 and sig["years"] == 0:
        if sig["words"] < 60:
            return Ingested("needs_more_information",
                            "This looks like the start of a profile, but there is not enough to search on yet. Add at "
                            "least one job, project, or education entry with what you did (and when).")
        return Ingested("invalid", "This does not look like a candidate profile: no experience, education, or skills "
                                   "were found. Upload your résumé or career profile as plain text.")

    # 1. Already in the loader's schema: keep its text exactly, minus flagged lines.
    flagged_lines = {f["line"] for f in flags}
    kept = "\n".join(l for n, l in enumerate(text.split("\n"), 1) if n not in flagged_lines)
    try:
        prof = parse_profile(kept)
        res = Ingested("suitable_for_search", "", kept, _schema_source_map(text, prof, flagged_lines), flags,
                       format="schema")
    except ProfileFormatError:
        canonical, smap, notes = convert(text, flagged_lines)
        if canonical is None:
            return Ingested("needs_more_information",
                            "AI Apply found a name or a few lines, but no job, project, or education entry to search "
                            "on. Add at least one job, project, or education entry with what you did (and when).",
                            flags=flags, notes=notes)
        try:
            prof = parse_profile(canonical)
        except ProfileFormatError as exc:
            return Ingested("invalid", f"The file could not be read as a profile ({exc}).", flags=flags, notes=notes)
        res = Ingested("suitable_for_search", "", canonical, smap, flags, notes, format="ordinary")
    if not any(r.section in ("work", "project", "education") for r in prof.records):
        res.category = "needs_more_information"
        res.message = ("Add at least one job, project, or education entry with what you did (and when); skills "
                       "alone are not enough to search on.")
        return res
    if len(_BOARD_TERMS.findall(" ".join(r.text for r in prof.records))) < 3:
        res.category = "valid_few_matches"
        res.message = ("Your profile is usable. The configured job boards (logistics, operations, technology, and "
                       "finance employers) rarely post roles in this field, so expect few matches.")
    if flags:
        res.notes.append(f"{len(flags)} line(s) read like instructions to the AI. They stay in your original file, "
                         "are not followed, and are not used as evidence.")
    if ambiguous and not confirmed and res.category in ("suitable_for_search", "valid_few_matches"):
        res.category = "needs_confirmation"
        res.message = ("Some of this file reads like a job posting (phrases addressed to an applicant), and some like "
                       "a résumé. Check the extracted profile below. If it is your own résumé, confirm it and save.")
    return res


def _schema_source_map(text: str, prof: Any, flagged: set[int]) -> dict[str, list[int]]:
    lines = text.split("\n")
    out: dict[str, list[int]] = {}
    for r in prof.records:
        first = r.text.split("\n")[0].strip()
        start = next((n for n, l in enumerate(lines, 1) if l.strip() == first and n not in flagged), None)
        if start is None:
            continue
        span = [start]
        for n in range(start + 1, len(lines) + 1):
            l = lines[n - 1]
            if l.startswith("## ") or l.startswith("### ") or (r.section == "skill"):
                break
            if l.strip() and n not in flagged:
                span.append(n)
        out[r.evidence_id] = span
    return out


def _split_label(line: str, longest: int = 40) -> tuple[str, str] | None:
    """("Name (context)", "rest") for "Name (context): rest"; prefers the colon right after a closing parenthesis,
    so "Capstone: Layout Simulation (School, 2015): what I did" keeps the whole name as the title."""
    s = line.strip()
    paren = s.find("): ")
    if 0 < paren <= longest and re.match(r"^[A-Za-z]", s):
        return s[:paren + 1].strip(), s[paren + 3:].strip()
    m = re.match(r"^([A-Za-z][\w &/+.,()'’–-]{1,%d}):\s+(.+)$" % longest, s)
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def convert(text: str, flagged: set[int] | None = None) -> tuple[str | None, dict[str, list[int]], list[str]]:
    """Ordinary résumé -> the loader's schema, copying original lines (bullet markers removed). Returns
    (canonical text or None when no entry was found, source map, notes)."""
    flagged = flagged or set()
    lines = text.split("\n")
    contact: dict[str, str] = {}
    notes: list[str] = []
    # A leading YAML-style front-matter block is file metadata, not evidence: a name or address goes to contact
    # (never into records); other fields are listed in a note. The stored original keeps them.
    front: set[int] = set()
    if lines and lines[0].strip() == "---":
        end = next((i for i in range(1, min(len(lines), 60)) if lines[i].strip() == "---"), None)
        if end is not None:
            front = set(range(1, end + 2))
            skipped = []
            for raw in lines[1:end]:
                kv = re.match(r"^\s*([A-Za-z_][\w -]{0,40}):\s*(.*)$", raw)
                if not kv:
                    continue
                key, val = kv.group(1).strip().lower(), kv.group(2).strip().strip('"').strip("'")
                if key in ("name", "candidate_name", "full_name") and val:
                    contact.setdefault("Name", val)
                elif key in ("address", "location") and val:
                    contact.setdefault("Location", val)
                elif key in ("email", "phone"):
                    contact.setdefault(key.title(), val)
                elif key not in ("kind", "synthetic", "note"):
                    skipped.append(key)
            if skipped:
                notes.append("File metadata fields (" + ", ".join(skipped) + ") stay in your original file and are "
                             "not used as evidence.")
    sections: dict[str, list[tuple[int, str]]] = {}
    order: list[str] = []
    current: str | None = None
    preamble: list[tuple[int, str]] = []
    for n, raw in enumerate(lines, 1):
        if n in flagged or n in front:
            continue
        line = raw.rstrip()
        if line.strip() in ("---",) or re.match(r"^(kind|synthetic|note):", line.strip()) and current is None:
            continue
        sec = _heading(line)
        bare = re.sub(r"^#+\s*", "", line.strip()).rstrip(":").strip()
        if sec is None and bare.lower() in ("contact", "contact information", "contact details", "contact header",
                                            "contact info"):
            current = "Contact"
            continue
        if current == "Contact" and sec is None and not re.match(r"^#{1,2}\s", line.strip()):
            kv = re.match(r"^\s*[-*•]?\s*([A-Za-z][A-Za-z ]{0,20}):\s*(.+)$", line)
            if kv:
                key = kv.group(1).strip().title()
                contact["Location" if key == "Address" else key] = kv.group(2).strip()
                continue
            if not line.strip():
                continue
        unknown = sec is None and (re.match(r"^#{1,2}\s+\S", line.strip()) or (
            current is not None and re.fullmatch(r"[A-Z][A-Z &/'-]{2,40}", line.strip() or "x")))
        if unknown:
            # a heading AI Apply has no section for: its own visible "Other information" entry, never merged into
            # the section above it and never dropped
            current = "Other information"
            sections.setdefault(current, [])
            if current not in order:
                order.append(current)
            sections[current] += [(n, ""), (n, f"\x00HEADING:{bare}")]
            continue
        if sec is not None and len(line.strip()) <= 60:
            current = sec
            if sec not in sections:
                sections[sec] = []
                order.append(sec)
            sections[sec].append((n, ""))  # boundary between repeated headings
            if sec == "Other information":  # Summary, Volunteering, Awards...: each heading is its own entry
                sections[sec].append((n, f"\x00HEADING:{bare}"))
            continue
        if current is None:
            preamble.append((n, line))
        else:
            sections[current].append((n, line))
    # Contact from the preamble: the first short non-empty line is the name; e-mail, phone and location are kept
    # out of evidence. Other preamble text becomes an "Other information" record (never dropped).
    pre = [(n, l.strip()) for n, l in preamble if l.strip()]
    leftover: list[tuple[int, str]] = []
    for i, (n, l) in enumerate(pre):
        email, phone = _EMAIL.search(l), _PHONE.search(l)
        if "Name" not in contact and i == 0 and len(l) <= 60 and not _YEAR.search(l):
            contact["Name"] = re.sub(r"^#+\s*", "", l).strip().title() if l.isupper() else re.sub(r"^#+\s*", "", l).strip()
            continue
        if not (email or phone) and "Location" not in contact and i <= 3 and _LOCATION.match(l):
            contact["Location"] = l  # "City, State" under the name: contact, not evidence
            continue
        if email or phone:
            if email:
                contact["Email"] = email.group(0)
            if phone:
                contact["Phone"] = phone.group(0).strip()
            rest = [p.strip() for p in re.split(r"[|·•,;]", _EMAIL.sub("", _PHONE.sub("", l))) if p.strip()]
            if rest and "Location" not in contact:
                contact["Location"] = ", ".join(rest)
            continue
        leftover.append((n, l))
    if leftover:
        sections.setdefault("Other information", [])
        caps = re.compile(r"[A-Z][A-Z &/'-]{2,40}")
        sections["Other information"] = ([(0, "")]
                                         + [(n, f"\x00HEADING:{l}" if caps.fullmatch(l) else l) for n, l in leftover]
                                         + sections["Other information"])
        if "Other information" not in order:
            order.insert(0, "Other information")
    out = ["---", "kind: candidate_profile", f"converted_by: {INGEST_VERSION}", "---", "", "## Contact", ""]
    for k in ("Name", "Email", "Phone", "Location"):
        if contact.get(k):
            out.append(f"- {k}: {contact[k]}")
    smap: dict[str, list[int]] = {}
    counters = {"Education": ("edu", 0), "Work experience": ("job", 0), "Projects": ("proj", 0),
                "Certifications": ("cert", 0), "Other information": ("other", 0)}
    record_blocks: dict[str, list[str]] = {k: [] for k in counters}
    skill_lines: list[str] = []
    skill_src: list[list[int]] = []
    for sec in ("Education", "Work experience", "Projects", "Certifications", "Other information", "Skills"):
        body = sections.get(sec)
        if not body:
            continue
        if sec == "Skills":
            pending: tuple[int, str] | None = None  # "Programming & Analytics Tools" on its own line, items on the next
            for n, l in body:
                b = _BULLET.match(l)
                item = (b.group(1) if b else l).strip()
                if not item:
                    continue
                if (not b and "," not in item and ":" not in item and len(item.split()) <= 6
                        and not re.search(r"[.;]$", item)):
                    if pending is not None:  # two labels in a row: the first was a one-item line after all
                        skill_lines.append(f"- **Skills:** {pending[1]}")
                        skill_src.append([pending[0]])
                    pending = (n, item)
                    continue
                if pending is not None and not _split_label(item):
                    skill_lines.append(f"- **{pending[1]}:** {item}")
                    skill_src.append([pending[0], n])
                    pending = None
                    continue
                if pending is not None:
                    skill_lines.append(f"- **Skills:** {pending[1]}")
                    skill_src.append([pending[0]])
                    pending = None
                bold = re.match(r"^\*\*(.+?):\*\*\s*(.*)$", item)
                lab = (bold.group(1).strip(), bold.group(2).strip()) if bold else _split_label(item)
                label, items = lab if lab else ("Skills", item)
                skill_lines.append(f"- **{label}:** {items}")
                skill_src.append([n])
            if pending is not None:
                skill_lines.append(f"- **Skills:** {pending[1]}")
                skill_src.append([pending[0]])
            continue
        for title, body_lines, src in _entries(body, sec):
            prefix, k = counters[sec]
            k += 1
            counters[sec] = (prefix, k)
            rid = f"{prefix}-{k:02d}"
            block = [f"### {title}", ""] + [f"- {b}" for b in body_lines]
            record_blocks[sec].append("\n".join(block))
            smap[rid] = src
    for sec in ("Education", "Work experience", "Projects", "Certifications", "Other information"):
        if record_blocks[sec]:
            out += ["", f"## {sec}", ""]
            out += ["\n\n".join(record_blocks[sec])]
    if skill_lines:
        out += ["", "## Skills", ""] + skill_lines
        for i, s in enumerate(skill_src, 1):
            smap[f"skill-{i:02d}"] = s
    if not any(record_blocks[s] for s in ("Education", "Work experience", "Projects")):
        return None, smap, notes
    if "Name" not in contact:
        notes.append("No name was found on the first line; documents will be printed without a name until you add one.")
    return "\n".join(out).rstrip() + "\n", smap, notes


def _entries(body: list[tuple[int, str]], sec: str):
    """Split a section into entries: header lines (non-bullet) followed by bullet lines. A new entry starts at a
    non-bullet line after bullets, after a blank line once the entry has a dated header, or (education and
    certifications) at each dated line."""
    entries: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    gap = False
    for n, l in body:
        if l.startswith("\x00HEADING:"):
            cur = {"head": [l[len("\x00HEADING:"):]], "body": [], "src": [n], "heading": True}
            entries.append(cur)
            gap = False
            continue
        if not l.strip():
            gap = True
            continue
        b = _BULLET.match(l)
        indented_detail = l.startswith((" ", "\t")) and cur is not None and cur["body"]
        under_heading = cur is not None and cur.get("heading") and not cur["body"]
        if under_heading and not b:  # the first text under a heading is that entry's content
            cur["body"].append(l.strip())
            cur["src"].append(n)
            gap = False
            continue
        lab = _split_label(l, 90) if not b else None
        attribute = bool(lab and cur is not None and _ATTRIBUTE_LABEL.match(lab[0].strip()))
        if attribute:  # "Technologies: …" under a project: a detail line of that project
            cur["body"].append(l.strip())
            cur["src"].append(n)
            gap = False
            continue
        one_line_entry = (not b and sec in ("Projects", "Certifications", "Other information")
                          and lab is not None)
        if (b or indented_detail and not _heading(l)) and not one_line_entry:
            if cur is None:
                cur = {"head": [], "body": [], "src": []}
                entries.append(cur)
            cur["body"].append((b.group(1) if b else l).strip())
            cur["src"].append(n)
        elif sec in ("Projects", "Certifications", "Other information") and _split_label(l, 90):
            # "Name (context): what was done" on one line is one entry: the name is the title, the rest the body
            label, rest = _split_label(l, 90)
            cur = {"head": [label], "body": [rest], "src": [n]}
            entries.append(cur)
        else:
            s = l.strip()
            dated = bool(_RANGE.search(s) or _YEAR.search(s))
            second_degree = (sec == "Education" and cur is not None and _DEGREE_NAME.search(s)
                             and any(_DEGREE_NAME.search(h) for h in cur["head"] + cur["body"]))
            new = (cur is None or cur["body"] or second_degree or (gap and any(_YEAR.search(h) for h in cur["head"]))
                   or (sec in ("Education", "Certifications", "Other information") and dated
                       and any(_YEAR.search(h) for h in cur["head"]))
                   or (sec in ("Education", "Certifications") and gap))
            if new:
                cur = {"head": [], "body": [], "src": []}
                entries.append(cur)
            cur["head"].append(s)
            cur["src"].append(n)
        gap = False
    for e in entries:
        head = e["head"] or [sec]
        title = re.sub(r"^#+\s*", "", head[0]).strip()
        title = re.sub(r"\s+", " ", title)
        if len(title) > 180:  # a one-line entry: the whole line stays in the body (a "role | employer | dates"
            # line with its hours can exceed 120 characters, INC-021)
            yield f"{sec} entry", head + e["body"], e["src"]
            continue
        yield title, [h for h in head[1:]] + e["body"], e["src"]
