"""Candidate evidence loader.

Turns one Markdown candidate profile into:

* ``contact``  - the ``## Contact`` bullets. Kept out of the evidence records
  and out of the version hash. Never include it in model input.
* ``records``  - one ``EvidenceRecord`` per ``###`` heading in Education,
  Work experience, Projects, and Certifications (optional), plus one per bold-labelled Skills bullet.
  IDs are ``edu-01``, ``job-01``, ``proj-01``, ``cert-01``, ``skill-01`` ... numbered in
  file order within each section.
* ``version``  - ``pv-`` + the first 16 hex characters of a SHA-256 over the
  canonical records (ID, section, title, text).

Why a (version, ID) pair is unambiguous: IDs are positional, so ``proj-02``
can point to a different project after an edit. Because the version hashes
every record's ID *and* text, any edit that changes what an ID points to also
changes the version. ``EvidenceRef("pv-...", "proj-02")`` therefore names
exactly one record text, and ``CandidateProfile.resolve`` refuses a reference
from another version instead of silently returning the wrong record.

Normalization (so the same profile gives the same version everywhere):
Python's universal-newline reading turns CRLF into LF, a UTF-8 BOM is
dropped, trailing spaces are stripped from each line, and blank lines at
the start and end of a record are dropped. Nothing else is normalized.
Any change to wording, numbers, order, or headings changes the version.

Adapted from retrieval.py in kzarkamanaya/resume-agent-demo @ d74eb84
(heading-based splitting, contact separation, positional ID prefixes).
Differences: unknown, duplicate, or stray sections are errors rather than
being silently dropped or overwritten; a contact name, phone, or email found
inside evidence is an error; the profile carries a content version; no TF-IDF retrieval.

Standard library only. Reads the profile; never writes it.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Any
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROFILE_PATH = REPO_ROOT / "data" / "candidate" / "synthetic_candidate.md"

# Bump if the canonical form below changes, so old and new hashes never collide.
_CANONICAL_SCHEMA = "aiapply-evidence-v1"

_FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_H3_RE = re.compile(r"^###\s+(.+?)\s*$")
_SKILL_RE = re.compile(r"^-\s+\*\*(.+?):\*\*\s*(.*)$")

CONTACT_SECTION = "Contact"
# "## heading" -> (section label on records, ID prefix)
RECORD_SECTIONS = {
    "Education": ("education", "edu"),
    "Work experience": ("work", "job"),
    "Projects": ("project", "proj"),
    "Certifications": ("certification", "cert"),
    # Summaries, volunteering, awards and other text from an ordinary résumé (aiapply/ingest.py). Kept as the
    # candidate's own words, never dropped; a profile without it keeps exactly its previous records and version.
    "Other information": ("other", "other"),
}
SKILLS_SECTION = "Skills"
KNOWN_SECTIONS = {CONTACT_SECTION, SKILLS_SECTION, *RECORD_SECTIONS}
# Contact values that must never appear verbatim inside an evidence record.
IDENTIFYING_CONTACT_KEYS = {"name", "phone", "email"}


class ProfileFormatError(ValueError):
    """The profile does not have the structure this loader requires."""


@dataclass(frozen=True)
class EvidenceRecord:
    evidence_id: str
    section: str
    title: str
    text: str


@dataclass(frozen=True)
class EvidenceRef:
    """A saved pointer to one record in one profile version."""

    profile_version: str
    evidence_id: str

    def __str__(self) -> str:
        return f"{self.profile_version}:{self.evidence_id}"

    @classmethod
    def parse(cls, value: str) -> "EvidenceRef":
        version, sep, evidence_id = value.partition(":")
        if not sep or not version or not evidence_id:
            raise ValueError(f"evidence reference must look like 'pv-...:job-01', got {value!r}")
        return cls(version, evidence_id)


@dataclass(frozen=True)
class CandidateProfile:
    version: str
    records: tuple[EvidenceRecord, ...]
    contact: dict[str, str]
    metadata: dict[str, str]

    def ids(self) -> list[str]:
        return [r.evidence_id for r in self.records]

    def get(self, evidence_id: str) -> EvidenceRecord:
        for record in self.records:
            if record.evidence_id == evidence_id:
                return record
        m = _ITEM_ID.fullmatch(evidence_id or "")
        if m:  # one line of a record, with the record's context and qualifications (see line_context)
            parent = self.get(m.group(1))
            lines = record_lines(parent)
            n = int(m.group(2))
            if 1 <= n <= len(lines):
                context = [f"- {x}" for x in line_context(parent, lines, n)]
                return EvidenceRecord(evidence_id, parent.section, parent.title, "\n".join(
                    [f"### {parent.title}", ""]
                    + (["Context from the same record (qualifies the selected line):"] + context + [""] if context else [])
                    + [f"Selected line ({evidence_id}):", f"- {lines[n - 1]}"]))
        raise KeyError(f"no evidence record {evidence_id!r} in profile {self.version}")

    def items(self, evidence_id: str) -> list[tuple[str, str]]:
        """The addressable lines of one record: (``<record id>.<n>``, line text), in the record's order."""
        return [(f"{evidence_id}.{n}", x) for n, x in enumerate(record_lines(self.get(evidence_id)), 1)]

    def evidence_with_items(self) -> list[dict[str, Any]]:
        """The Preparer's and Judge's view (model input; never contact fields): each record, and for a record with
        two or more lines each line with its own ref, so a single accomplishment can be selected, cited and
        reviewed. The record's text is then given only through its lines (no duplication)."""
        out = []
        for r in self.records:
            lines = record_lines(r)
            row: dict[str, Any] = {"evidence_id": r.evidence_id, "section": r.section, "title": r.title,
                                   "ref": str(self.ref(r.evidence_id))}
            if len(lines) >= 2:
                row["lines"] = [{"ref": f"{self.version}:{i}", "text": t} for i, t in self.items(r.evidence_id)]
            else:
                row["text"] = r.text
            out.append(row)
        return out

    def ref(self, evidence_id: str) -> EvidenceRef:
        self.get(evidence_id)  # raises if unknown
        return EvidenceRef(self.version, evidence_id)

    def resolve(self, ref: EvidenceRef | str) -> EvidenceRecord:
        """Return the record a saved reference points to.

        Raises if the reference belongs to a different profile version. This
        only proves that the cited record *exists*. Whether its text supports a
        claim is a separate check, which the later judge performs.
        """
        if isinstance(ref, str):
            ref = EvidenceRef.parse(ref)
        if ref.profile_version != self.version:
            raise LookupError(
                f"reference {ref} was made against profile {ref.profile_version}, "
                f"but the loaded profile is {self.version}"
            )
        return self.get(ref.evidence_id)

    def evidence_for_model(self) -> list[dict[str, str]]:
        """The only profile view meant for model input. It never includes contact fields."""
        return [
            {"evidence_id": r.evidence_id, "section": r.section, "title": r.title, "text": r.text}
            for r in self.records
        ]


# --- addressable lines --------------------------------------------------------

_ITEM_ID = re.compile(r"((?:edu|job|proj|cert|other)-\d+)\.(\d+)")
_CONTEXT_YEAR = re.compile(r"\b(?:19|20)\d\d\b")  # a record's first line with a year: institution or dates
_CONTEXT_LINE = re.compile(r"^(?:Location|Dates?|Employer|Organi[sz]ation|Institution|Where|When)\s*:", re.IGNORECASE)


# Wording that qualifies other lines of the same record: where the data came from, what was only proposed or
# simplified, whose work it was, and what is not complete (used for work records; project, education and other
# records keep all their other lines, since they are short and every line can qualify the rest).
_QUALIFIER = re.compile(
    r"\b(?:generat\w*|synthetic|simulat\w*|creat\w*|built a [\w -]*dataset|dataset|course\w*|class project|propos\w*|"
    r"recommend\w*|hypothes\w*|rather than|not (?:yet )?(?:validated|adopted|implemented|claimed)|simplified|"
    r"assum\w*|limitation\w*|team|contribut\w*|helped|assist\w*|under [\w -]*review|expected|in progress|draft\w*|"
    r"prototype|pilot)\b", re.IGNORECASE)


def line_context(record: EvidenceRecord, lines: list[str], n: int) -> list[str]:
    """The other lines of ``record`` that travel with its line ``n`` (1-based) when that line is cited alone."""
    others = [x for i, x in enumerate(lines, 1) if i != n]
    if record.section != "work":
        return others
    return [x for i, x in enumerate(lines, 1) if i != n and (
        _CONTEXT_LINE.match(x) or (i == 1 and _CONTEXT_YEAR.search(x)) or _QUALIFIER.search(x))]


def selectable_lines(profile: "CandidateProfile", evidence_id: str) -> list[int]:
    """1-based numbers of a record's lines that can be selected (not its location/date context lines)."""
    lines = record_lines(profile.get(evidence_id))
    return [i for i, x in enumerate(lines, 1)
            if not (_CONTEXT_LINE.match(x) or (i == 1 and _CONTEXT_YEAR.search(x)))]


def record_lines(record: EvidenceRecord) -> list[str]:
    """A record's bullet lines (markers removed), in order; a record without bullets has none."""
    return [m.group(1).strip() for m in (re.match(r"^\s*[-*]\s+(.*\S)\s*$", x) for x in record.text.split("\n")) if m]


# --- parsing helpers -------------------------------------------------------


def _clean_block(lines: list[str]) -> str:
    stripped = [line.rstrip() for line in lines]
    return "\n".join(stripped).strip("\n")


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    metadata: dict[str, str] = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if sep and key.strip():
            metadata[key.strip()] = value.strip().strip('"')
    return metadata, text[match.end():]


def _split_h2_sections(body: str) -> dict[str, list[str]]:
    sections: dict[str, list[str]] = {}
    current: list[str] | None = None
    for line in body.split("\n"):
        heading = _H2_RE.match(line)
        if heading:
            name = heading.group(1)
            if name not in KNOWN_SECTIONS:
                raise ProfileFormatError(f"unknown section '## {name}'; expected one of {sorted(KNOWN_SECTIONS)}")
            if name in sections:
                raise ProfileFormatError(f"section '## {name}' appears more than once")
            current = sections[name] = []
        elif current is not None:
            current.append(line)
        elif line.strip():
            raise ProfileFormatError(f"text outside any '## ' section: {line.strip()[:60]!r}")
    return sections


def _parse_contact(lines: list[str]) -> dict[str, str]:
    contact: dict[str, str] = {}
    for line in lines:
        line = line.strip()
        if line.startswith("-") and ":" in line:
            key, _, value = line[1:].partition(":")
            contact[key.strip()] = value.strip()
    return contact


def _split_h3_records(lines: list[str], section: str, prefix: str) -> list[EvidenceRecord]:
    records: list[EvidenceRecord] = []
    title: str | None = None
    body: list[str] = []

    def flush() -> None:
        if title is not None:
            text = _clean_block([f"### {title}", *body])
            records.append(EvidenceRecord(f"{prefix}-{len(records) + 1:02d}", section, title, text))

    for line in lines:
        heading = _H3_RE.match(line)
        if heading:
            flush()
            title, body = heading.group(1), []
        elif title is not None:
            body.append(line)
        elif line.strip():
            raise ProfileFormatError(f"text before the first '### ' record in {section}: {line.strip()[:60]!r}")
    flush()
    return records


def _split_skills(lines: list[str]) -> list[EvidenceRecord]:
    records: list[EvidenceRecord] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        match = _SKILL_RE.match(line)
        if not match:
            raise ProfileFormatError(f"Skills lines must look like '- **Label:** items', got {line[:60]!r}")
        records.append(EvidenceRecord(f"skill-{len(records) + 1:02d}", "skill", match.group(1), line))
    return records


def compute_profile_version(records: list[EvidenceRecord] | tuple[EvidenceRecord, ...]) -> str:
    canonical = json.dumps(
        [_CANONICAL_SCHEMA, [[r.evidence_id, r.section, r.title, r.text] for r in records]],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return "pv-" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def parse_profile(text: str) -> CandidateProfile:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    metadata, body = split_frontmatter(text)
    sections = _split_h2_sections(body)

    contact = _parse_contact(sections.get(CONTACT_SECTION, []))
    records: list[EvidenceRecord] = []
    for name, (label, prefix) in RECORD_SECTIONS.items():
        records.extend(_split_h3_records(sections.get(name, []), label, prefix))
    records.extend(_split_skills(sections.get(SKILLS_SECTION, [])))

    if not records:
        raise ProfileFormatError("profile contains no evidence records")
    ids = [r.evidence_id for r in records]
    if len(ids) != len(set(ids)):  # cannot happen with per-section prefixes; guards future edits
        raise ProfileFormatError(f"duplicate evidence IDs: {ids}")

    # Leak guard covers identifying fields only. A contact "Location" city can
    # legitimately repeat as an employer location (see incident INC-001).
    for key, value in contact.items():
        if key.lower() not in IDENTIFYING_CONTACT_KEYS or len(value) < 4:
            continue
        for record in records:
            if value.lower() in record.text.lower():
                raise ProfileFormatError(
                    f"contact field {key!r} appears inside evidence {record.evidence_id}; "
                    "keep contact details only in '## Contact'"
                )

    return CandidateProfile(compute_profile_version(records), tuple(records), contact, metadata)


def load_profile(path: Path | str = DEFAULT_PROFILE_PATH) -> CandidateProfile:
    # read_text uses universal newlines, so CRLF checkouts parse like LF ones.
    return parse_profile(Path(path).read_text(encoding="utf-8-sig"))


# Separators that join several record refs in one string ("job-01; job-02", "job-01, job-02", "job-01 and job-02").
_JOINED_REF = re.compile(r"\s*(?:[;,|/&+]|\band\b)\s*|\s+(?=(?:pv-[0-9a-f]+:|ae:)?[a-z]+-\d)")


def joined_ref_problem(ref: str) -> str | None:
    """A ref string that names several records at once (e.g. "job-01; job-02"). Reported with the fix, never split:
    which record supports which part of a claim is the reviewer's statement to make."""
    parts = [x for x in _JOINED_REF.split(str(ref).strip()) if x and x.strip()]
    if len(parts) > 1:
        return f"{ref!r} names {len(parts)} records in one ref"
    return None


if __name__ == "__main__":
    profile = load_profile()
    print(f"profile version: {profile.version}")
    for record in profile.records:
        print(f"  {record.evidence_id:9} {record.section:9} {record.title}")
    print(f"contact fields kept out of evidence: {sorted(profile.contact)}")
