"""Preparer tools: facts, versioned drafts, renders of exact versions, and terminal actions.

The tools report facts and store what the model saves. None of them rewrites,
shortens, or reformats a draft, or chooses a next step. Those choices are made
by the model in ``aiapply.preparer.agent.run_preparer``.

Code-enforced rules:
* Drafts are immutable versions (``resume-v1``, ``resume-v2``, ...). A save is
  refused if a résumé bullet or entry has no evidence reference, or if any
  reference fails to resolve in the loaded profile version.
* ``render_draft`` renders one exact version and records its content hash and
  measured page count. The render qualifies only that version and hash, so an
  edited draft (a new version) needs its own render.
* ``queue_for_review`` accepts only versions that rendered successfully, whose
  content hash still matches, and that are within the page limits (résumé 1–2,
  cover letter 1). Their references are re-checked at that point.
* ``request_review`` (M2) sends the exact résumé/cover-letter pair to the
  independent judge (``aiapply/judge.py``). ``queue_for_review`` additionally
  requires a ``clear`` review bound to that exact pair (versions and content
  hashes), the posting text, and the profile version. Any saved change creates
  a new version, which has neither a render nor a review.
* Valid references show only that the cited records *exist*. Whether the text is
  supported by them is the judge's assessment, and a person still approves.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.agentcore import ClarificationLedger
from aiapply.evidence import CandidateProfile
from aiapply.postings import Posting
from aiapply.preparer.render import PAGE_LIMITS, Renderer, RenderError, scrub

TERMINAL_TOOLS = ("queue_for_review", "return_to_scout", "request_clarification")
TOOLS_VERSION = "preparer-tools-m2"
_WHY = {"type": "string", "description": "One short sentence: why you are taking this action now."}
_REFS = {"type": "array", "items": {"type": "string"},
         "description": "Versioned evidence references exactly as returned by get_candidate_evidence."}
_TEXT_WITH_REFS = {
    "type": "object",
    "properties": {"text": {"type": "string"}, "evidence_refs": _REFS},
    "required": ["text", "evidence_refs"],
    "additionalProperties": False,
}
_RESUME_SECTIONS = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "heading": {"type": "string", "description": "e.g. Experience, Projects, Education, Skills. One section "
                        "per kind of entry; a group such as Projects is its own section, never an entry."},
            "entries": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "heading": {"type": "string", "description": "Role, project, degree, or skill group line."},
                        "subheading": {"type": "string", "description": "Dates/location line, or empty string."},
                        "source_ref": {"type": "string", "description": "The evidence ref this entry comes from."},
                        "bullets": {"type": "array", "items": _TEXT_WITH_REFS},
                    },
                    "required": ["heading", "subheading", "source_ref", "bullets"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["heading", "entries"],
        "additionalProperties": False,
    },
}


def _fn(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    properties = {**properties, "why": _WHY}
    return {
        "type": "function", "name": name, "description": description, "strict": True,
        "parameters": {"type": "object", "properties": properties, "required": list(properties),
                       "additionalProperties": False},
    }


_VERSION = {"type": "string", "description": "Exact draft version id, e.g. 'resume-v2'."}

TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _fn("read_posting", "Read the full text of the handed-off posting.", {"posting_id": {"type": "string"}}),
    _fn("get_candidate_evidence", "Return candidate evidence records with versioned references. [] for all.",
        {"evidence_ids": {"type": "array", "items": {"type": "string"},
                          "description": "Bare IDs such as 'job-01', or full refs of the loaded profile version such as "
                                         "'pv-…:job-01'; [] for all."}}),
    _fn("save_resume_draft",
        "Save a complete new résumé version. The contact header is added automatically at render time; do not include name or contact details.",
        {"summary": _TEXT_WITH_REFS, "sections": _RESUME_SECTIONS}),
    _fn("save_cover_letter_draft",
        "Save a complete new cover-letter version (body paragraphs only; date, addressee, greeting, and signature are added at render time).",
        {"paragraphs": {"type": "array", "items": _TEXT_WITH_REFS}}),
    _fn("get_draft", "Return the saved content of one exact draft version.", {"version": _VERSION}),
    _fn("record_evidence_plan",
        "Record your evidence selection for this job: for each evidence ref you considered (a whole record, or one "
        "line of it by the line's ref), include, condense, or omit it, with a priority (1 = most important for this "
        "job) and one short job-specific reason. Record the decision "
        "and its reason only, not your working. Call it again whenever your selection changes (new evidence, page "
        "counts, or reviewer feedback); earlier versions are kept. Each call builds on the latest plan: refs you do not "
        "list keep their earlier decision, and listing a ref again replaces its decision. The queued documents may cite "
        "only refs this plan marks include or condense.",
        {"items": {"type": "array", "items": {
            "type": "object",
            "properties": {"evidence_ref": {"type": "string"},
                           "decision": {"type": "string", "enum": ["include", "condense", "omit"]},
                           "priority": {"type": "integer", "description": "1 (most important) to 5"},
                           "reason": {"type": "string", "description": "One sentence, specific to this job."},
                           "use_in": {"type": "array", "items": {"type": "string", "enum": ["resume", "cover_letter"]},
                                      "description": "Where an include or condense item appears: the résumé, the "
                                                     "cover letter, or both. [] for omit."}},
            "required": ["evidence_ref", "decision", "priority", "reason", "use_in"], "additionalProperties": False}},
         "change_note": {"type": "string", "description": "What changed from your previous plan and why; empty for the first plan."}}),
    _fn("render_draft", "Render one exact draft version to PDF and report its measured page count.", {"version": _VERSION}),
    _fn("inspect_render", "Return the extracted text of one page of a rendered version.",
        {"version": _VERSION, "page": {"type": "integer"}}),
    _fn("request_review",
        "Send one exact résumé version and one exact cover-letter version to the independent claim reviewer, which checks every passage against the candidate evidence and returns findings. If the latest review of the same pair was invalid (its output failed code validation), this call asks the reviewer for a corrected review and gives it its previous output and the errors. Every call counts toward the judge-call limit.",
        {"resume_version": _VERSION, "cover_letter_version": _VERSION}),
    _fn("queue_for_review",
        "TERMINAL. Queue an exact résumé version and cover-letter version as an unapproved draft package for the candidate's review. Requires successful renders and a 'clear' review of this exact pair.",
        {"resume_version": _VERSION, "cover_letter_version": _VERSION, "note": {"type": "string"}}),
    _fn("return_to_scout",
        "TERMINAL. Return this posting to the Scout because preparation uncovered a material eligibility gap: a mandatory requirement that the candidate evidence does not establish.",
        {"reason": {"type": "string"}, "gap_requirement": {"type": "string"}, "evidence_refs": _REFS}),
    _fn("request_clarification", "TERMINAL. Pause and ask the candidate one question needed to continue.",
        {"question": {"type": "string"}, "blocking_requirement": {"type": "string"}}),
]
TOOL_NAMES = tuple(t["name"] for t in TOOL_DEFINITIONS)


@dataclass
class ToolResult:
    ok: bool
    output: dict[str, Any]
    terminal: str | None = None  # queued | returned_to_scout | clarification_requested
    stop: str | None = None  # set when the run must stop (e.g. the judge call cannot be funded)
    artifacts: list[str] = field(default_factory=list)  # paths relative to the workflow run directory

    def as_text(self) -> str:
        return json.dumps(self.output, ensure_ascii=False, separators=(",", ":"))  # compact: fewer input tokens


@dataclass
class DraftVersion:
    version: str
    document: str
    content: dict[str, Any]
    content_hash: str
    saved_by: str  # "model" or "TEST-SUPPLIED"
    changes_from_previous: dict[str, Any] | None


@dataclass
class RenderRecord:
    version: str
    content_hash: str
    ok: bool
    pages: int | None
    within_limit: bool
    error: str | None
    pdf_path: Path | None
    page_texts: list[str]


def content_hash(content: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _bullets(document: str, content: dict[str, Any]) -> list[str]:
    if document == "resume":
        out = [content["summary"]["text"]]
        for sec in content["sections"]:
            for ent in sec["entries"]:
                out.append(ent["heading"])
                out.extend(b["text"] for b in ent["bullets"])
        return out
    return [p["text"] for p in content["paragraphs"]]


def describe_changes(document: str, old: dict[str, Any] | None, new: dict[str, Any]) -> dict[str, Any] | None:
    """Deterministic before/after facts for a new version (no judgment)."""
    if old is None:
        return None
    before, after = _bullets(document, old), _bullets(document, new)
    removed = [t for t in before if t not in after]
    added = [t for t in after if t not in before]
    return {
        "characters_before": sum(map(len, before)), "characters_after": sum(map(len, after)),
        "lines_before": len(before), "lines_after": len(after),
        "removed_or_rewritten": [t[:100] for t in removed], "added_or_rewritten": [t[:100] for t in added],
    }


def plan_changes(prev: list[dict[str, Any]] | None, new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic differences between two evidence plans (decision or priority per ref)."""
    if prev is None:
        return []
    before = {x["evidence_ref"]: x for x in prev}
    after = {x["evidence_ref"]: x for x in new}
    out = []
    for ref in sorted(set(before) | set(after)):
        a, b = before.get(ref), after.get(ref)
        if a is None:
            out.append({"evidence_ref": ref, "from": None, "to": b["decision"], "reason": b["reason"]})
        elif b is None:
            out.append({"evidence_ref": ref, "from": a["decision"], "to": None, "reason": ""})
        elif a["decision"] != b["decision"] or a["priority"] != b["priority"]:
            out.append({"evidence_ref": ref, "from": a["decision"], "to": b["decision"], "priority_from": a["priority"],
                        "priority_to": b["priority"], "reason": b["reason"]})
    return out


@dataclass
class PreparerWorld:
    profile: CandidateProfile
    posting: Posting
    brief: dict[str, Any]
    renderer: Renderer
    out_dir: Path
    as_of: str
    run_label: str  # "LIVE" or "SCRIPTED"
    workflow_run_id: str
    drafts: dict[str, DraftVersion] = field(default_factory=dict)
    renders: dict[str, RenderRecord] = field(default_factory=dict)
    posting_read: bool = False
    reviewer: Any = None  # aiapply.judge.Reviewer, bound by run_preparer to the shared limits
    reviews: list[Any] = field(default_factory=list)
    artifact_prefix: str = ""  # e.g. "preparer-1": makes artifact paths portable between runs/ and evidence/
    source: dict[str, Any] | None = None  # job-board source block from the Scout's brief (None for saved synthetic postings)
    availability: Any = None  # callable() -> availability result for job-board postings, run at queue time
    store: Any = None  # aiapply.history.HistoryStore (persistent job history)
    reservation: Any = None  # aiapply.history.Reservation held by this run (None for non-persistent runs)
    emit: Any = None
    clarifications: ClarificationLedger = field(default_factory=ClarificationLedger)
    package_dir: Path | None = None
    max_reviews: int | None = None  # live workspace: at most 3 judge calls (corrections included) per attempt
    review_calls: int = 0
    memory: Any = None  # callable(posting_id) -> clarification memory for this job (aiapply/memory.py)
    # Evidence selection recorded by the model (record_evidence_plan); every version is kept. ``require_plan`` (the
    # live workspace) makes a plan, consistent with the queued documents' citations, a release condition.
    evidence_plans: list[dict[str, Any]] = field(default_factory=list)
    require_plan: bool = False
    # The exact candidate-provided additional evidence of this run (aiapply/additional_evidence.Snapshot), fixed at
    # the start; a callable(posting_id, text) is resolved once by run_preparer. Drafts may cite only its active refs.
    additional_evidence: Any = None
    ask_hook: Any = None  # callable(posting_id, question, requirement, posting) -> (record | None, refusal)

    # --- dispatch -------------------------------------------------------------

    def execute(self, name: str, raw_arguments: str) -> ToolResult:
        if name not in TOOL_NAMES:
            return _error(f"unknown tool {name!r}; available: {list(TOOL_NAMES)}")
        try:
            args = json.loads(raw_arguments or "{}")
        except json.JSONDecodeError as exc:
            return _error(f"arguments are not valid JSON: {exc}")
        if not isinstance(args, dict):
            return _error("arguments must be a JSON object")
        args.pop("why", None)
        try:
            return getattr(self, f"_tool_{name}")(**args)
        except TypeError as exc:
            return _error(f"bad arguments for {name}: {exc}")

    # --- helpers ----------------------------------------------------------------

    def rel(self, path: str) -> str:
        return f"{self.artifact_prefix}/{path}" if self.artifact_prefix else path

    def _ref_problems(self, refs: list[str], label: str) -> list[str]:
        from aiapply.additional_evidence import is_ref
        problems = []
        for ref in refs:
            if is_ref(ref):
                if self.additional_evidence is None:
                    problems.append(f"{label}: reference {ref!r} does not resolve (no additional evidence in this run)")
                else:
                    item, why = self.additional_evidence.citable(ref)
                    if item is None:
                        problems.append(f"{label}: reference {ref!r} cannot be cited ({why})")
                continue
            try:
                self.profile.resolve(ref)
            except (ValueError, LookupError, KeyError) as exc:
                problems.append(f"{label}: reference {ref!r} does not resolve ({exc})")
        return problems

    _SECTION_WORDS = {"experience", "work experience", "professional experience", "projects", "selected projects",
                      "education", "skills", "certifications", "summary", "other information"}

    def _heading_problem(self, sec: dict[str, Any], ent: dict[str, Any], lab: str) -> list[str]:
        """A fact about presentation (found live 2026-11-30): an entry heading that only repeats a section name hides
        the role, project or degree it describes (three 'Projects' lines and no project names). Report it with the
        record's own title; the model decides the wording."""
        norm = lambda t: " ".join(str(t or "").lower().split())  # noqa: E731
        head = norm(ent.get("heading"))
        if head not in self._SECTION_WORDS and head != norm(sec.get("heading")):
            return []
        try:
            rec = self.profile.resolve(ent.get("source_ref", ""))
        except Exception:  # an unresolved source_ref is reported separately
            return []
        title = rec.title
        # skills and certifications may be grouped under a plain group line; roles, projects and degrees have names
        if rec.section not in ("work", "project", "education") or not title or norm(title) == head:
            return []
        msg = (f"{lab}: the entry heading only repeats a section name, so the reader can't see which role, project "
               f"or degree it is; use the entry's own line (the cited record is titled {title!r})")
        if head in self._SECTION_WORDS and head != norm(sec.get("heading")):
            # live 2026-11-30: an entry headed "Projects" was used to start a group inside another section
            msg += (f". To start a {ent.get('heading')} group, add a separate section with that heading and put its "
                    "entries there, each under its own title")
        return [msg]

    def _entry_without_bullets(self, ent: dict[str, Any]) -> bool:
        """INC-021: an education or certification entry is complete with its degree, institution and date/status;
        requiring a bullet produced filler ("Completed a mechanical engineering degree relevant to...")."""
        try:
            rec = self.profile.resolve(str(ent.get("source_ref", "")))
        except (KeyError, LookupError, ValueError):
            return False
        return getattr(rec, "section", None) in ("education", "certification")

    def _validate(self, document: str, content: dict[str, Any]) -> list[str]:
        p: list[str] = []
        if document == "resume":
            s = content.get("summary") or {}
            if not str(s.get("text", "")).strip():
                p.append("summary.text must not be blank")
            p += self._ref_problems(s.get("evidence_refs", []), "summary")
            if not content.get("sections"):
                p.append("a résumé needs at least one section")
            for i, sec in enumerate(content.get("sections", [])):
                for j, ent in enumerate(sec.get("entries", [])):
                    lab = f"sections[{i}].entries[{j}] ({ent.get('heading', '?')!r})"
                    p += self._ref_problems([ent.get("source_ref", "")], f"{lab}.source_ref")
                    p += self._heading_problem(sec, ent, lab)
                    if not ent.get("bullets") and not self._entry_without_bullets(ent):
                        p.append(f"{lab}: needs at least one bullet (education and certification entries may have "
                                 "none: their heading and subheading carry the degree, institution and date)")
                    for k, b in enumerate(ent.get("bullets", [])):
                        if not str(b.get("text", "")).strip():
                            p.append(f"{lab}.bullets[{k}]: text must not be blank")
                        if not b.get("evidence_refs"):
                            p.append(f"{lab}.bullets[{k}]: must cite at least one evidence reference")
                        p += self._ref_problems(b.get("evidence_refs", []), f"{lab}.bullets[{k}]")
        else:
            paras = content.get("paragraphs") or []
            if not paras:
                p.append("a cover letter needs at least one paragraph")
            if not any(x.get("evidence_refs") for x in paras):
                p.append("at least one cover-letter paragraph must cite evidence")
            for i, para in enumerate(paras):
                if not str(para.get("text", "")).strip():
                    p.append(f"paragraphs[{i}]: text must not be blank")
                p += self._ref_problems(para.get("evidence_refs", []), f"paragraphs[{i}]")
        return p

    _KIND_SECTION = {"work": "Experience", "project": "Projects", "education": "Education", "skill": "Skills",
                     "certification": "Certifications"}
    _HEADING_KIND = (("project", "project"), ("educat", "education"), ("skill", "skill"), ("certif", "certification"),
                     ("experience", "work"), ("employment", "work"), ("work", "work"))

    def _organize(self, content: dict[str, Any]) -> list[str]:
        """Document structure, not content (closeout 2026-11-30: three live attempts in a row put projects and a skills
        line inside "Experience", headed only "Projects", and resent it after being told how to fix it). An entry
        whose cited record is a different kind than its section's heading is moved, in order, to a section of its own
        kind; an entry headed only with a section word takes its record's own title. Wording and selection stay the
        model's. Returns what was moved, for the tool result."""
        def kind_of(heading: str) -> str | None:
            h = str(heading or "").lower()
            return next((k for w, k in self._HEADING_KIND if w in h), None)
        norm = lambda t: " ".join(str(t or "").lower().split())  # noqa: E731
        moves: list[str] = []
        sections = content.get("sections") or []
        for sec in list(sections):
            skind = kind_of(sec.get("heading"))
            if skind is None:
                continue
            keep = []
            for ent in sec.get("entries") or []:
                try:
                    rec = self.profile.resolve(ent.get("source_ref", ""))
                except Exception:
                    keep.append(ent)
                    continue
                if rec.section == skind or rec.section not in self._KIND_SECTION:
                    keep.append(ent)
                    continue
                if norm(ent.get("heading")) in self._SECTION_WORDS and rec.section in ("work", "project", "education"):
                    ent = {**ent, "heading": rec.title}
                target = next((x for x in sections if kind_of(x.get("heading")) == rec.section), None)
                if target is None:
                    target = {"heading": self._KIND_SECTION[rec.section], "entries": []}
                    sections.insert(sections.index(sec) + 1 + sum(1 for x in sections[sections.index(sec) + 1:]
                                                                  if x.get("_moved")), target)
                    target["_moved"] = True
                target["entries"].append(ent)
                moves.append(f"{ent.get('heading')!r} moved from {sec.get('heading')!r} to {target['heading']!r}")
            sec["entries"] = keep
        content["sections"] = [{k: v for k, v in x.items() if k != "_moved"} for x in sections if x.get("entries")]
        # a bullet that begins by repeating its entry's heading ("M.S. in X" under the heading "M.S. in X") keeps the
        # rest of its wording (institution, "expected" date, ...) and drops only the repeated heading
        for sec in content["sections"]:
            for ent in sec.get("entries") or []:
                head = str(ent.get("heading") or "").strip()
                if len(head) < 4:
                    continue
                for b in ent.get("bullets") or []:
                    m = re.match(re.escape(head) + r"\s*[,;:–—-]\s*(.+)", str(b.get("text") or ""), re.I | re.S)
                    if m and len(m.group(1).strip()) >= 3:
                        rest = m.group(1).strip()
                        b["text"] = rest[0].upper() + rest[1:]
                        moves.append(f"a bullet under {head!r} began by repeating that heading; the repeat was removed "
                                     "and the rest of the bullet kept")
        return moves

    def save(self, document: str, content: dict[str, Any], saved_by: str = "model",
             moves: list[str] | None = None) -> ToolResult:
        problems = self._validate(document, content)
        if problems:
            return _error(f"{document} draft not saved", problems)
        previous = [d for d in self.drafts.values() if d.document == document]
        version = f"{document}-v{len(previous) + 1}"
        changes = describe_changes(document, previous[-1].content if previous else None, content)
        draft = DraftVersion(version, document, content, content_hash(content), saved_by, changes)
        self.drafts[version] = draft
        path = self.out_dir / "drafts" / f"{version}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"version": version, "saved_by": saved_by, "content_hash": draft.content_hash,
                                    "profile_version": self.profile.version, "content": content},
                                   indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        out = {"saved": version, "content_hash": draft.content_hash, "rendered": False, "reviewed": False}
        if changes:
            out["changes_from_previous"] = changes
        if document == "resume":
            out["outline"] = self._outline(content)
            if moves:
                out["organized_by_record_kind"] = moves
        if self.evidence_plans:  # the release's plan/citation check, now (information; the draft is saved either way)
            other = next((v for v in sorted(self.drafts, key=lambda x: int(x.rsplit("-v", 1)[1]), reverse=True)
                          if self.drafts[v].document != document), None)
            pair = (version, other) if document == "resume" else (other, version)
            known = self._plan_problems(*pair)
            out["plan_and_citation_check"] = known or "consistent with your latest plan"
        return ToolResult(True, out, artifacts=[self.rel(f"drafts/{version}.json")])

    def _outline(self, content: dict[str, Any]) -> dict[str, Any]:
        """Facts about a saved résumé's organization (never a refusal): each section with its entries and the profile
        section their cited records come from, and the profile's education records the draft does not cite."""
        by_id = {r.evidence_id: r for r in self.profile.records}
        cited: set[str] = set()
        sections = []
        for sec in content.get("sections") or []:
            entries = []
            for ent in sec.get("entries") or []:
                refs = [ent["source_ref"]] if ent.get("source_ref") else []
                refs += list(ent.get("evidence_refs") or []) + [x for b in ent.get("bullets") or []
                                                               for x in b.get("evidence_refs") or []]
                ids = {str(x).split(":")[-1].split(".")[0] for x in refs}
                cited |= ids
                kinds = sorted({by_id[i].section for i in ids if i in by_id})
                entries.append({"heading": ent.get("heading"), "from_profile_sections": kinds})
            sections.append({"section": sec.get("heading"), "entries": entries})
        edu = [r for r in self.profile.records if r.section.lower().startswith("education")]
        return {"sections": sections,
                "education_records_not_cited": [{"ref": f"{self.profile.version}:{r.evidence_id}", "title": r.title}
                                                for r in edu if r.evidence_id not in cited]}

    # --- observation tools ------------------------------------------------------

    def _tool_read_posting(self, posting_id: str) -> ToolResult:
        if posting_id != self.posting.posting_id:
            return _error(f"this preparation is for {self.posting.posting_id}, not {posting_id!r}")
        self.posting_read = True
        p = self.posting
        out = {"posting_id": p.posting_id, "title": p.title, "employer": p.employer,
               "location": p.location, "source": p.source, "text": p.text,
               "metadata_provenance": "title, employer and location are the job board listing's own fields; text is "
                                      "the posting description"}
        if self.source:
            out["job_board"] = self.source
        return ToolResult(True, out)

    def _tool_get_candidate_evidence(self, evidence_ids: list[str]) -> ToolResult:
        records = self.profile.evidence_with_items()  # each line of a multi-line record has its own ref
        from aiapply.scout.requirements import bare_evidence_ids
        answers = [i for i in evidence_ids or [] if str(i).startswith("ae:")]  # saved answers are listed below anyway
        evidence_ids, bad = bare_evidence_ids([i for i in evidence_ids or [] if i not in answers], self.profile.version)
        if bad:
            return _error(bad)
        if evidence_ids:
            known = {r["evidence_id"] for r in records}
            unknown = [i for i in evidence_ids if i not in known]
            if unknown:
                return _error(f"unknown evidence IDs {unknown}; known: {sorted(known)}")
            records = [r for r in records if r["evidence_id"] in set(evidence_ids)]
        out: dict[str, Any] = {"profile_version": self.profile.version, "records": records,
                               "refs": "Cite and plan a whole record by its ref, or one line by that line's ref."}
        if self.additional_evidence is not None and self.additional_evidence.items:
            out["additional_evidence"] = self.additional_evidence.for_model()
        if answers:
            out["note"] = (f"{answers} are saved answers, not profile records; they are listed under additional_evidence "
                           "with their question" if "additional_evidence" in out else
                           f"{answers} are not available: this preparation has no saved answers")
        return ToolResult(True, out)

    def _tool_save_resume_draft(self, summary: dict, sections: list) -> ToolResult:
        content = {"summary": summary, "sections": sections}
        moves = self._organize(content)
        return self.save("resume", content, moves=moves)

    def _tool_save_cover_letter_draft(self, paragraphs: list) -> ToolResult:
        return self.save("cover_letter", {"paragraphs": paragraphs})

    def _tool_get_draft(self, version: str) -> ToolResult:
        d = self.drafts.get(version)
        if d is None:
            return _error(f"no draft {version!r}; saved: {sorted(self.drafts)}")
        return ToolResult(True, {"version": version, "saved_by": d.saved_by, "content_hash": d.content_hash, "content": d.content})

    def _tool_record_evidence_plan(self, items: list, change_note: str = "") -> ToolResult:
        problems: list[str] = []
        seen: set[str] = set()
        clean = []
        for i, it in enumerate(items or []):
            label = f"items[{i}]"
            ref = str(it.get("evidence_ref", "")).strip()
            problems += self._ref_problems([ref], label) if ref else [f"{label}: evidence_ref is empty"]
            if ref in seen:
                problems.append(f"{label}: {ref} is listed twice")
            seen.add(ref)
            if it.get("decision") not in ("include", "condense", "omit"):
                problems.append(f"{label}: decision must be include, condense, or omit")
            if not isinstance(it.get("priority"), int) or not 1 <= it["priority"] <= 5:
                problems.append(f"{label}: priority must be an integer from 1 to 5")
            reason = str(it.get("reason", "")).strip()
            if not reason:
                problems.append(f"{label}: give a short job-specific reason")
            elif len(reason) > 240:
                problems.append(f"{label}: keep the reason to one short sentence (240 characters at most)")
            use_in = [u for u in (it.get("use_in") or []) if u in ("resume", "cover_letter")]
            if it.get("decision") in ("include", "condense") and "use_in" in it and not use_in:
                problems.append(f"{label}: say where it is used (use_in: resume, cover_letter, or both)")
            row = {"evidence_ref": ref, "decision": it.get("decision"), "priority": it.get("priority"),
                   "reason": reason}
            if "use_in" in it:
                row["use_in"] = sorted(set(use_in)) if it.get("decision") != "omit" else []
            clean.append(row)
        if not clean:
            problems.append("list at least one evidence ref")
        prev = self.evidence_plans[-1] if self.evidence_plans else None
        if prev and not problems:
            # live 2026-11-30 (prep-20261130T031524Z-84428e): revisions listed only the new line decisions and each
            # replaced the whole plan, so earlier decisions vanished and the plan was never complete. A revision now
            # builds on the latest plan; listed refs replace their earlier decision.
            listed = {x["evidence_ref"] for x in clean}
            clean = [x for x in prev["items"] if x["evidence_ref"] not in listed] + clean
        if problems:
            return _error("evidence plan not saved: " + "; ".join(problems))
        # live 2026-11-30 (prep-20261130T134550Z-8fb2d1): three attempts each decided a different subset of an
        # education record's lines and every attempt was refused. Undecided lines of a record planned line by line
        # are now recorded as left out, with that stated as the reason; leaving a line out never adds a claim, and the
        # release check still refuses documents that cite a left-out line.
        auto = _complete_line_decisions(self.profile, clean)
        version = f"plan-v{len(self.evidence_plans) + 1}"
        changes = plan_changes(prev["items"] if prev else None, clean)
        plan = {"version": version, "items": sorted(clean, key=lambda x: (x["priority"], x["evidence_ref"])),
                "change_note": (change_note or "").strip(), "changes": changes,
                "after": {"drafts": sorted(self.drafts), "renders": {v: r.pages for v, r in self.renders.items()},
                          "reviews": [rv.review_id for rv in self.reviews]}}
        self.evidence_plans.append(plan)
        self.out_dir.mkdir(parents=True, exist_ok=True)
        (self.out_dir / "evidence_plans.json").write_text(json.dumps(self.evidence_plans, indent=2, ensure_ascii=False)
                                                          + "\n", encoding="utf-8", newline="\n")
        counts = {d: sum(1 for x in clean if x["decision"] == d and x.get("decided_by") != "software")
                  for d in ("include", "condense", "omit")}  # the Preparer's own decisions
        out = {"saved": version, "counts": counts, "changes": changes,
               "rule": "queued documents may cite only refs marked include or condense"}
        if auto:
            out["recorded_as_left_out"] = {"refs": auto, "by": "software default (not your decision)",
                                           "why": "these lines of records you planned line by line had "
                                           "no decision; they are recorded as omitted. Revise the plan to include any "
                                           "you need."}
        return ToolResult(True, out, artifacts=[self.rel("evidence_plans.json")])

    def _planned_but_absent(self, resume_version: str) -> list[str]:
        """Plan items marked for the résumé (include/condense, use_in résumé) that the résumé cites nowhere: by its
        own ref, by its record, or (for a record) by any of its lines. Plans without use_in are not checked. A
        citation is necessary, not sufficient: the reviewer and the UI show what the cited text actually says."""
        if not self.evidence_plans:
            return []
        d = self.drafts.get(resume_version)
        if d is None or d.document != "resume":
            return []
        cited = set(_refs_in("resume", d.content))
        for sec in d.content.get("sections", []):
            for ent in sec.get("entries", []):
                if ent.get("source_ref"):
                    cited.add(ent["source_ref"])
        out = []
        for x in self.evidence_plans[-1]["items"]:
            if x.get("decision") not in ("include", "condense") or "resume" not in (x.get("use_in") or []):
                continue
            ref = x["evidence_ref"]
            record = re.sub(r"\.\d+$", "", ref)
            if ref in cited or record in cited or any(c.startswith(ref + ".") for c in cited):
                continue
            title = ""
            try:
                title = self.profile.resolve(record).title
            except (KeyError, LookupError, ValueError):
                pass
            out.append(f"{ref} ({title[:60]})" if title else ref)
        return out

    def _plan_problems(self, resume_version: str, letter_version: str) -> list[str]:
        """The latest plan must exist (when required) and agree with the exact documents' citations."""
        if not self.evidence_plans:
            return (["record your evidence selection with record_evidence_plan before queuing"]
                    if self.require_plan else [])
        plan = {x["evidence_ref"]: x["decision"] for x in self.evidence_plans[-1]["items"]}
        cited = set()
        for v in (resume_version, letter_version):
            d = self.drafts.get(v)
            if d is not None:
                cited |= set(_refs_in(d.document, d.content))
        problems = []

        def decision(ref: str) -> str | None:  # a line is covered by its own entry, else by its record's entry
            if ref in plan:
                return plan[ref]
            m = re.fullmatch(r"(.+:(?:edu|job|proj|cert|other)-\d+)\.\d+", ref)
            if m:
                return plan.get(m.group(1))
            lines = [d for r, d in plan.items() if r.startswith(ref + ".")]  # a record used only as a heading
            return "condense" if any(d in ("include", "condense") for d in lines) else None
        omitted = sorted(r for r in cited if decision(r) == "omit")
        missing = sorted(r for r in cited if decision(r) is None)
        # A record whose lines the plan decides one by one must be cited by line, not by the record (the record ref
        # stays allowed as an entry's heading source), and the documents may not repeat a line the plan omits.
        line_ref = re.compile(r"(.+:(?:edu|job|proj|cert|other)-\d+)\.(\d+)")
        split = {line_ref.fullmatch(r).group(1) for r in plan if line_ref.fullmatch(r)}
        content_refs, texts, bullet_refs = set(), [], set()
        for v in (resume_version, letter_version):
            d = self.drafts.get(v)
            if d is None:
                continue
            if d.document == "resume":
                content_refs |= set(d.content["summary"].get("evidence_refs") or [])
                texts.append(d.content["summary"].get("text") or "")
                for sec in d.content["sections"]:
                    for ent in sec["entries"]:
                        for b in ent["bullets"]:
                            content_refs |= set(b.get("evidence_refs") or [])
                            bullet_refs |= set(b.get("evidence_refs") or [])
                            texts.append(b.get("text") or "")
            else:
                for para in d.content["paragraphs"]:
                    content_refs |= set(para.get("evidence_refs") or [])
                    texts.append(para.get("text") or "")
        cited_by_line = {line_ref.fullmatch(r).group(1) for r in cited if line_ref.fullmatch(r)}
        by_record = sorted(r for r in bullet_refs if r in split)
        if by_record:  # a résumé bullet stands for specific lines; citing the record could reuse a line left out
            problems.append(f"résumé bullets cite {by_record} as a whole record, but your latest plan decides that "
                            "record's lines individually; cite the specific lines in those bullets")
        # closeout 2026-11-30: citation granularity is otherwise not refused. A summary may cite a whole record while
        # bullets cite its lines (live prep-20261130T135210Z-768b28 ran out of steps on these rules alone). A whole-
        # record citation counts as planned when the record or one of its lines is included or condensed (decision()
        # above); a line counts under its own decision or its record's. Omitted and unplanned citations still fail.
        profile = getattr(self, "profile", None)
        if profile is not None:
            def norm(t):
                return re.sub(r"\s+", " ", t).strip().lower()
            body = norm(" ".join(texts))
            repeated = []
            for r, dec in plan.items():
                m = line_ref.fullmatch(r)
                if dec == "omit" and m:
                    try:
                        line = norm(profile.resolve(r).text.split("\n- ")[-1])
                    except (KeyError, LookupError, ValueError):
                        continue
                    if line and line[:80] in body:
                        repeated.append(r)
            if repeated:
                problems.append(f"the documents repeat {sorted(repeated)}, which your latest plan marks omit")
        absent = PreparerWorld._planned_but_absent(self, resume_version)  # also for checks run on a saved world
        if absent:
            problems.append("your latest plan uses these in the résumé, but the résumé does not cite them: "
                            + "; ".join(absent) + ". Add them to the résumé (paraphrase is fine), or revise the plan "
                            "(use_in cover_letter, or omit) with a reason")
        if omitted:
            problems.append(f"the documents cite {omitted}, which your latest plan ({self.evidence_plans[-1]['version']}) "
                            "marks omit; update the plan or the documents")
        if missing:
            problems.append(f"the documents cite {missing}, which your latest plan does not list; record them")
        return problems

    def _tool_render_draft(self, version: str) -> ToolResult:
        d = self.drafts.get(version)
        if d is None:
            return _error(f"no draft {version!r}; saved: {sorted(self.drafts)}")
        lo, hi = PAGE_LIMITS[d.document]
        context = {"contact": self.profile.contact, "as_of": self.as_of,
                   "posting": {"posting_id": self.posting.posting_id, "title": self.posting.title,
                               "employer": self.posting.employer}}
        try:
            out = self.renderer.render(d.document, d.content, context)
        except RenderError as exc:
            self.renders[version] = RenderRecord(version, d.content_hash, False, None, False, str(exc), None, [])
            return _error(f"render failed for {version}: {exc}. The draft is kept but cannot be queued until it renders.")
        pdf = self.out_dir / "renders" / f"{version}.pdf"
        pdf.parent.mkdir(parents=True, exist_ok=True)
        pdf.write_bytes(out.pdf_bytes)
        within = lo <= out.pages <= hi
        texts = [scrub(t, self.profile.contact) for t in out.page_texts]
        self.renders[version] = RenderRecord(version, d.content_hash, True, out.pages, within, None, pdf, texts)
        unused = self._unused_profile_records(d) if d.document == "resume" else {}
        from aiapply.preparer.render import page_use
        use = page_use(out.pdf_bytes) if d.document == "resume" and out.pages == 1 else None
        extra: dict[str, Any] = {}
        if use is not None and use < 0.65 and unused:
            extra["page_use"] = (f"the résumé uses about {round(use * 100)}% of its one page while these profile "
                                 "records are not in it. Include those relevant to this job (completed and expected "
                                 "degrees labelled as such, relevant skills, relevant projects); leave out what is not "
                                 "relevant. Do not add filler or repeat content to fill the page; a concise one-page "
                                 "résumé is fine when it represents the candidate well.")
            extra["not_in_resume"] = unused
        return ToolResult(True, {
            **extra,
            "version": version, "content_hash": d.content_hash, "renderer": self.renderer.name,
            "measured_pages": out.pages, "page_limit": f"{lo}-{hi}" if lo != hi else str(hi), "within_limit": within,
            "pages": [{"page": i + 1, "characters": len(t), "last_line": (t.strip().splitlines() or [""])[-1][:120]}
                      for i, t in enumerate(texts)],
            **self._page_fill(texts),
        }, artifacts=[self.rel(f"renders/{version}.pdf")])

    def _unused_profile_records(self, d: Any) -> dict[str, list[str]]:
        """Profile records (by section) that the résumé cites nowhere, with degree status: facts for the Preparer."""
        cited = {re.sub(r"\.\d+$", "", r) for r in _refs_in("resume", d.content)}
        for sec in d.content.get("sections", []):
            for ent in sec.get("entries", []):
                if ent.get("source_ref"):
                    cited.add(re.sub(r"\.\d+$", "", ent["source_ref"]))
        from aiapply.dates import experience_facts
        status = {x["ref"]: x["status"] for x in experience_facts(self.profile, self.as_of)["degrees"]}
        out: dict[str, list[str]] = {}
        for r in self.profile.records:
            ref = str(self.profile.ref(r.evidence_id))
            if ref in cited or r.section == "other":
                continue
            out.setdefault(r.section, []).append(f"{ref} {r.title[:70]}" + (f" ({status[ref]})" if ref in status else ""))
        return out

    @staticmethod
    def _page_fill(texts: list[str]) -> dict[str, Any]:
        """A fact about the last page of a multi-page document (never a refusal): how full it is compared with the
        first page, and how it begins. Closeout 2026-11-30: a résumé's second page held only its Skills section."""
        if len(texts) < 2 or not texts[0].strip():
            return {}
        share = len(texts[-1].strip()) / len(texts[0].strip())
        if share >= 0.25:
            return {}
        lines = [x for x in texts[-1].strip().splitlines() if x.strip()]
        return {"last_page_fill": f"page {len(texts)} holds {len(lines)} line(s), about {round(share * 100)}% as much "
                                  f"text as page 1, beginning with {lines[0][:60]!r}" if lines else "empty"}

    def _tool_inspect_render(self, version: str, page: int) -> ToolResult:
        r = self.renders.get(version)
        if r is None or not r.ok:
            return _error(f"{version!r} has no successful render")
        if not 1 <= page <= len(r.page_texts):
            return _error(f"page must be between 1 and {len(r.page_texts)}")
        return ToolResult(True, {"version": version, "page": page, "of_pages": r.pages, "text": r.page_texts[page - 1]})

    # --- terminal actions ---------------------------------------------------------

    def _qualifies(self, version: str, document: str) -> list[str]:
        d = self.drafts.get(version)
        if d is None or d.document != document:
            return [f"{version!r} is not a saved {document} version"]
        r = self.renders.get(version)
        if r is None:
            return [f"{version} has not been rendered; render this exact version before queuing it"]
        if not r.ok:
            return [f"{version} failed to render ({r.error})"]
        if r.content_hash != d.content_hash:
            return [f"{version} changed after its render; render it again"]
        if not r.within_limit:
            lo, hi = PAGE_LIMITS[document]
            return [f"{version} measured {r.pages} pages; the {document} limit is {lo}-{hi} page(s)"]
        return self._validate(document, d.content)

    def _tool_request_review(self, resume_version: str, cover_letter_version: str) -> ToolResult:
        r, l = self.drafts.get(resume_version), self.drafts.get(cover_letter_version)
        problems = []
        if r is None or r.document != "resume":
            problems.append(f"{resume_version!r} is not a saved resume version")
        if l is None or l.document != "cover_letter":
            problems.append(f"{cover_letter_version!r} is not a saved cover_letter version")
        if problems:
            return _error("review not requested", problems)
        if self.reviewer is None:
            return _error("no claim reviewer is configured for this run")
        if self.max_reviews is not None and self.review_calls >= self.max_reviews:
            return ToolResult(False, {"error": f"review limit reached: {self.max_reviews} judge calls in this "
                                               "preparation attempt", "drafts_kept": sorted(self.drafts)},
                              stop="review_limit_reached")
        # The deterministic plan/citation checks that release applies run first: a review is never bought for a
        # pair already known to fail them (no Judge call, no review counted).
        known = self._plan_problems(resume_version, cover_letter_version)
        # live 2026-12-01 (prep-20261201T055513Z-8e889c): an unrendered résumé was reviewed CLEAR, then could not be
        # queued and the attempt ran out of steps; the render conditions release applies are checked first too
        for version, document in ((resume_version, "resume"), (cover_letter_version, "cover_letter")):
            rendered_before = any(d_.document == document for v_, d_ in self.drafts.items() if v_ in self.renders)
            if rendered_before and (version not in self.renders or self.renders[version].content_hash
                                    != self.drafts[version].content_hash):
                known.append(f"{version} has not been rendered since it was saved; render this exact version before "
                             "asking for a review (a review of an unrendered version cannot be released)")
        if known:
            return _error("review not requested: this pair fails the plan and citation checks that release applies; "
                          "no review was purchased", known)
        key = self._review_key(r, l)
        same = [rv for rv in self.reviews if rv.reviewed == key]
        correction_of = same[-1] if same and same[-1].status == "invalid" else None
        self.review_calls += 1
        outcome = self.reviewer(r, l, correction_of=correction_of) if correction_of is not None else self.reviewer(r, l)
        if outcome.review is None:
            return ToolResult(False, {"error": f"review not completed: {outcome.detail}",
                                      "drafts_kept": sorted(self.drafts), "package_status": "on hold"},
                              stop=outcome.stop_reason)
        self.reviews.append(outcome.review)
        obs = outcome.review.observation()
        if correction_of is not None:
            obs["correction_of"] = correction_of.review_id
        if self.max_reviews is not None:
            n = self.review_calls
            obs["judge_calls_used"] = f"{n} of {self.max_reviews}"
            if n >= self.max_reviews:
                obs["final_review"] = True
                if outcome.review.status != "clear":
                    what = ("its output failed code validation, so no valid review covers these drafts"
                            if outcome.review.status == "invalid" else "it has unresolved blocking findings")
                    obs["error"] = (f"final allowed judge call ({n} of {self.max_reviews}) is {outcome.review.status}: "
                                    f"{what}; the drafts are kept on hold")
                    return ToolResult(True, obs, stop="review_limit_reached")
        return ToolResult(True, obs)

    def _review_key(self, r: Any, l: Any) -> dict[str, Any]:
        from aiapply.judge import INSTRUCTIONS_SHA, sha
        return {"resume_version": r.version, "resume_hash": r.content_hash, "cover_letter_version": l.version,
                "cover_letter_hash": l.content_hash, "posting_id": self.posting.posting_id,
                "posting_text_sha256": sha(self.posting.text), "profile_version": self.profile.version,
                "judge_instructions_sha256": INSTRUCTIONS_SHA,
                **({"additional_evidence_sha256": self.additional_evidence.sha256}
                   if self.additional_evidence is not None else {})}

    def _clearance(self, resume_version: str, letter_version: str) -> tuple[Any, list[str]]:
        r, l = self.drafts.get(resume_version), self.drafts.get(letter_version)
        if r is None or l is None:
            return None, []  # reported by _qualifies
        want = self._review_key(r, l)
        same_pair = [rv for rv in self.reviews if rv.reviewed == want]
        if not same_pair:
            return None, [f"no judge review of this exact pair ({r.version}, {l.version}) with current content, posting, "
                          "and profile version; request_review after any change"]
        latest = same_pair[-1]
        if latest.status == "clear":
            return latest, []
        if latest.status == "blocked":
            return None, [f"{latest.review_id} has unresolved blocking findings: "
                          + "; ".join(f"{f['finding_id']} {f['issue_type']} in {f['document']} ({f['excerpt'][:60]!r})"
                                      for f in latest.blocking)]
        return None, [f"{latest.review_id} is {latest.status} (judge output failed code validation: "
                      + "; ".join(latest.problems) + "); no valid review covers this pair, so the package stays on hold"]

    def _tool_queue_for_review(self, resume_version: str, cover_letter_version: str, note: str) -> ToolResult:
        problems = self._qualifies(resume_version, "resume") + self._qualifies(cover_letter_version, "cover_letter")
        problems += self._plan_problems(resume_version, cover_letter_version)
        clearing, judge_problems = self._clearance(resume_version, cover_letter_version)
        problems += judge_problems
        if self.source and self.availability is None:
            problems.append("this is a job-board posting, and no release-time availability check is configured; "
                            "it cannot enter the review queue")
        if not self.posting_read:
            problems.append("read the posting with read_posting before queuing")
        if problems:
            return _error("queue_for_review was not accepted; the run continues", problems)
        identity = self.posting.posting_id
        if self.store is not None:
            existing = self.store.queue_entry(identity)
            if existing:
                self._emit({"actor": "database lookup", "kind": "queue_lookup", "posting_id": identity, "existing": existing})
                return _error("queue_for_review was not accepted: this job already has a queued package",
                              [f"queued by run {existing['run_id']} at {existing['queued_at']}: {existing['package_dir']}"])
        availability = None
        if self.source:
            availability = self.availability()  # deterministic release-time check (aiapply/sources/availability.py)
            self._emit({"actor": "deterministic check", "kind": "availability_check", "posting_id": identity, **availability})
            # Document completion and posting availability are separate facts (INC-018, 2026-12-01): the reviewed
            # documents are saved whatever the posting's status; an unconfirmed posting carries a warning and a
            # closed one is recorded as closed (documents kept for the record). Nothing here is for the model to fix.
        manifest = write_package(self, resume_version, cover_letter_version, note, clearing, availability)
        if self.store is not None:
            refusal = self._register(identity, resume_version, cover_letter_version, availability)
            if refusal is not None:
                return refusal
        files = ("manifest.json", "resume.pdf", "cover_letter.pdf", "resume.json", "cover_letter.json",
                 "evidence_brief.md", "posting.md") + (("additional_evidence.json",)
                                                      if self.additional_evidence is not None else ())
        payload: dict[str, Any] = {"accepted": True, "package": manifest}
        if availability is not None:
            payload["posting_availability"] = {
                "result": availability["result"], "summary": availability.get("summary"),
                "reason": availability["reason"], "checked_at": availability["checked_at"],
                "note": ("The reviewed documents are saved. Posting availability is a separate fact that the candidate "
                         "sees with the package and can check again without any model call; it is not a reason to "
                         "change the documents or return the job.")}
        return ToolResult(True, payload, terminal="queued", artifacts=[self.rel(f"package/{f}") for f in files])

    def _emit(self, event: dict[str, Any]) -> None:
        if self.emit is not None:
            self.emit(event)

    def _set_aside(self, why: str) -> str:
        """Move a written-but-unregistered package out of the way and label it, so nobody mistakes it for queued."""
        import time
        target = self.out_dir / f"package-NOT-QUEUED-{int(time.time() * 1000)}"
        self.package_dir.rename(target)
        (target / "NOT_QUEUED.txt").write_text(why + "\n", encoding="utf-8", newline="\n")
        self.package_dir = None
        return self.rel(target.name)

    def _register(self, identity: str, resume_version: str, letter_version: str, availability: Any) -> ToolResult | None:
        try:
            status, entry = self.store.try_queue(identity, run_id=self.workflow_run_id, package_dir=self.package_dir,
                                                 resume_version=resume_version, cover_letter_version=letter_version,
                                                 availability=availability, reservation=self.reservation,
                                                 profile_version=self.profile.version,
                                                 posting_text_sha256=hashlib.sha256(self.posting.text.encode("utf-8")).hexdigest())
        except Exception as exc:  # failed database write: the job must not look prepared
            moved = self._set_aside(f"The job history write failed ({type(exc).__name__}: {exc}); this package was NOT queued.")
            self._emit({"actor": "database write", "kind": "queue_write_failed", "posting_id": identity,
                        "error": f"{type(exc).__name__}: {exc}", "package_set_aside": moved})
            return _error("queue_for_review failed: the job history could not record the package, so it was not queued",
                          [f"package set aside at {moved}"])
        self._emit({"actor": "database write", "kind": "queue_write", "posting_id": identity, "result": status,
                    "entry": entry})
        if status == "reservation_lost":
            owner = (entry or {}).get("run_id")
            moved = self._set_aside(f"This run's preparation reservation was taken over (current owner: {owner}); "
                                    "this package was NOT queued.")
            return _error("queue_for_review was not accepted: this run no longer holds the preparation reservation",
                          [f"current owner run: {owner}; this attempt's package was set aside at {moved}"])
        if status == "duplicate":
            moved = self._set_aside(f"Another attempt queued this job first: {entry['package_dir']} (run {entry['run_id']}).")
            return _error("queue_for_review was not accepted: another attempt queued this job first",
                          [f"existing package: {entry['package_dir']} (run {entry['run_id']}); this attempt's package was set aside at {moved}"])
        return None

    def _tool_return_to_scout(self, reason: str, gap_requirement: str, evidence_refs: list) -> ToolResult:
        problems = [] if reason.strip() and gap_requirement.strip() else ["reason and gap_requirement must not be blank"]
        problems += self._ref_problems(evidence_refs, "evidence_refs")
        if problems:
            return _error("return_to_scout was not accepted; the run continues", problems)
        payload = {"posting_id": self.posting.posting_id, "reason": reason, "gap_requirement": gap_requirement,
                   "evidence_refs": evidence_refs, "profile_version": self.profile.version}
        return ToolResult(True, {"accepted": True, "return": payload}, terminal="returned_to_scout")

    def _tool_request_clarification(self, question: str, blocking_requirement: str) -> ToolResult:
        if not question.strip() or not blocking_requirement.strip():
            return _error("question and blocking_requirement must not be blank")
        pid = self.posting.posting_id
        memory_record = None
        if self.ask_hook is not None:
            memory_record, why = self.ask_hook(pid, question, blocking_requirement, self.posting)
            if memory_record is None:
                return _error(f"request_clarification was not accepted: {why}; the handoff message lists the saved "
                              "questions and answers for this job")
        else:
            earlier = self.store.clarification(pid) if self.store is not None else None
            if earlier or not self.clarifications.take(pid):
                return _error(f"a clarification about {pid} was already asked for this candidate; at most one per candidate "
                              "and posting; decide with the available evidence")
        payload = {"posting_id": self.posting.posting_id, "question": question,
                   "blocking_requirement": blocking_requirement}
        if memory_record is not None:
            payload["memory_id"] = memory_record["clar_id"]
        if self.store is not None:
            self.store.set_state(self.posting.posting_id, "clarification_requested", question, self.workflow_run_id,
                                 {"asked_by": "preparer", "blocking_requirement": blocking_requirement})
        return ToolResult(True, {"accepted": True, "clarification": payload}, terminal="clarification_requested")


def _error(message: str, problems: list[str] | None = None) -> ToolResult:
    out: dict[str, Any] = {"error": message}
    if problems:
        out["problems"] = problems
    return ToolResult(False, out)


UNDECIDED_LINE_REASON = "No decision was given for this line; recorded as left out."


def _complete_line_decisions(profile: Any, items: list[dict[str, Any]]) -> list[str]:
    """Add an "omit" decision (priority 5, stated reason) for each selectable line of a record planned line by line
    that the plan does not decide. Mutates ``items``; returns the refs added."""
    from aiapply.evidence import selectable_lines
    line_ref = re.compile(r"(.+):((?:edu|job|proj|cert|other)-\d+)\.(\d+)")
    decided: dict[str, tuple[str, set[int]]] = {}
    for x in items:
        m = line_ref.fullmatch(str(x.get("evidence_ref", "")))
        if m:
            decided.setdefault(m.group(2), (m.group(1), set()))[1].add(int(m.group(3)))
    added = []
    for rid, (ver, nums) in sorted(decided.items()):
        try:
            selectable = selectable_lines(profile, rid)
        except KeyError:
            continue
        for n in selectable:
            if n not in nums:
                ref = f"{ver}:{rid}.{n}"
                items.append({"evidence_ref": ref, "decision": "omit", "priority": 5, "reason": UNDECIDED_LINE_REASON,
                              "decided_by": "software"})  # a software default, never shown as the Preparer's choice
                added.append(ref)
    return added


def line_decision_problems(profile: Any, items: list[dict[str, Any]]) -> list[str]:
    """A record planned line by line needs a decision for each of its selectable lines (location/date lines are
    context, not selectable); a whole record may still be left out with one entry."""
    from aiapply.evidence import selectable_lines
    line_ref = re.compile(r"(.+):((?:edu|job|proj|cert|other)-\d+)\.(\d+)")
    decided: dict[str, set[int]] = {}
    for x in items:
        m = line_ref.fullmatch(str(x.get("evidence_ref", "")))
        if m:
            decided.setdefault(m.group(2), set()).add(int(m.group(3)))
    problems = []
    for rid, nums in sorted(decided.items()):
        try:
            selectable = selectable_lines(profile, rid)
        except KeyError:
            continue
        missing = [n for n in selectable if n not in nums]
        if missing:
            problems.append(f"{rid} is decided line by line; also decide lines {missing} (include, condense, or omit, "
                            "each with a short reason)")
    return problems


def _refs_in(document: str, content: dict[str, Any]) -> list[str]:
    if document == "resume":
        refs = list(content["summary"]["evidence_refs"])
        for sec in content["sections"]:
            for ent in sec["entries"]:
                refs.append(ent["source_ref"])
                for b in ent["bullets"]:
                    refs.extend(b["evidence_refs"])
    else:
        refs = [r for p in content["paragraphs"] for r in p["evidence_refs"]]
    return list(dict.fromkeys(refs))


def write_package(world: PreparerWorld, resume_version: str, letter_version: str, note: str,
                  clearing: Any = None, availability: Any = None) -> dict[str, Any]:
    """Write the human-review package for the exact qualifying versions. Returns the manifest.

    Files are written to a temporary directory that is renamed to ``package/`` only when
    complete, so an interrupted write never leaves a partial package under the final name.
    """
    import uuid
    final = world.out_dir / "package"
    pkg = world.out_dir / f".package-tmp-{uuid.uuid4().hex[:8]}"
    pkg.mkdir(parents=True, exist_ok=False)
    posting = world.posting
    docs: dict[str, Any] = {}
    for document, version in (("resume", resume_version), ("cover_letter", letter_version)):
        d, r = world.drafts[version], world.renders[version]
        shutil.copyfile(r.pdf_path, pkg / f"{document}.pdf")
        (pkg / f"{document}.json").write_text(json.dumps(
            {"version": version, "content_hash": d.content_hash, "saved_by": d.saved_by,
             "profile_version": world.profile.version, "content": d.content}, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8", newline="\n")
        docs[document] = {"version": version, "content_hash": d.content_hash, "measured_pages": r.pages,
                          "page_limit": "{}-{}".format(*PAGE_LIMITS[document]), "pdf": f"{document}.pdf",
                          "draft": f"{document}.json", "saved_by": d.saved_by,
                          "evidence_refs": _refs_in(document, d.content)}
    src = world.source
    fixture = f"data/jobs/{posting.posting_id}.md"
    if src:
        origin = (f"{src['retrieval']} from the {src['provider']} board `{src['board']}` at {src['retrieved_at']}\n"
                  f"- Posting page: {src['posting_url']}\n- Application link (provider's own): {src['application_url']}")
    else:
        origin = f"{posting.source} (fictional saved posting fixture `{fixture}`; NOT a verified live opportunity)"
    (pkg / "posting.md").write_text(
        f"# {posting.title}: {posting.employer}\n\n- Posting ID: {posting.posting_id}\n- Source: {origin}\n"
        f"- Location: {posting.location}\n- Posted/updated: {posting.posted_date}\n\n{posting.text}\n",
        encoding="utf-8", newline="\n")

    used = sorted({r for doc in docs.values() for r in doc["evidence_refs"]})
    lines = [f"# Evidence brief: {posting.posting_id}", "",
             f"Run mode: **{world.run_label}**"
             + (" (model actions were scripted by a test; the renderer and page counts are real)" if world.run_label == "SCRIPTED" else "")
             + f". Workflow run `{world.workflow_run_id}`.", "",
             "Status: **unapproved draft, queued for human review**. "
             + (f"Independent LLM judge: **CLEAR** ({clearing.review_id}) for exactly these versions; this is not human approval. "
                if clearing is not None else "Independent judge: **not reviewed**. ")
             + "Valid evidence IDs show that the cited records exist; the judge assesses support; a person decides.", "",
             f"Profile version: `{world.profile.version}`. Source: fictional saved posting `{fixture}`.", "",
             "## Scout assessment (from the handoff brief)", "", "| Requirement | Required | Status | Evidence |", "|---|---|---|---|"]
    for req in world.brief.get("requirements", []):
        lines.append(f"| {req['requirement']} | {'yes' if req.get('required') else 'preferred'} | {req['status']} | "
                     f"{', '.join(r.split(':')[-1] for r in req['evidence_refs']) or '—'} |")
    gaps = [f"- {g}" for g in world.brief.get("unresolved_gaps", [])] or ["- none listed"]
    lines += ["", "## Unresolved gaps", ""] + gaps
    lines += ["", "## Evidence cited in the documents", ""]
    from aiapply.additional_evidence import is_ref
    for ref in used:
        if is_ref(ref):
            item = world.additional_evidence.by_ref[ref]
            lines.append(f"- `{ref}` (additional evidence you provided): {item['text'].splitlines()[0]} "
                         f"{item['text'].splitlines()[1]}")
            continue
        rec = world.profile.resolve(ref)
        lines.append(f"- `{ref}`: {rec.title}")
    if clearing is not None:
        lines += ["", "## Judge reviews in this session", ""]
        for rv in world.reviews:
            lines.append(f"- `{rv.review_id}` on ({rv.reviewed['resume_version']}, {rv.reviewed['cover_letter_version']}): **{rv.status}**")
            for f in rv.findings:
                lines.append(f"  - {f['finding_id']} [{f['severity']}] {f['issue_type']}: \"{f['excerpt']}\" "
                             f"({f['evidence_ref'] or 'no supporting record'}) {f['explanation']}")
    if availability is not None:
        if availability["result"] != "open":
            lines += ["", "> **" + ("Posting closed" if availability["result"] == "closed" else
                                    "Posting availability not confirmed") + f"** (checked {availability['checked_at']}). "
                      + availability["reason"] + f" Posting link: {availability['application_url']}"]
        lines += ["", "## Availability check at queue time", "",
                  f"- Result: **{availability['result'].upper()}** ({availability['mode']}), checked at {availability['checked_at']}",
                  f"- Reason: {availability['reason']}",
                  f"- Application link (provider's own): {availability['application_url']}",
                  f"- {availability['corroboration']}"]
    lines += ["", f"Scout's reason: {world.brief.get('recommendation_reason', '')}", "", f"Preparer note: {note}", ""]
    (pkg / "evidence_brief.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")

    manifest = {
        "package_format": "aiapply-package-v1",
        "status": "queued_for_human_review",
        "approval": "UNAPPROVED DRAFT. The candidate must review it; nothing is submitted.",
        "independent_judge": (
            {"status": "CLEAR", "review_id": clearing.review_id, "reviewed": clearing.reviewed,
             "advisory_findings": [f for f in clearing.findings if f["severity"] == "advisory"],
             "judge_model": clearing.judge.get("api_reported_model"),
             "note": "No blocking findings for exactly these versions. LLM review is not human approval."}
            if clearing is not None else "NOT REVIEWED"),
        "mode": world.run_label,
        "workflow_run_id": world.workflow_run_id,
        "queued_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "posting": ({"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
                     "source_type": f"{src['provider']} job board posting ({src['retrieval']})", "job_board": src}
                    if src else
                    {"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
                     "fixture": fixture, "source_type": "fictional saved posting (synthetic fixture), not a verified live opportunity"}),
        "profile_version": world.profile.version,
        "documents": docs,
        "evidence_brief": "evidence_brief.md",
        "preparer_note": note,
    }
    if availability is not None:
        manifest["availability"] = availability
        if availability["result"] == "closed":
            manifest["status"] = "saved_posting_closed"
            manifest["availability_notice"] = (f"POSTING CLOSED when checked at {availability['checked_at']}: "
                                               f"{availability['reason']} The reviewed documents are kept for your "
                                               "records; this is not an open opportunity.")
        elif availability["result"] != "open":
            manifest["availability_notice"] = (f"AVAILABILITY NOT CONFIRMED when checked at {availability['checked_at']}: "
                                               f"{availability['reason']} Open the posting link to confirm it is still "
                                               "accepting applications before you use these documents.")
    if world.additional_evidence is not None:  # the exact saved-answer versions this package could cite
        (pkg / "additional_evidence.json").write_text(json.dumps(world.additional_evidence.to_json(), indent=2,
                                                                 ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        manifest["additional_evidence"] = {"file": "additional_evidence.json",
                                           "sha256": world.additional_evidence.sha256,
                                           "items": len(world.additional_evidence.items)}
    (pkg / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    pkg.rename(final)  # atomic on one filesystem: the package appears complete or not at all
    world.package_dir = final
    # Portable: relative to the workflow run directory, so it resolves under runs/ or evidence/.
    return {**manifest, "package_dir": world.rel("package")}
