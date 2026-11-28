"""Candidates for the workspace: the synthetic profiles in ``data/candidate/candidates.json`` plus uploads.

A candidate has a stable ``candidate_id`` (job history, packages, and reservations are scoped to it)
and a ``CandidateProfile`` whose ``version`` changes whenever its evidence changes.

Uploaded profiles:

* are parsed with the same loader as the synthetic ones (``aiapply.evidence.parse_profile``), so
  contact fields stay separate from model evidence and unknown sections are refused, never dropped;
* get a random per-session ``candidate_id`` (``upload-…``) so their history and runs never mix with
  another visitor's or a synthetic candidate's;
* are never written into the repository: their runs go under ``runs/`` (gitignored), and the public
  sample mode never stores them at all.

``validate_upload`` turns loader errors into messages that say what to change.
"""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from aiapply.evidence import (CONTACT_SECTION, KNOWN_SECTIONS, REPO_ROOT, CandidateProfile, ProfileFormatError,
                              load_profile, parse_profile)

CANDIDATES_PATH = REPO_ROOT / "data" / "candidate" / "candidates.json"
UPLOAD_SUFFIXES = (".md", ".txt")
MAX_UPLOAD_BYTES = 64_000
SECTION_ORDER = ["Contact", "Education", "Work experience", "Projects", "Certifications", "Other information", "Skills"]


@dataclass(frozen=True)
class Candidate:
    candidate_id: str
    name: str
    role_focus: str
    profile: CandidateProfile
    uploaded: bool = False
    source: str = ""  # repo-relative path for synthetic profiles; the uploaded file name otherwise

    @property
    def label(self) -> str:
        return f"{self.name} — {self.role_focus}" + (" (uploaded)" if self.uploaded else "")


def list_candidates(path: Path | str = CANDIDATES_PATH) -> list[Candidate]:
    entries = json.loads(Path(path).read_text(encoding="utf-8"))["candidates"]
    out = []
    for e in entries:
        out.append(Candidate(e["candidate_id"], e["name"], e["role_focus"], load_profile(REPO_ROOT / e["path"]),
                             source=e["path"]))
    return out


def get_candidate(candidate_id: str) -> Candidate:
    for c in list_candidates():
        if c.candidate_id == candidate_id:
            return c
    raise KeyError(f"no synthetic candidate {candidate_id!r}")


# --- uploads ------------------------------------------------------------------------------------

TEMPLATE = """---
kind: candidate_profile
---

## Contact

- Name: Your Name
- Email: you@example.com
- Phone: +1 555-555-0100
- Location: City, State

## Education

### Degree, field

- School; completed Month Year.

## Work experience

### Employer — Job title

- Location: City, State.
- Dates: Month Year–Present; full-time.
- One concrete thing you did, with a number if you have one.

## Projects

### Project name

- What you contributed (say who led it if it was not you).
- Tools: ...

## Certifications

### Certification name

- Issuer and date earned.

## Skills

- **Group label:** item, item, item.
"""

EXAMPLE = """## Work experience

### Northgate Regional Distribution — Operations Analyst

- Dates: August 2023–Present; full-time.
- Built three Power BI dashboards used by shift supervisors.

## Skills

- **Data and analysis:** SQL, Python (pandas), Excel.
"""

FORMAT_HELP = (
    "Use '## ' section headings from this list: " + ", ".join(SECTION_ORDER) + ". Put each job, degree, project, "
    "or certification under its own '### ' heading, and write skills as '- **Label:** items'. Contact details go only "
    "under '## Contact'; they are used to print your documents and are never sent to the model."
)


@dataclass(frozen=True)
class UploadResult:
    ok: bool
    candidate: Candidate | None
    errors: tuple[str, ...]
    warnings: tuple[str, ...] = ()
    category: str = ""  # aiapply.ingest categories (invalid | needs_more_information | suitable_for_search | ...)
    canonical_text: str | None = None  # the evidence text that is stored and parsed (the original is kept too)
    original_text: str | None = None
    ingest: dict | None = None  # ingest version, format, source map, flags


def _actionable(exc: ProfileFormatError) -> str:
    msg = str(exc)
    m = re.match(r"unknown section '## (.+?)'", msg)
    if m:
        return (f"The section '## {m.group(1)}' is not one AI Apply reads, and it will not be dropped silently. "
                f"Rename it to one of {', '.join(SECTION_ORDER)} (for example, licences go under Certifications), "
                "or delete it if the agents should not use it.")
    m = re.match(r"text outside any '## ' section: (.+)", msg)
    if m:
        return (f"This line is not under any section: {m.group(1)}. Move it under a '## ' heading such as "
                "'## Work experience', or delete it (a title line like '# Résumé' is not needed).")
    m = re.match(r"text before the first '### ' record in (\w+): (.+)", msg)
    if m:
        return (f"In the {m.group(1)} section, this text comes before any '### ' entry: {m.group(2)}. "
                "Start each job, degree, project, or certification with its own '### ' heading.")
    if msg.startswith("Skills lines must look like"):
        return msg.replace("Skills lines must look like", "Each line under '## Skills' must look like") + \
            ". Example: '- **Data and analysis:** SQL, Excel'."
    m = re.match(r"section '## (.+?)' appears more than once", msg)
    if m:
        return f"'## {m.group(1)}' appears twice. Merge the two into one section."
    m = re.match(r"contact field '(.+?)' appears inside evidence (\S+);", msg)
    if m:
        return (f"Your {m.group(1)} appears inside record {m.group(2)}. Remove it from that record; contact details "
                "belong only under '## Contact' so they are never sent to the model.")
    if msg.startswith("profile contains no evidence records"):
        return "No experience, education, projects, certifications, or skills were found. " + FORMAT_HELP
    return msg


def validate_upload(filename: str, data: bytes, candidate_id: str | None = None) -> UploadResult:
    """Parse an uploaded profile. Nothing is written anywhere; the caller keeps it in the visitor's session."""
    suffix = Path(filename or "").suffix.lower()
    if suffix not in UPLOAD_SUFFIXES:
        return UploadResult(False, None, (f"'{filename}' is not a .md or .txt file. Save your profile as plain text "
                                          "with one of those extensions and upload it again.",))
    if len(data) > MAX_UPLOAD_BYTES:
        return UploadResult(False, None, (f"The file is {len(data):,} bytes; the limit is {MAX_UPLOAD_BYTES:,}. "
                                          "Remove anything that is not experience, education, projects, "
                                          "certifications, or skills.",))
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return UploadResult(False, None, ("The file is not UTF-8 text. Re-save it as UTF-8 (in most editors: "
                                          "Save As → Encoding: UTF-8).",))
    from aiapply.ingest import ingest
    ing = ingest(text)
    if not ing.can_save:
        return UploadResult(False, None, (ing.message,), tuple(ing.notes), category=ing.category, original_text=text,
                            ingest=ing.to_json())
    try:
        profile = parse_profile(ing.canonical_text)
    except ProfileFormatError as exc:
        return UploadResult(False, None, (_actionable(exc),), category="invalid", original_text=text)
    errors, warnings = [], []
    name = profile.contact.get("Name", "").strip()
    if not name:
        errors.append("Add your name as the first line of the file (or under '## Contact' as '- Name: …'). It is "
                      "printed on your documents only and is never sent to the model.")
    if not any(r.section in ("work", "project", "education") for r in profile.records):
        errors.append("Add at least one job, project, or education entry with what you did; the agents only use "
                      "experience that is written in the profile and will not invent any.")
    if not any(r.section == "skill" for r in profile.records):
        warnings.append("No skills section was found. That is allowed, but the agents can only cite skills that "
                        "appear somewhere in your records.")
    if ing.category == "valid_few_matches":
        warnings.append(ing.message)
    for f in ing.flags:
        warnings.append(f"Line {f['line']} reads like an instruction to the AI: “{f['text'][:140]}”. AI Apply keeps it "
                        "in your original file but does not follow it and does not use it as evidence. Remove it if "
                        "it was not meant to be there.")
    warnings += [n for n in ing.notes if not n.startswith(f"{len(ing.flags)} line(s) read like")]
    if ing.format == "ordinary":
        warnings.append("Your file was read as an ordinary résumé: each record below copies your own lines. Check "
                        "them before saving; nothing was reworded or added.")
    if errors:
        return UploadResult(False, None, tuple(errors), tuple(warnings), category="needs_more_information",
                            original_text=text, ingest=ing.to_json())
    cid = candidate_id or f"upload-{secrets.token_hex(6)}"
    return UploadResult(True, Candidate(cid, name, "Uploaded profile", profile, uploaded=True, source=filename),
                        (), tuple(warnings), category=ing.category, canonical_text=ing.canonical_text,
                        original_text=text, ingest=ing.to_json())


assert set(SECTION_ORDER) == set(KNOWN_SECTIONS), "keep the upload help in step with the loader"
