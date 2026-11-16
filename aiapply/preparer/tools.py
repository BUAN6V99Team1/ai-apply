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
* Valid references show only that the cited records *exist*. Whether the text
  is supported by them is the independent judge's job, which is pending (M2).
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.agentcore import ClarificationLedger
from aiapply.evidence import REPO_ROOT, CandidateProfile
from aiapply.postings import Posting
from aiapply.preparer.render import PAGE_LIMITS, Renderer, RenderError, scrub

TERMINAL_TOOLS = ("queue_for_review", "return_to_scout", "request_clarification")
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
            "heading": {"type": "string", "description": "e.g. Experience, Projects, Education, Skills"},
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
        {"evidence_ids": {"type": "array", "items": {"type": "string"}}}),
    _fn("save_resume_draft",
        "Save a complete new résumé version. The contact header is added automatically at render time; do not include name or contact details.",
        {"summary": _TEXT_WITH_REFS, "sections": _RESUME_SECTIONS}),
    _fn("save_cover_letter_draft",
        "Save a complete new cover-letter version (body paragraphs only; date, addressee, greeting, and signature are added at render time).",
        {"paragraphs": {"type": "array", "items": _TEXT_WITH_REFS}}),
    _fn("get_draft", "Return the saved content of one exact draft version.", {"version": _VERSION}),
    _fn("render_draft", "Render one exact draft version to PDF and report its measured page count.", {"version": _VERSION}),
    _fn("inspect_render", "Return the extracted text of one page of a rendered version.",
        {"version": _VERSION, "page": {"type": "integer"}}),
    _fn("queue_for_review",
        "TERMINAL. Queue an exact résumé version and cover-letter version as an unapproved draft package for the candidate's review.",
        {"resume_version": _VERSION, "cover_letter_version": _VERSION, "note": {"type": "string"}}),
    _fn("return_to_scout",
        "TERMINAL. Return this posting to the Scout because preparation uncovered a material eligibility gap.",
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

    def as_text(self) -> str:
        return json.dumps(self.output, ensure_ascii=False)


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
    clarifications: ClarificationLedger = field(default_factory=ClarificationLedger)
    package_dir: Path | None = None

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

    def _ref_problems(self, refs: list[str], label: str) -> list[str]:
        problems = []
        for ref in refs:
            try:
                self.profile.resolve(ref)
            except (ValueError, LookupError, KeyError) as exc:
                problems.append(f"{label}: reference {ref!r} does not resolve ({exc})")
        return problems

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
                    if not ent.get("bullets"):
                        p.append(f"{lab}: needs at least one bullet")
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

    def save(self, document: str, content: dict[str, Any], saved_by: str = "model") -> ToolResult:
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
        out = {"saved": version, "content_hash": draft.content_hash, "rendered": False}
        if changes:
            out["changes_from_previous"] = changes
        return ToolResult(True, out)

    # --- observation tools ------------------------------------------------------

    def _tool_read_posting(self, posting_id: str) -> ToolResult:
        if posting_id != self.posting.posting_id:
            return _error(f"this preparation is for {self.posting.posting_id}, not {posting_id!r}")
        self.posting_read = True
        p = self.posting
        return ToolResult(True, {"posting_id": p.posting_id, "title": p.title, "employer": p.employer,
                                 "location": p.location, "source": p.source, "text": p.text})

    def _tool_get_candidate_evidence(self, evidence_ids: list[str]) -> ToolResult:
        records = self.profile.evidence_for_model()
        if evidence_ids:
            known = {r["evidence_id"] for r in records}
            unknown = [i for i in evidence_ids if i not in known]
            if unknown:
                return _error(f"unknown evidence IDs {unknown}; known: {sorted(known)}")
            records = [r for r in records if r["evidence_id"] in set(evidence_ids)]
        for r in records:
            r["ref"] = str(self.profile.ref(r["evidence_id"]))
        return ToolResult(True, {"profile_version": self.profile.version, "records": records})

    def _tool_save_resume_draft(self, summary: dict, sections: list) -> ToolResult:
        return self.save("resume", {"summary": summary, "sections": sections})

    def _tool_save_cover_letter_draft(self, paragraphs: list) -> ToolResult:
        return self.save("cover_letter", {"paragraphs": paragraphs})

    def _tool_get_draft(self, version: str) -> ToolResult:
        d = self.drafts.get(version)
        if d is None:
            return _error(f"no draft {version!r}; saved: {sorted(self.drafts)}")
        return ToolResult(True, {"version": version, "saved_by": d.saved_by, "content_hash": d.content_hash, "content": d.content})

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
        return ToolResult(True, {
            "version": version, "content_hash": d.content_hash, "renderer": self.renderer.name,
            "measured_pages": out.pages, "page_limit": f"{lo}-{hi}" if lo != hi else str(hi), "within_limit": within,
            "pages": [{"page": i + 1, "characters": len(t), "last_line": (t.strip().splitlines() or [""])[-1][:120]}
                      for i, t in enumerate(texts)],
        })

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

    def _tool_queue_for_review(self, resume_version: str, cover_letter_version: str, note: str) -> ToolResult:
        problems = self._qualifies(resume_version, "resume") + self._qualifies(cover_letter_version, "cover_letter")
        if not self.posting_read:
            problems.append("read the posting with read_posting before queuing")
        if problems:
            return _error("queue_for_review was not accepted; the run continues", problems)
        manifest = write_package(self, resume_version, cover_letter_version, note)
        return ToolResult(True, {"accepted": True, "package": manifest}, terminal="queued")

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
        if not self.clarifications.take():
            return _error("the one optional clarification allowed in this workflow run has already been used; decide with the available evidence")
        payload = {"posting_id": self.posting.posting_id, "question": question,
                   "blocking_requirement": blocking_requirement}
        return ToolResult(True, {"accepted": True, "clarification": payload}, terminal="clarification_requested")


def _error(message: str, problems: list[str] | None = None) -> ToolResult:
    out: dict[str, Any] = {"error": message}
    if problems:
        out["problems"] = problems
    return ToolResult(False, out)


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


def write_package(world: PreparerWorld, resume_version: str, letter_version: str, note: str) -> dict[str, Any]:
    """Write the human-review package for the exact qualifying versions. Returns the manifest."""
    pkg = world.out_dir / "package"
    pkg.mkdir(parents=True, exist_ok=True)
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
    fixture = f"data/jobs/{posting.posting_id}.md"
    (pkg / "posting.md").write_text(
        f"# {posting.title}: {posting.employer}\n\n- Posting ID: {posting.posting_id}\n- Source: {posting.source} "
        f"(fictional saved posting fixture `{fixture}`; NOT a verified live opportunity)\n- Location: {posting.location}\n"
        f"- Posted: {posting.posted_date}\n\n{posting.text}\n", encoding="utf-8", newline="\n")

    used = sorted({r for doc in docs.values() for r in doc["evidence_refs"]})
    lines = [f"# Evidence brief: {posting.posting_id}", "",
             f"Run mode: **{world.run_label}**"
             + (" (model actions were scripted by a test; the renderer and page counts are real)" if world.run_label == "SCRIPTED" else "")
             + f". Workflow run `{world.workflow_run_id}`.", "",
             f"Status: **unapproved draft, queued for human review**. Independent judge: **PENDING (M2)**. "
             "Valid evidence IDs show that the cited records exist; they do not establish that each sentence is accurate.", "",
             f"Profile version: `{world.profile.version}`. Source: fictional saved posting `{fixture}`.", "",
             "## Scout assessment (from the handoff brief)", "", "| Requirement | Required | Status | Evidence |", "|---|---|---|---|"]
    for req in world.brief.get("requirements", []):
        lines.append(f"| {req['requirement']} | {'yes' if req.get('required') else 'preferred'} | {req['status']} | "
                     f"{', '.join(r.split(':')[-1] for r in req['evidence_refs']) or '—'} |")
    gaps = [f"- {g}" for g in world.brief.get("unresolved_gaps", [])] or ["- none listed"]
    lines += ["", "## Unresolved gaps", ""] + gaps
    lines += ["", "## Evidence cited in the documents", ""]
    for ref in used:
        rec = world.profile.resolve(ref)
        lines.append(f"- `{ref}`: {rec.title}")
    lines += ["", f"Scout's reason: {world.brief.get('recommendation_reason', '')}", "", f"Preparer note: {note}", ""]
    (pkg / "evidence_brief.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")

    manifest = {
        "package_format": "aiapply-package-v1",
        "status": "queued_for_human_review",
        "approval": "UNAPPROVED DRAFT. The candidate must review it; nothing is submitted.",
        "independent_judge": "PENDING (M2). Evidence references were checked for existence only.",
        "mode": world.run_label,
        "workflow_run_id": world.workflow_run_id,
        "queued_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "posting": {"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
                    "fixture": fixture, "source_type": "fictional saved posting (synthetic fixture), not a verified live opportunity"},
        "profile_version": world.profile.version,
        "documents": docs,
        "evidence_brief": "evidence_brief.md",
        "preparer_note": note,
    }
    (pkg / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    world.package_dir = pkg
    # Never put an absolute machine path into a trace.
    rel = str(pkg.relative_to(REPO_ROOT)) if pkg.is_relative_to(REPO_ROOT) else "<output dir outside repo>/package"
    return {**manifest, "package_dir": rel.replace("\\", "/")}
