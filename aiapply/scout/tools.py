"""Scout tools: fact-returning observations plus three terminal actions.

Observation tools report facts: configured employers, saved postings, posting
text, candidate evidence records, and review history. None of them judges
qualification or recommends a next step. Those choices belong to the model in
``aiapply.scout.agent.run_scout``.

Terminal actions have fixed meanings, and code enforces their contracts.
``handoff_to_preparer``
    Recommend this posting for a tailored package. Produces an opportunity
    brief for the future Preparer. Nothing is applied for or submitted.
``record_rejection``
    The posting is not worth preparing. The run ends.
``request_clarification``
    The decision depends on something only the candidate can answer. The run
    pauses with the question recorded.

Contracts checked here (a violation returns an error observation and the run continues):
the posting exists and was read with ``read_posting`` in this run; every
evidence reference resolves in the loaded profile version; a requirement marked
``met`` or ``contradicted`` cites at least one reference; a posting already
handed off in history cannot be handed off again. Whether a cited record
*supports* a claim is not checked here. That is the judge's job in a later
milestone.

Data boundary: these tools read only ``data/jobs`` (via ``aiapply.postings``),
the candidate evidence (via ``CandidateProfile.evidence_for_model``, never
``contact``), and the scenario's history. They never read ``evals/``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from aiapply.agentcore import ClarificationLedger
from aiapply.evidence import CandidateProfile
from aiapply.postings import Posting

STATUSES = ("met", "not_established", "contradicted")
TERMINAL_TOOLS = ("handoff_to_preparer", "record_rejection", "request_clarification")

_WHY = {"type": "string", "description": "One short sentence: why you are taking this action now."}
_REQUIREMENTS = {
    "type": "array",
    "description": "Posting requirements you assessed against the candidate evidence.",
    "items": {
        "type": "object",
        "properties": {
            "requirement": {"type": "string"},
            "required": {"type": "boolean", "description": "True for a hard requirement, false for preferred."},
            "status": {
                "type": "string",
                "enum": list(STATUSES),
                "description": "met: cited evidence establishes it. not_established: the evidence is silent "
                "(this does not mean the candidate lacks it). contradicted: cited evidence directly states "
                "something incompatible with it.",
            },
            "evidence_refs": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Versioned references exactly as returned by get_candidate_evidence, e.g. 'pv-…:job-01'.",
            },
        },
        "required": ["requirement", "required", "status", "evidence_refs"],
        "additionalProperties": False,
    },
}


def _fn(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    properties = {**properties, "why": _WHY}
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
        "strict": True,
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    _fn("list_employers", "List the employers configured for this candidate's search and how many saved postings each has.", {}),
    _fn(
        "search_postings",
        "Search one configured employer's postings (saved fixtures or the employer's job board). Returns summaries, "
        "including whether each posting already has a recorded disposition from an earlier session. At most 25 results "
        "are returned; use keywords to narrow a large board.",
        {"employer": {"type": "string", "description": "Employer name exactly as listed by list_employers."},
         "keywords": {"type": "string", "description": "Space-separated words; a posting matches if its title contains any of them (case-insensitive). Empty string for all."}},
    ),
    _fn("read_posting", "Read the full text of one saved posting.", {"posting_id": {"type": "string"}}),
    _fn(
        "get_candidate_evidence",
        "Return candidate evidence records with versioned references. Pass an empty list for all records.",
        {"evidence_ids": {"type": "array", "items": {"type": "string"}, "description": "e.g. ['job-01']; [] for all."}},
    ),
    _fn("check_history", "Return the earlier review history for one posting.", {"posting_id": {"type": "string"}}),
    _fn(
        "handoff_to_preparer",
        "TERMINAL. Recommend preparing a tailored résumé and cover letter for this posting, for human review. Ends the run with an opportunity brief.",
        {
            "posting_id": {"type": "string"},
            "requirements": _REQUIREMENTS,
            "unresolved_gaps": {"type": "array", "items": {"type": "string"}, "description": "Requirements the evidence does not establish."},
            "recommendation_reason": {"type": "string"},
        },
    ),
    _fn(
        "record_rejection",
        "TERMINAL. Record that this posting is not worth preparing. Ends the run.",
        {"posting_id": {"type": "string"}, "requirements": _REQUIREMENTS, "reason": {"type": "string"}},
    ),
    _fn(
        "request_clarification",
        "TERMINAL. Pause the run and ask the candidate one question whose answer is needed to decide on this posting.",
        {
            "posting_id": {"type": "string"},
            "question": {"type": "string", "description": "The question for the candidate."},
            "blocking_requirement": {"type": "string"},
            "requirements": _REQUIREMENTS,
        },
    ),
]
TOOL_NAMES = tuple(t["name"] for t in TOOL_DEFINITIONS)


@dataclass
class ToolResult:
    ok: bool
    output: dict[str, Any]
    terminal: str | None = None  # "handoff" | "rejected" | "clarification_requested" when an accepted terminal action

    def as_text(self) -> str:
        return json.dumps(self.output, ensure_ascii=False)


@dataclass
class ScoutWorld:
    """Runtime facts available to the Scout during one run."""

    profile: CandidateProfile
    postings: dict[str, Posting]
    employers: list[str]
    history: dict[str, list[dict[str, Any]]]
    run_id: str = "unset"
    read_postings: set[str] = field(default_factory=set)
    clarifications: ClarificationLedger = field(default_factory=ClarificationLedger)
    sources: Any = None  # aiapply.sources.registry.SourceRegistry for job-board employers
    emit: Any = None  # callable(event) used to record provider responses and database lookups in the trace
    store: Any = None  # aiapply.history.HistoryStore: persistent job history across runs
    reservation: Any = None  # aiapply.history.Reservation acquired at the last accepted handoff
    reservation_ttl_s: float = 900.0

    def _emit(self, event: dict[str, Any]) -> None:
        if self.emit is not None:
            self.emit(event)

    def source_of(self, posting_id: str) -> dict[str, Any] | None:
        sp = self.sources.postings.get(posting_id) if self.sources is not None else None
        return sp.source_block() if sp is not None else None

    def prior_entries(self, posting_id: str) -> list[dict[str, Any]]:
        """Scenario history plus the persistent disposition (mere discovery does not count)."""
        entries = list(self.history.get(posting_id, []))
        if self.store is not None:
            job = self.store.job(posting_id)
            if job and job["state"] != "discovered":
                entries.append({"date": job["state_at"], "action": job["state"], "note": job["state_reason"],
                                "recorded_in": "job history database"})
        return entries

    def _meta(self, posting_id: str) -> dict[str, Any]:
        sp = self.sources.postings.get(posting_id) if self.sources is not None else None
        if sp is not None:
            return {"provider": sp.provider, "board": sp.board, "source_posting_id": sp.source_posting_id,
                    "employer": sp.employer, "title": sp.title, "location": sp.location,
                    "posting_url": sp.posting_url, "application_url": sp.application_url}
        p = self.postings[posting_id]
        return {"provider": "synthetic", "board": "data/jobs", "source_posting_id": posting_id, "employer": p.employer,
                "title": p.title, "location": p.location}

    def _record(self, posting_id: str, state: str, reason: str, detail: dict[str, Any] | None = None) -> None:
        if self.store is None:
            return
        ok = self.store.set_state(posting_id, state, reason, self.run_id, detail)
        self._emit({"actor": "database write", "kind": "history_write", "posting_id": posting_id, "state": state,
                    "accepted": ok, "db": self.store.path})

    # --- dispatch ----------------------------------------------------------

    def execute(self, name: str, raw_arguments: str) -> ToolResult:
        if name not in TOOL_NAMES:
            return _error(f"unknown tool {name!r}; available tools: {list(TOOL_NAMES)}")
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

    # --- observation tools ---------------------------------------------------

    def _tool_list_employers(self) -> ToolResult:
        out = []
        for e in self.employers:
            if self.sources is not None and self.sources.has(e):
                out.append({"name": e, **self.sources.describe(e), "postings": "search to fetch"})
            else:
                out.append({"name": e, "source": "saved synthetic postings",
                            "saved_postings": sum(p.employer == e for p in self.postings.values())})
        return ToolResult(True, {"employers": out})

    def _tool_search_postings(self, employer: str, keywords: str = "") -> ToolResult:
        match = next((e for e in self.employers if e.casefold() == employer.strip().casefold()), None)
        if match is None:
            return _error(f"{employer!r} is not a configured employer; configured: {self.employers}")
        board_note: dict[str, Any] = {}
        if self.sources is not None and self.sources.has(match):
            from aiapply.sources.adapters import to_posting
            fetch = self.sources.search(match)
            self._emit({"actor": "provider response", "kind": "source_fetch", "employer": match,
                        "provider": fetch.provider, "board": fetch.board, "ok": fetch.ok, "request": fetch.request,
                        "posting_count": len(fetch.postings), "error": fetch.error,
                        "retrieval": self.sources.describe(match)["retrieval"]})
            if not fetch.ok:
                return _error(f"{match}'s {fetch.provider} board could not be read: {fetch.error}. "
                              "Other configured employers are unaffected.")
            for sp in fetch.postings:
                self.postings[sp.identity] = to_posting(sp)
            board_note = {"source": fetch.provider, "board": fetch.board, "board_posting_count": len(fetch.postings)}
        if self.store is not None:
            seen = [p for p in self.postings.values() if p.employer == match]
            renamed = {}
            for p in seen:
                r = self.store.upsert_seen(p.posting_id, self._meta(p.posting_id), self.run_id)
                if r["renamed_from"]:
                    renamed[p.posting_id] = r["renamed_from"]
            self._emit({"actor": "database lookup", "kind": "history_lookup", "employer": match,
                        "postings_recorded_as_seen": len(seen), "renamed_since_last_seen": renamed,
                        "dispositions": {p.posting_id: (self.store.job(p.posting_id) or {}).get("state") for p in seen}})
        words = [w.casefold() for w in keywords.split() if w.strip()]
        candidates = [p for p in sorted(self.postings.values(), key=lambda p: p.posting_id) if p.employer == match
                      and (not words or any(w in p.title.casefold() for w in words))]
        results = []
        for p in candidates[:25]:
            prior = self.prior_entries(p.posting_id)
            row = {"posting_id": p.posting_id, "title": p.title, "location": p.location,
                   "posted_date": p.posted_date, "previously_reviewed": bool(prior)}
            if prior:
                row["last_disposition"] = prior[-1].get("action")
            results.append(row)
        new = sum(not r["previously_reviewed"] for r in results)
        return ToolResult(True, {"employer": match, **board_note, "keywords": keywords, "results": results,
                                 "result_count": len(results), "matching_count": len(candidates),
                                 "not_previously_reviewed_count": new})

    def _tool_read_posting(self, posting_id: str) -> ToolResult:
        posting = self.postings.get(posting_id)
        if posting is None:
            return _error(f"no saved posting {posting_id!r}")
        if self.sources is not None and posting_id in self.sources.postings:
            from aiapply.sources.adapters import to_posting
            sp, request, error = self.sources.detail(posting_id)
            if request is not None:
                self._emit({"actor": "provider response", "kind": "source_fetch_posting", "posting_id": posting_id,
                            "ok": error is None, "request": request, "error": error})
            if error:
                return _error(f"the posting's description could not be fetched: {error}")
            posting = self.postings[posting_id] = to_posting(sp)
        self.read_postings.add(posting_id)
        out = {"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
               "location": posting.location, "employment_type": posting.employment_type,
               "posted_date": posting.posted_date, "text": posting.text}
        source = self.source_of(posting_id)
        if source:
            out["source"] = source
        return ToolResult(True, out)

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

    def _tool_check_history(self, posting_id: str) -> ToolResult:
        if posting_id not in self.postings:
            return _error(f"no saved posting {posting_id!r}")
        entries = self.prior_entries(posting_id)
        out: dict[str, Any] = {"posting_id": posting_id, "previously_reviewed": bool(entries), "entries": entries}
        if self.store is not None:
            out["database"] = self.store.history(posting_id)
            self._emit({"actor": "database lookup", "kind": "history_lookup", "posting_id": posting_id,
                        "state": out["database"]["state"], "queue_entry": bool(out["database"]["queue_entry"])})
        return ToolResult(True, out)

    # --- terminal actions ----------------------------------------------------

    def _check_terminal(self, posting_id: str, requirements: list[dict[str, Any]]) -> list[str]:
        problems: list[str] = []
        if posting_id not in self.postings:
            return [f"no saved posting {posting_id!r}"]
        if posting_id not in self.read_postings:
            problems.append(f"posting {posting_id} has not been read with read_posting in this run")
        for i, req in enumerate(requirements):
            label = f"requirements[{i}] ({req.get('requirement', '?')!r})"
            if req.get("status") not in STATUSES:
                problems.append(f"{label}: status must be one of {list(STATUSES)}")
            refs = req.get("evidence_refs") or []
            if req.get("status") in ("met", "contradicted") and not refs:
                problems.append(f"{label}: status {req.get('status')!r} must cite at least one evidence reference")
            for ref in refs:
                try:
                    self.profile.resolve(ref)
                except (ValueError, LookupError, KeyError) as exc:
                    problems.append(f"{label}: reference {ref!r} does not resolve ({exc})")
        return problems

    def _tool_handoff_to_preparer(self, posting_id: str, requirements: list, unresolved_gaps: list, recommendation_reason: str) -> ToolResult:
        problems = self._check_terminal(posting_id, requirements)
        if not requirements:
            problems.append("a handoff brief must list the requirements you assessed")
        if not recommendation_reason.strip():
            problems.append("recommendation_reason must not be blank")
        if any(e.get("action") == "handoff" for e in self.history.get(posting_id, [])):
            problems.append(f"posting {posting_id} was already handed off (see check_history for when and what happened)")
        if self.store is not None:
            from aiapply.history import SUPPRESSING
            job = self.store.job(posting_id)
            if job and job["state"] in SUPPRESSING:
                q = self.store.queue_entry(posting_id)
                problems.append(f"posting {posting_id} is already {job['state']} in the job history ({job['state_reason']})"
                                + (f"; existing package: {q['package_dir']}" if q else ""))
        if problems:
            return _rejected_action("handoff_to_preparer", problems)
        if self.store is not None:
            # Reserve the job before any paid Preparer/judge request (INC-008 follow-up).
            status, res = self.store.reserve(posting_id, self.run_id, self.reservation_ttl_s)
            self._emit({"actor": "database write", "kind": "reservation", "posting_id": posting_id, "result": status,
                        "reservation": res.public() if status == "acquired" else res})
            if status == "in_progress":
                return _rejected_action("handoff_to_preparer", [
                    f"preparation in progress: run {res['run_id']} reserved posting {posting_id} at {res['acquired_at']} "
                    f"(reservation active until {res['expires_at']} unless renewed). No Preparer was started for this run."])
            if status == "queued":
                return _rejected_action("handoff_to_preparer", [
                    f"already queued: run {res['run_id']} queued a package for {posting_id} at {res['queued_at']} "
                    f"({res['package_dir']}, usable={res['package_usable']}). No Preparer was started for this run."])
            self.reservation = res
        posting = self.postings[posting_id]
        brief = {
            "brief_type": "opportunity_brief",
            "run_id": self.run_id,
            "posting_id": posting_id,
            "title": posting.title,
            "employer": posting.employer,
            "profile_version": self.profile.version,
            "requirements": requirements,
            "unresolved_gaps": unresolved_gaps,
            "recommendation_reason": recommendation_reason,
            "for": "Application Preparer",
        }
        source = self.source_of(posting_id)
        if source:
            brief["source"] = source
        self._record(posting_id, "handed_off", recommendation_reason)
        return ToolResult(True, {"accepted": True, "brief": brief}, terminal="handoff")

    def _tool_record_rejection(self, posting_id: str, requirements: list, reason: str) -> ToolResult:
        problems = self._check_terminal(posting_id, requirements)
        if not reason.strip():
            problems.append("reason must not be blank")
        if problems:
            return _rejected_action("record_rejection", problems)
        record = {"posting_id": posting_id, "profile_version": self.profile.version, "requirements": requirements, "reason": reason}
        self._record(posting_id, "rejected", reason)
        return ToolResult(True, {"accepted": True, "rejection": record}, terminal="rejected")

    def _tool_request_clarification(self, posting_id: str, question: str, blocking_requirement: str, requirements: list) -> ToolResult:
        problems = self._check_terminal(posting_id, requirements)
        if not question.strip():
            problems.append("question must not be blank")
        if not blocking_requirement.strip():
            problems.append("blocking_requirement must not be blank")
        if problems:
            return _rejected_action("request_clarification", problems)
        if not self.clarifications.take():
            return _rejected_action("request_clarification", ["the one optional clarification allowed in this workflow run has already been used; decide with the available evidence"])
        record = {
            "posting_id": posting_id, "profile_version": self.profile.version, "question": question,
            "blocking_requirement": blocking_requirement, "requirements": requirements,
        }
        self._record(posting_id, "clarification_requested", question)
        return ToolResult(True, {"accepted": True, "clarification": record}, terminal="clarification_requested")


def _error(message: str) -> ToolResult:
    return ToolResult(False, {"error": message})


def _rejected_action(name: str, problems: list[str]) -> ToolResult:
    return ToolResult(False, {"error": f"{name} was not accepted; the run continues", "problems": problems})
