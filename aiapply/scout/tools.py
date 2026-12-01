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
import re
from dataclasses import dataclass, field
from typing import Any

from aiapply.agentcore import ClarificationLedger
from aiapply.evidence import CandidateProfile
from aiapply.postings import Posting

STATUSES = ("met", "not_established", "contradicted", "candidate_confirmed", "accepted_by_preference")
TERMINAL_TOOLS = ("handoff_to_preparer", "record_rejection", "request_clarification")
DISCOVERY_TERMINAL_TOOLS = ("finish_search",)
DEFAULT_MAX_RESULTS = 10
FIT_STRENGTHS = ("strong", "reasonable", "stretch")  # fit-2026-11-30 (legacy moderate/partial are mapped)

_WHY = {"type": "string", "description": "One short sentence: why you are taking this action now."}
_REQUIREMENTS = {
    "type": "array",
    "description": "Posting requirements you assessed against the candidate evidence. When this posting was already "
                   "assessed (a refused attempt in this session, or a saved assessment you are rechecking), list only "
                   "the items you change; the others are kept as previously recorded (review_assessment shows them).",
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
                "something incompatible with it. candidate_confirmed: the candidate's saved answer (cite its memory_id) "
                "says so; an assertion, not evidence. accepted_by_preference: a location condition (relocation, "
                "commuting, on-site in a U.S. city) covered by the user's U.S.-wide search preference; no refs. "
                "It never covers travel: accepting any U.S. location does not establish willingness to travel.",
            },
            "evidence_refs": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Versioned references exactly as returned by get_candidate_evidence, e.g. 'pv-…:job-01'; for candidate_confirmed, the answer's ae: ref (or memory_id).",
            },
        },
        "required": ["requirement", "required", "status", "evidence_refs"],
        "additionalProperties": False,
    },
}


# recommend_posting only: support for each required item marked met (aiapply/scout/support.py). Strict schemas need
# every property, so the fields are null for items that are not required-and-met.
_REQUIREMENTS_SUPPORTED = {
    **_REQUIREMENTS,
    "description": "Posting requirements you assessed. Copy each requirement's wording from the posting, keeping its "
                   "alternatives and qualifiers. For every required item marked met give support and an explanation; "
                   "use null for the support fields of other items. When this posting was already assessed (a refused "
                   "attempt in this session, or a saved assessment you are rechecking), list only the items you "
                   "change; the others are kept as previously recorded.",
    "items": {
        **_REQUIREMENTS["items"],
        "properties": {
            **_REQUIREMENTS["items"]["properties"],
            "support": {"type": ["array", "null"], "description": "Required items marked met: one entry per record "
                        "relied on (several when the qualification needs combined evidence, e.g. dated roles). "
                        "candidate_confirmed items may quote the answer the same way.",
                        "items": {"type": "object", "properties": {
                            "ref": {"type": "string", "description": "One of this item's evidence_refs."},
                            "passage": {"type": "string", "description": "A short excerpt copied exactly from that "
                                        "record (at most 300 characters)."}},
                            "required": ["ref", "passage"], "additionalProperties": False}},
            "explanation": {"type": ["string", "null"], "description": "One sentence: how the passages "
                            "establish this requirement, including its named system, industry or environment, "
                            "credential, legal status, travel or years, if any."},
            "posting_alternative": {"type": ["string", "null"], "description": "Only when the evidence meets an "
                                    "alternative the posting itself states ('or similar ERP', 'and/or WMS', 'or 5+ "
                                    "years of ...'): that wording copied from the requirement. Otherwise null."},
        },
        "required": _REQUIREMENTS["items"]["required"] + ["support", "explanation", "posting_alternative"],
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
         "keywords": {"type": "string", "description": "Space-separated words; a posting matches if its title contains any of them (case-insensitive). Empty string for all."},
         "page": {"type": "integer", "description": "1 for the first 25 results, 2 for the next 25, and so on."}},
    ),
    _fn("read_posting", "Read the full text of one saved posting.", {"posting_id": {"type": "string"}}),
    _fn(
        "get_candidate_evidence",
        "Return candidate evidence records with versioned references. Pass an empty list for all records.",
        {"evidence_ids": {"type": "array", "items": {"type": "string"},
                          "description": "Bare IDs such as 'job-01', or full refs of the loaded profile version such as "
                                         "'pv-…:job-01'; [] for all."}},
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
            "requirements": {**_REQUIREMENTS, "description": "The blocking requirement (and any item you change). Items "
                             "already assessed for this posting are kept; list each evidence reference once."},
        },
    ),
]
TOOL_NAMES = tuple(t["name"] for t in TOOL_DEFINITIONS)

# Discovery mode (M4 workspace): the same observation tools; each investigated posting gets one
# non-terminal disposition, and the search ends with finish_search. Nothing here starts the Preparer.
_OBSERVATION_DEFINITIONS = [t for t in TOOL_DEFINITIONS if t["name"] not in TERMINAL_TOOLS]
DISCOVERY_TOOL_DEFINITIONS: list[dict[str, Any]] = _OBSERVATION_DEFINITIONS + [
    _fn(
        "recommend_posting",
        "Record this posting as a recommended match and save an opportunity brief the candidate can select. Does not "
        "start document preparation. The search continues.",
        {
            "posting_id": {"type": "string"},
            "requirements": _REQUIREMENTS_SUPPORTED,
            "unresolved_gaps": {"type": "array", "items": {"type": "string"}, "description": "Requirements the evidence does not establish."},
            "fit_reason": {"type": "string", "description": "One concrete reason this posting fits, grounded in a cited evidence record."},
            "fit_strength": {"type": "string", "enum": list(FIT_STRENGTHS),
                             "description": "strong: substantial direct support, every hard requirement met; reasonable: relevant background with some gaps; stretch: a credible transferable background with meaningful gaps. Explanatory categories, not probabilities."},
            "material_gap": {"type": "string", "description": "The most important gap the candidate should know about, or an empty string if none."},
        },
    ),
    _fn(
        "skip_posting",
        "Record that this posting is not worth preparing, with the reason. The search continues.",
        {"posting_id": {"type": "string"}, "requirements": _REQUIREMENTS, "reason": {"type": "string"}},
    ),
    _fn(
        "ask_candidate",
        "Record one optional question for the candidate about this posting. The posting waits for the answer and cannot "
        "be prepared until then; the search continues with other postings. If the same question is already waiting "
        "for the candidate on another job, this job is attached to that question instead (no new question is asked).",
        {
            "posting_id": {"type": "string"},
            "question": {"type": "string", "description": "The question for the candidate."},
            "blocking_requirement": {"type": "string"},
            "requirements": _REQUIREMENTS,
        },
    ),
    _fn(
        "next_candidates",
        "Return the next batch of plausible U.S. postings from all configured employers, ranked by the candidate's own "
        "role titles and occupation (a cheap local ranking, not an assessment; why_ranked shows the signals). Each row "
        "is a short summary; openings with the same title at one employer share a row and list every posting ID (each "
        "is a separate job). Use read_posting for the full text. Also reports how many candidates remain and progress "
        "toward the target.",
        {},
    ),
    _fn(
        "screen_listings",
        "Record your title-level screening of every row from next_candidates (titles and locations only). This "
        "prioritises investigation; it never establishes qualification or disqualification. investigate_first: read "
        "soon; potentially_relevant: plausible, kept for later; clearly_outside_scope: not worth reading for this "
        "candidate, with a basis (different_occupation only for a field the candidate's record does not include; "
        "level_far_above_record; specialty_not_in_record; other) and a reason. A qualification missing from a title "
        "is unknown, not absent. Not a job decision: nothing is recorded as skipped. With next_batch true the result "
        "also contains the next batch of rows (saves a separate next_candidates request). To keep the request short, "
        "list plain verdicts by posting ID in investigate_first and potentially_relevant, and use verdicts only for "
        "clearly_outside_scope rows (each with its basis and reason). Each row goes in exactly one place.",
        {"investigate_first": {"type": "array", "items": {"type": "string"},
                               "description": "Posting IDs to read soon (one per row; empty if none)."},
         "potentially_relevant": {"type": "array", "items": {"type": "string"},
                                  "description": "Posting IDs kept for later (one per row; empty if none)."},
         "verdicts": {"type": "array", "items": {"type": "object", "properties": {
            "posting_id": {"type": "string", "description": "A posting ID shown in a next_candidates row."},
            "verdict": {"type": "string", "enum": ["investigate_first", "potentially_relevant", "clearly_outside_scope"]},
            "basis": {"type": ["string", "null"], "enum": ["different_occupation", "level_far_above_record",
                                                          "specialty_not_in_record", "other", None],
                      "description": "clearly_outside_scope only: why. Otherwise null."},
            "reason": {"type": "string", "description": "Short; required for clearly_outside_scope."}},
            "required": ["posting_id", "verdict", "basis", "reason"], "additionalProperties": False}},
         "next_batch": {"type": "boolean"}},
    ),
    _fn(
        "read_postings",
        "Read up to 4 postings in one request, each as a compact structured view: the items under the posting's "
        "required, preferred and duty headings (copied verbatim), plus a short excerpt when the posting has no such "
        "headings. The full text is saved for the final checks; read_posting returns it in full if you need it.",
        {"posting_ids": {"type": "array", "items": {"type": "string"}, "description": "1 to 4 posting IDs."}},
    ),
    _fn(
        "screen_postings",
        "Record your screening of postings read in this session, several per request. Each entry concerns only its "
        "own posting. clear_gap: a hard requirement copied from THAT posting (keep its alternatives and qualifiers) "
        "that the evidence does not establish (not_established) or contradicts (contradicted, cite refs); recorded as "
        "a skip. not_relevant: the posting is a different occupation from what its title suggested; recorded as a "
        "skip with your reason. finalist: worth the full assessment (recommend_posting or ask_candidate) next; nothing "
        "is recorded yet. undecided: no decision now. A screening skip needs only the one decisive requirement.",
        {"decisions": {"type": "array", "items": {"type": "object", "properties": {
            "posting_id": {"type": "string"},
            "verdict": {"type": "string", "enum": ["clear_gap", "not_relevant", "finalist", "undecided"]},
            "requirement_quote": {"type": ["string", "null"], "description": "clear_gap only: the requirement "
                                  "copied exactly from this posting's required items. Otherwise null."},
            "evidence_status": {"type": ["string", "null"], "enum": ["not_established", "contradicted", None],
                                "description": "clear_gap only. Otherwise null."},
            "evidence_refs": {"type": "array", "items": {"type": "string"}, "description": "For contradicted: the "
                              "records that contradict it. Otherwise empty."},
            "reason": {"type": "string", "description": "One short sentence."}},
            "required": ["posting_id", "verdict", "requirement_quote", "evidence_status", "evidence_refs", "reason"],
            "additionalProperties": False}}},
    ),
    _fn(
        "review_assessment",
        "Return the full recorded assessment (requirements, statuses, references, reason) of a posting already "
        "decided in this search. Read-only.",
        {"posting_id": {"type": "string"}},
    ),
    _fn(
        "finish_search",
        "TERMINAL. End the search. Recommendations, skips, and questions already recorded are kept.",
        {"summary": {"type": "string", "description": "One or two sentences on what was searched and found."},
         "reason": {"type": "string", "enum": ["target_reached", "no_relevant_candidates_remain", "budget_low", "other"],
                    "description": "target_reached only when the recommendation target is met; no_relevant_candidates_remain "
                                   "when the remaining candidates are not worth reading; budget_low only when the budget "
                                   "reported by next_candidates is too small for another read and decision; other "
                                   "otherwise (explain in summary)."}},
    ),
]
DISCOVERY_TOOL_NAMES = tuple(t["name"] for t in DISCOVERY_TOOL_DEFINITIONS)
# Sessions without a prefetched pool (the offline sample plans and older scenarios) are offered the same tools
# minus next_candidates, so their recorded tool sets are unchanged in meaning.
POOLLESS_DISCOVERY_TOOL_DEFINITIONS = [t for t in DISCOVERY_TOOL_DEFINITIONS
                                       if t["name"] not in ("next_candidates", "screen_listings")]
SCREEN_VERDICTS = ("investigate_first", "potentially_relevant", "clearly_outside_scope")
_LEGACY_VERDICT = {"investigate": "investigate_first", "possible": "potentially_relevant", "set_aside": "clearly_outside_scope"}
SCOPE_FAILURE_ROWS = 3  # rows refused for 'different occupation' in a field the record includes, per call
READ_BATCH_MAX = 4


def _norm_words(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").casefold()).strip()


@dataclass
class ToolResult:
    ok: bool
    output: dict[str, Any]
    terminal: str | None = None  # "handoff" | "rejected" | "clarification_requested" when an accepted terminal action

    def as_text(self) -> str:
        return json.dumps(self.output, ensure_ascii=False, separators=(",", ":"))  # compact: fewer input tokens


@dataclass
class ScoutWorld:
    """Runtime facts available to the Scout during one run."""

    profile: CandidateProfile
    postings: dict[str, Posting]
    employers: list[str]
    history: dict[str, list[dict[str, Any]]]
    run_id: str = "unset"
    discovery: bool = False  # M4 workspace search: non-terminal dispositions, finish_search ends the run
    max_results: int = DEFAULT_MAX_RESULTS
    dispositions: dict[str, dict[str, Any]] = field(default_factory=dict)  # posting_id -> recorded disposition
    posting_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)  # text read during discovery
    candidate_id: str | None = None
    returned: set[str] = field(default_factory=set)  # postings the Preparer returned; they may be re-decided
    read_postings: set[str] = field(default_factory=set)
    clarifications: ClarificationLedger = field(default_factory=ClarificationLedger)
    sources: Any = None  # aiapply.sources.registry.SourceRegistry for job-board employers
    emit: Any = None  # callable(event) used to record provider responses and database lookups in the trace
    store: Any = None  # aiapply.history.HistoryStore: persistent job history across runs
    reservation: Any = None  # aiapply.history.Reservation acquired at the last accepted handoff
    reservation_ttl_s: float = 900.0
    us_only: bool = False  # live workspace search: postings whose location is clearly outside the U.S. are excluded
    memory: Any = None  # callable(posting_id) -> clarification memory applicable to this job (aiapply/memory.py)
    profile_memory: Any = None  # callable() -> profile-scope answers (apply across jobs)
    ask_hook: Any = None  # callable(posting_id, question, requirement, posting) -> (record | None, refusal)
    focus: set[str] = field(default_factory=set)  # postings this session may decide again (resumed after an answer)
    pool: Any = None  # aiapply.sources.pool.CandidatePool: every configured board, prefetched and locally ranked
    pool_decided: set[str] = field(default_factory=set)  # assessed in earlier sessions of this search (continuation)
    pool_errors: dict[str, str] = field(default_factory=dict)  # boards that could not be fetched this time
    budget_view: Any = None  # callable() -> the real remaining search budget (budget_facts); None offline
    targeted: bool = False  # a targeted recheck of ``focus`` after the candidate answered: decisions for it only
    supplied_read: set[str] = field(default_factory=set)  # postings whose saved text the workflow supplied (read)
    answered_memory: set[str] = field(default_factory=set)  # answered memory ids / ae: refs supplied this session
    conflicting_memory: set[str] = field(default_factory=set)  # supplied answers in conflict (not citable)
    answer_items: dict[str, dict[str, Any]] = field(default_factory=dict)  # ref / memory id -> supplied question+answer
    additional_evidence: Any = None  # callable(posting_id | None, posting_text) -> additional_evidence.Snapshot
    search_preferences: dict[str, Any] = field(default_factory=dict)  # user-configured search scope (not evidence)
    omission_warned: set[str] = field(default_factory=set)  # postings already told about unassessed requirements
    support_warned: set[str] = field(default_factory=set)  # postings already reminded about qualifiers not shown
    prior_snapshots: dict[str, dict[str, Any]] = field(default_factory=dict)  # postings read in an earlier session
    prior_assessments: dict[str, dict[str, Any]] = field(default_factory=dict)  # completed in earlier sessions
    listing_verdicts: dict[str, dict[str, Any]] = field(default_factory=dict)  # listing-level screening (not decisions)
    shown_rows: dict[str, list[str]] = field(default_factory=dict)  # a row's first posting ID -> every ID in that row
    current_rows: list[str] = field(default_factory=list)  # first posting IDs of the latest batch's rows
    finalists: set[str] = field(default_factory=set)  # screened as worth the full assessment (not yet decided)
    saved_prospects: list[str] = field(default_factory=list)  # title-screened earlier, retained, unread (ranked)
    scope_failures: int = 0  # screen_listings calls that excluded several in-field titles as 'different occupation'
    screening_skips: dict[str, str] = field(default_factory=dict)  # posting -> clear_gap / not_relevant
    # The latest requirement list submitted for a posting in this session (accepted or refused). A correction, or a
    # recheck of a saved assessment, may restate only the items it changes; the others are kept (live cost review
    # 2026-12-01: each refusal re-sent a whole ~2,000-token assessment).
    drafts: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    light: bool = False  # light discovery (aiapply/scout/light.py): next_prospects + record_decisions
    light_shown: set[str] = field(default_factory=set)  # postings shown by next_prospects (or supplied) this session
    contract_warned: set[str] = field(default_factory=set)  # postings already told about support-contract problems
    skip_warned: set[str] = field(default_factory=set)  # postings already reminded that met items show a connection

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
        names = DISCOVERY_TOOL_NAMES if self.discovery else TOOL_NAMES
        if self.discovery and self.light:  # light discovery: its own decision tools plus the observation tools
            names = ("next_prospects", "record_decisions", "get_candidate_evidence", "read_posting", "finish_search")
        if name not in names:
            return _error(f"unknown tool {name!r}; available tools: {list(names)}")
        try:
            args = json.loads(raw_arguments or "{}")
        except json.JSONDecodeError as exc:
            return _error(f"arguments are not valid JSON: {exc}")
        if not isinstance(args, dict):
            return _error("arguments must be a JSON object")
        args.pop("why", None)
        pid = args.get("posting_id")
        if isinstance(pid, str) and pid not in self.postings and pid not in self.posting_snapshots:
            # live 2026-12-01: "greenhouse:5261730007" (board dropped) was refused; one unique match is used instead
            tail = pid.rsplit(":", 1)[-1]
            known = set(self.postings) | set(self.posting_snapshots) | (set(self.sources.postings) if self.sources else set())
            hits = [k for k in known if k.rsplit(":", 1)[-1] == tail and k.split(":", 1)[0] == pid.split(":", 1)[0]]
            if len(hits) == 1:
                args["posting_id"] = hits[0]
        try:
            result = getattr(self, f"_tool_{name}")(**args)
        except TypeError as exc:
            return _error(f"bad arguments for {name}: {exc}")
        if (self.targeted and result.ok and result.terminal in (None, "search_complete")
                and name in ("recommend_posting", "skip_posting", "ask_candidate")
                and self.focus and all(p in self.dispositions for p in self.focus)):
            # A targeted recheck ends once its job has a recorded decision: no separate paid finish request.
            counts: dict[str, int] = {}
            for d in self.dispositions.values():
                counts[d["disposition"]] = counts.get(d["disposition"], 0) + 1
            return ToolResult(True, {**result.output, "search": {
                "summary": "Targeted recheck recorded its decision.", "counts": counts, "reason": "reassessment_complete",
                "recommended": self._recommended_count(), "target": self.max_results}}, terminal="search_finished")
        return result

    # --- observation tools ---------------------------------------------------

    def _tool_list_employers(self) -> ToolResult:
        if self.pool is not None:
            rows = [{"name": e, "fetched": s["fetched"], "outside_us_excluded": s["outside_us"],
                     "us_or_unknown_location": s["us_or_unknown"], "title_matches_candidate_terms": s["title_match"],
                     **({"board_unavailable": self.pool_errors[e]} if e in self.pool_errors else {})}
                    for e, s in self.pool.stats.items()]
            return ToolResult(True, {"employers": rows, "candidate_pool": len(self.pool.candidates),
                                     "remaining_unoffered": len(self._remaining()),
                                     "note": "next_candidates returns ranked batches from all employers; search_postings "
                                             "searches one employer by title keywords."})
        out = []
        for e in self.employers:
            if self.sources is not None and self.sources.has(e):
                out.append({"name": e, **self.sources.describe(e), "postings": "search to fetch"})
            else:
                out.append({"name": e, "source": "saved synthetic postings",
                            "saved_postings": sum(p.employer == e for p in self.postings.values())})
        return ToolResult(True, {"employers": out})

    def _remaining(self) -> list:
        decided = set(self.dispositions) | self.pool_decided
        return self.pool.remaining(decided) if self.pool is not None else []

    def _tool_next_candidates(self) -> ToolResult:
        if self.pool is None:
            return _error("next_candidates is not available in this session; use search_postings")
        unread_saved = [p for p in self.saved_prospects if p not in self.read_postings and p not in self.dispositions]
        if unread_saved:  # 2026-11-30: no new title screening while already-screened prospects wait to be read
            # 2026-12-01: answered with the prospects themselves (it was a refusal; four of them in one live search)
            rows = []
            for pid in unread_saved[:8]:
                sp = self.sources.postings.get(pid) if self.sources is not None else None
                rows.append({"posting_id": pid, "title": getattr(sp, "title", None), "employer": getattr(sp, "employer", None)})
            out = {"saved_prospects_to_read_first": rows, "saved_prospects_unread": len(unread_saved),
                   "note": "These were kept by earlier title screens and are not read yet; new titles follow once they "
                           "are read (read_postings reads up to 4 per request)."}
            if callable(self.budget_view):
                out["budget"] = self.budget_view()
            return ToolResult(True, out)
        waiting = self._unscreened_rows()
        if waiting and len(waiting) <= max(1, len(self.current_rows) // 10):
            # a few rows left without a verdict (live 2026-12-01: one row cost two paid requests) go back to the pool:
            # they are offered again later, never lost and never judged
            back = {m for pid in waiting for m in self.shown_rows.get(pid, [pid])}
            self.pool.offered = [x for x in self.pool.offered if x not in back]
            self.current_rows = [r for r in self.current_rows if r not in waiting]
            waiting = []
        if waiting:  # live 2026-11-29: rows were shown and never judged, so the next batch waits for this one
            return _error(f"{len(waiting)} of the {len(self.current_rows)} rows in the current batch have no verdict yet "
                          f"(for example {waiting[:5]}). Record a verdict for every row with screen_listings "
                          "(possible keeps an uncertain listing) before asking for more rows.")
        from aiapply.sources.adapters import to_posting
        from aiapply.sources.pool import SCREEN_BATCH_SIZE, SCREEN_PER_EMPLOYER
        batch = self.pool.next_batch(size=getattr(self.pool, "screen_size", SCREEN_BATCH_SIZE),
                                     per_employer=getattr(self.pool, "screen_per_employer", SCREEN_PER_EMPLOYER),
                                     decided=set(self.dispositions) | self.pool_decided | set(self.listing_verdicts))
        for c in batch:
            sp = self.sources.postings.get(c.identity)
            if sp is not None and c.identity not in self.postings:
                self.postings[c.identity] = to_posting(sp)
        if self.store is not None:  # offered postings are recorded as seen, with their listing metadata
            for c in batch:
                if c.identity in self.postings:
                    self.store.upsert_seen(c.identity, self._meta(c.identity), self.run_id)
        rows, current = [], []
        for group in (self.pool.last_rows() or [[c] for c in batch]):
            row = group[0].summary()
            row["why_ranked"] = "; ".join(row.get("why_ranked") or [])[:140]  # compact: one short line
            self.shown_rows[group[0].identity] = [c.identity for c in group]
            current.append(group[0].identity)
            if len(group) > 1:  # distinct openings with one title: one row, every posting ID kept
                row["same_title_openings"] = [{"posting_id": c.identity, "location": c.location[:60],
                                               "us_location_eligibility": c.eligibility} for c in group[1:]]
            rows.append(row)
        self.current_rows = current
        n = len(self.pool.batches) + 1
        self.pool.batches.append({"batch": n, "postings": [c.identity for c in batch],
                                  "employers": sorted({c.employer for c in batch})})
        rec = self._recommended_count()
        from aiapply.sources.pool import candidate_roles
        out = {"batch": n, "screen_against_candidate_roles": candidate_roles(self.profile),
               "candidates": rows, "remaining_after_this_batch": len(self._remaining()),
               "eligible_recommendations_so_far": rec, "target": self.max_results,
               "screened_so_far": len(self.listing_verdicts),
               "note": "Titles and locations only (not an assessment). Record verdicts with screen_listings; read "
                       "postings before recording a disposition."
               + ("" if batch else " No candidates remain in the pool.")}
        observed = self._observed_eligibility({c.employer for c in batch})
        if observed:
            out["observed_in_this_session"] = observed
        if callable(self.budget_view):
            out["budget"] = self.budget_view()
        return ToolResult(True, out)

    def _in_field(self, title: str) -> dict[str, list[str]]:
        """Occupation groups of a title that the candidate's record includes (with the records behind them)."""
        from aiapply.sources.pool import candidate_groups, occupation_groups
        if not hasattr(self, "_groups_cache"):
            self._groups_cache = candidate_groups(self.profile)
        return {g: self._groups_cache[g] for g in occupation_groups(title) if g in self._groups_cache}

    def _tool_screen_listings(self, verdicts: list | None = None, next_batch: bool = False,
                              investigate_first: list | None = None,
                              potentially_relevant: list | None = None) -> ToolResult:
        if self.pool is None:
            return _error("screen_listings is available only with next_candidates batches")
        # compact lists (2026-12-01: 40 per-row objects cost about 2,100 output tokens per batch); same verdicts
        # an ID given in more than one place keeps the strongest statement (exclusion, then investigate_first);
        # live 2026-12-01: the same 35 IDs were sent in all three lists
        excluded = {(v or {}).get("posting_id") for v in verdicts or [] if (v or {}).get("verdict") == "clearly_outside_scope"}
        first = [p for p in investigate_first or [] if isinstance(p, str) and p not in excluded]
        later = [p for p in potentially_relevant or [] if isinstance(p, str) and p not in excluded and p not in set(first)]
        listed = set(first) | set(later)
        verdicts = [v for v in verdicts or [] if (v or {}).get("posting_id") not in listed
                    or (v or {}).get("verdict") == "clearly_outside_scope"] + [
            {"posting_id": p, "verdict": "investigate_first", "basis": None, "reason": ""} for p in first] + [
            {"posting_id": p, "verdict": "potentially_relevant", "basis": None, "reason": ""} for p in later]
        shown = {pid for ids in self.shown_rows.values() for pid in ids}
        recorded, refused = {k: 0 for k in SCREEN_VERDICTS}, []
        scope_refused = 0
        for i, v in enumerate(verdicts or []):
            v = v or {}
            pid, reason = v.get("posting_id"), (v.get("reason") or "").strip()
            verdict = _LEGACY_VERDICT.get(v.get("verdict"), v.get("verdict"))
            basis = v.get("basis") or ("different_occupation" if v.get("verdict") == "set_aside" else None)
            if pid not in shown:
                refused.append(f"verdicts[{i}]: {pid!r} was not shown in a next_candidates row in this session")
                continue
            if verdict not in SCREEN_VERDICTS:
                refused.append(f"verdicts[{i}]: verdict must be one of {list(SCREEN_VERDICTS)}")
                continue
            if verdict == "clearly_outside_scope" and (not reason or not basis):
                refused.append(f"verdicts[{i}] ({pid}): clearly_outside_scope needs a basis and a short reason")
                continue
            if pid in self.dispositions:
                refused.append(f"verdicts[{i}] ({pid}): already has a recorded disposition")
                continue
            title = self.sources.postings[pid].title if self.sources is not None and pid in self.sources.postings else ""
            fields = self._in_field(title) if verdict == "clearly_outside_scope" and basis == "different_occupation" else {}
            if fields:  # consistency with the candidate's own record, not a qualification decision
                scope_refused += 1
                refused.append(f"verdicts[{i}] ({pid}, {title!r}): the candidate's record includes "
                               + "; ".join(f"{g} ({', '.join(ids)})" for g, ids in fields.items())
                               + ", so this is not a different occupation. Use potentially_relevant, or "
                                 "clearly_outside_scope with basis level_far_above_record or specialty_not_in_record "
                                 "and say what in the title puts it there")
                continue
            for member in self.shown_rows.get(pid, [pid]):  # a row's same-title openings share its verdict
                if member not in self.dispositions:
                    self.listing_verdicts[member] = {"verdict": verdict, "basis": basis, "reason": reason[:200],
                                                     "batch": len(self.pool.batches), "row": pid}
            recorded[verdict] += 1
        if scope_refused >= SCOPE_FAILURE_ROWS:
            self.scope_failures += 1
            if self.scope_failures >= 2:  # the same broad exclusion again: stop rather than scale the mistake
                return ToolResult(True, {"stopped": "screening_scope_failure", "refused": refused[:10],
                                         "search": {"summary": "Stopped: title screening again excluded several "
                                                               "titles in fields the candidate's record includes.",
                                                    "counts": {}, "reason": "screening_scope_failure",
                                                    "recommended": self._recommended_count(),
                                                    "target": self.max_results}},
                                  terminal="screening_scope_failure")
        unread = [p for p, x in self.listing_verdicts.items() if x["verdict"] == "investigate_first"
                  and p not in self.read_postings and p not in self.dispositions]
        out: dict[str, Any] = {"recorded_rows": recorded, "model_screened_total": len(self.listing_verdicts),
                               "investigate_not_yet_read": unread[:20]}
        if len(unread) > 20:
            out["investigate_not_yet_read_more"] = len(unread) - 20
        if refused:
            out["refused"] = refused[:10]
        waiting = self._unscreened_rows()
        if waiting:
            out["rows_in_current_batch_without_verdict"] = waiting[:40]
        if next_batch and waiting:
            out["next_batch_not_returned"] = ("every row of the current batch needs a verdict first; possible keeps an "
                                              "uncertain listing")
        elif next_batch:
            nxt = self._tool_next_candidates()
            out["next_batch"] = nxt.output
        return ToolResult(True, out)

    def _unscreened_rows(self) -> list[str]:
        """Rows of the latest batch with neither a listing verdict nor a recorded disposition."""
        return [pid for pid in self.current_rows if pid not in self.listing_verdicts and pid not in self.dispositions]

    def _fetch_for_read(self, posting_id: str) -> tuple[Any, str | None]:
        """The posting with its description, from saved text of an earlier session or the board (no model)."""
        prior = self.prior_snapshots.get(posting_id)
        if prior and prior.get("text"):
            self.posting_snapshots[posting_id] = {**prior}
            return self.postings.get(posting_id), None
        if self.sources is not None and posting_id in self.sources.postings:
            from aiapply.sources.adapters import to_posting
            sp, request, error = self.sources.detail(posting_id)
            if request is not None:
                self._emit({"actor": "provider response", "kind": "source_fetch_posting", "posting_id": posting_id,
                            "ok": error is None, "request": request, "error": error})
            if error:
                return None, f"the posting's description could not be fetched: {error}"
            self.postings[posting_id] = to_posting(sp)
        posting = self.postings.get(posting_id)
        if posting is None:
            return None, f"no saved posting {posting_id!r}"
        snap = {"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
                "location": posting.location, "employment_type": posting.employment_type,
                "posted_date": posting.posted_date, "text": posting.text, "source_label": posting.source}
        source = self.source_of(posting_id)
        if source:
            snap["source"] = source
        if self.us_only:
            snap["us_location_eligibility"] = self.eligibility(posting_id)
        self.posting_snapshots[posting_id] = snap
        return posting, None

    def _tool_read_postings(self, posting_ids: list) -> ToolResult:
        from aiapply.scout.requirements import item_preferred, posting_items
        ids = [str(x) for x in (posting_ids or [])]
        if not ids or len(ids) > READ_BATCH_MAX or len(set(ids)) != len(ids):
            return _error(f"give 1 to {READ_BATCH_MAX} distinct posting IDs")
        views, problems = [], []
        for pid in ids:
            self._known(pid)
            if pid not in self.postings and not (self.sources is not None and pid in self.sources.postings):
                problems.append(f"no saved posting {pid!r}")
                continue
            posting, err = self._fetch_for_read(pid)
            if err:
                problems.append(f"{pid}: {err}")
                continue
            self.read_postings.add(pid)
            snap = self.posting_snapshots[pid]
            text = snap.get("text") or ""
            groups: dict[str, list[str]] = {"required": [], "preferred": [], "duties": [], "unclassified": []}
            for kind, heading, item in posting_items(text):
                item = item[:300]
                if kind == "required" and not item_preferred(item):
                    groups["required"].append(item)
                elif kind == "preferred" or (kind == "required" and item_preferred(item)):
                    groups["preferred"].append(item)
                elif kind == "duty":
                    groups["duties"].append(item)
                elif kind == "review":
                    groups["unclassified"].append(item)
            view = {"posting_id": pid, "title": snap.get("title"), "employer": snap.get("employer"),
                    "location": (snap.get("location") or "")[:80],
                    "required": groups["required"][:16], "preferred": groups["preferred"][:10],
                    "duties": groups["duties"][:6]}
            if snap.get("us_location_eligibility"):
                view["us_location_eligibility"] = snap["us_location_eligibility"]
            if groups["unclassified"]:
                view["under_other_headings_after_requirements"] = groups["unclassified"][:8]
            if len(groups["required"]) < 2:  # no clear requirement headings: give the reader the text itself
                view["text_excerpt"] = text[:2500]
                view["note"] = "No clear requirement headings; the excerpt is the posting's own text."
            omitted = {k: len(v) - n for k, v, n in (("required", groups["required"], 16),
                                                     ("preferred", groups["preferred"], 10),
                                                     ("duties", groups["duties"], 6)) if len(v) > n}
            if omitted:
                view["more_items_in_full_text"] = omitted
            views.append(view)
        out: dict[str, Any] = {"postings": views}
        if problems:
            out["problems"] = problems
        return ToolResult(bool(views), out)

    _ALTERNATIVE = re.compile(r"\b(or|and/or|equivalent|similar|comparable|related field)\b", re.IGNORECASE)

    @staticmethod
    def _norm_quote(text: str) -> str:
        t = (text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
        t = t.replace("–", "-").replace("—", "-")
        return re.sub(r"\s+", " ", t).strip().strip("-•* ").casefold()

    def _gap_problems(self, pid: str, quote: str, status: str | None, refs: list) -> list[str]:
        """Consistency of a screening skip with its own posting (never a qualification judgment)."""
        from aiapply.scout.requirements import item_preferred, listed_as_preferred, posting_items
        text = (self.posting_snapshots.get(pid) or {}).get("text") or ""
        q = self._norm_quote(quote)
        if len(q) < 8:
            return ["requirement_quote must copy the requirement from the posting"]
        if q not in self._norm_quote(text):
            return [f"requirement_quote is not in the text of {pid}; copy it exactly from this posting's own items"]
        from aiapply.scout.requirements import is_application_instruction, is_legal_prerequisite
        if status == "not_established" and (is_legal_prerequisite(quote) or re.search(r"\btravel", quote, re.I)):
            return ["unknown legal eligibility or travel is pending, not a clear gap; use ask_candidate (it attaches to "
                    "an existing question if one is waiting)"]
        if is_application_instruction(quote):
            return ["the quoted item is an application instruction (what to send with an application), not a "
                    "qualification; it is never a clear gap"]
        if status not in ("not_established", "contradicted"):
            return ["evidence_status must be not_established or contradicted for clear_gap"]
        if status == "contradicted":
            if not refs:
                return ["contradicted must cite the records that contradict the requirement"]
            for ref in refs:
                try:
                    self.profile.resolve(ref)
                except (ValueError, LookupError, KeyError):
                    if ref not in self.answered_memory:
                        return [f"reference {ref!r} does not resolve"]
        for kind, heading, item in posting_items(text):
            n = self._norm_quote(item)
            if q not in n:
                continue
            if kind == "preferred" or item_preferred(item):
                return [f"the quoted item is listed as preferred ({heading or 'preferred'}); a missing preferred "
                        "qualification is not a clear gap"]
            if kind == "duty":
                return [f"the quoted item is a job duty (under {heading!r}), not a required prior qualification"]
            rest = n.replace(q, " ")
            if n != q and self._ALTERNATIVE.search(rest):
                return [f"the posting's item reads {item[:200]!r}; it states an alternative or qualifier your quote "
                        "leaves out. Quote the whole item, and record clear_gap only if the evidence meets no branch"]
            return []
        heading = listed_as_preferred(quote, text)
        if heading:
            return [f"the quoted requirement is under the posting's preferred heading ({heading!r})"]
        return []

    def _tool_screen_postings(self, decisions: list) -> ToolResult:
        results, any_ok = [], False
        for i, d in enumerate(decisions or []):
            d = d or {}
            pid, verdict, reason = d.get("posting_id"), d.get("verdict"), (d.get("reason") or "").strip()
            problems: list[str] = []
            if pid not in self.read_postings and pid not in self.supplied_read:
                problems.append(f"{pid} has not been read in this session (read_postings or read_posting)")
            elif self.targeted and self.focus and pid not in self.focus:
                problems.append("this is a targeted recheck; screen only the rechecked posting")
            elif pid in self.dispositions and pid not in self.focus and pid not in self.returned:
                problems.append(f"{pid} already has a recorded disposition")
            elif verdict not in ("clear_gap", "not_relevant", "finalist", "undecided"):
                problems.append("verdict must be clear_gap, not_relevant, finalist, or undecided")
            elif verdict in ("clear_gap", "not_relevant") and not reason:
                problems.append("a reason is required")
            elif verdict == "not_relevant" and self._in_field((self.posting_snapshots.get(pid) or {}).get("title")
                                                              or (self.postings[pid].title if pid in self.postings else "")):
                fields = self._in_field((self.posting_snapshots.get(pid) or {}).get("title")
                                        or self.postings[pid].title)
                problems.append("the candidate's record includes " + ", ".join(fields) + ", so this posting is not "
                                "outside the candidate's occupations; record clear_gap with the decisive required "
                                "item, or finalist")
            elif verdict == "clear_gap":
                problems = self._gap_problems(pid, d.get("requirement_quote") or "", d.get("evidence_status"),
                                              d.get("evidence_refs") or [])
            if problems:
                results.append({"posting_id": pid, "accepted": False, "problems": problems})
                continue
            any_ok = True
            if verdict in ("clear_gap", "not_relevant"):
                reqs = [] if verdict == "not_relevant" else [{
                    "requirement": d["requirement_quote"].strip(), "required": True, "status": d["evidence_status"],
                    "evidence_refs": list(d.get("evidence_refs") or [])}]
                self.dispositions[pid] = {"disposition": "skipped", "skip": {
                    "posting_id": pid, "profile_version": self.profile.version, "requirements": reqs,
                    "reason": reason, "screening": verdict}}
                self.screening_skips[pid] = verdict
                self.finalists.discard(pid)
                self._record(pid, "rejected", reason)
                results.append({"posting_id": pid, "accepted": True, "recorded": "skipped"})
            elif verdict == "finalist":
                self.finalists.add(pid)
                results.append({"posting_id": pid, "accepted": True, "recorded": "finalist (not yet a decision)"})
            else:
                results.append({"posting_id": pid, "accepted": True, "recorded": "nothing"})
        out = {"results": results, "finalists_not_yet_decided": sorted(p for p in self.finalists
                                                                         if p not in self.dispositions)}
        if callable(self.budget_view):
            out["budget"] = self.budget_view()
        return ToolResult(any_ok, out)

    _ELIGIBILITY = re.compile(r"u\.?\s?s\.?\s+person|citizen|security clearance|\bclearance\b|\bitar\b|export[- ]control",
                              re.IGNORECASE)

    def _observed_eligibility(self, employers: set[str]) -> list[dict[str, Any]]:
        """Counts, per employer in this batch, of postings INSPECTED IN THIS SESSION whose recorded assessment lists an
        unresolved legal-eligibility requirement (U.S. person, citizenship, clearance, export control). A fact about
        those postings only; it says nothing about the employer's other postings."""
        out = []
        for emp in sorted(employers):
            seen = [(pid, d) for pid, d in self.dispositions.items() if pid in self.postings
                    and self.postings[pid].employer == emp]
            if len(seen) < 2:
                continue

            def unresolved_eligibility(d: dict[str, Any]) -> bool:
                rec = d.get("skip") or d.get("question") or d.get("brief") or {}
                return any(r.get("required") and r.get("status") in ("not_established", "contradicted")
                           and self._ELIGIBILITY.search(r.get("requirement", "")) for r in rec.get("requirements", []))
            k = sum(unresolved_eligibility(d) for _, d in seen)
            if k:
                out.append({"employer": emp, "inspected_this_session": len(seen),
                            "with_unresolved_legal_eligibility_requirement": k,
                            "scope": "only the postings inspected in this session; not a rule about this employer"})
        return out

    def _tool_search_postings(self, employer: str, keywords: str = "", page: int = 1) -> ToolResult:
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
        if self.store is not None and self.pool is None:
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
        excluded = 0
        if self.us_only:
            kept = []
            for p in candidates:
                if self.eligibility(p.posting_id) == "non_us":
                    excluded += 1
                else:
                    kept.append(p)
            candidates = kept
        if self.pool is not None:
            from aiapply.sources.pool import profile_terms, score_title
            terms = profile_terms(self.profile, getattr(self, "role_focus", "") or "")
            candidates.sort(key=lambda p: (-score_title(p.title, terms)[0], p.title, p.posting_id))
        page = max(1, int(page or 1))
        shown = candidates[(page - 1) * 25: page * 25]
        if self.store is not None and self.pool is not None:
            for p in shown:
                self.store.upsert_seen(p.posting_id, self._meta(p.posting_id), self.run_id)
        results = []
        for p in shown:
            prior = self.prior_entries(p.posting_id)
            row = {"posting_id": p.posting_id, "title": p.title, "location": p.location,
                   "posted_date": p.posted_date, "previously_reviewed": bool(prior)}
            if self.us_only:
                row["us_location_eligibility"] = self.eligibility(p.posting_id)
            if prior:
                row["last_disposition"] = prior[-1].get("action")
            results.append(row)
        new = sum(not r["previously_reviewed"] for r in results)
        out = {"employer": match, **board_note, "keywords": keywords, "results": results, "page": page,
               "result_count": len(results), "matching_count": len(candidates), "not_previously_reviewed_count": new,
               "more_results": len(candidates) > page * 25}
        if self.us_only:
            out["excluded_outside_us"] = excluded
            out["note"] = ("U.S. roles only: postings whose location is clearly outside the U.S. are excluded; "
                           "'unknown' means the posting does not say, and the candidate will see that.")
        return ToolResult(True, out)

    def eligibility(self, posting_id: str) -> str:
        from aiapply.sources.location import us_eligibility
        sp = self.sources.postings.get(posting_id) if self.sources is not None else None
        p = self.postings.get(posting_id)
        if sp is not None:
            return us_eligibility(sp.location, sp.extra)
        return us_eligibility(p.location if p else "")

    def _known(self, posting_id: str) -> bool:
        """True when the posting can be used by ID: seen in this session, or saved in an earlier session of this
        search (its snapshot is then loaded; nothing is fetched)."""
        if posting_id in self.postings:
            return True
        snap = self.prior_snapshots.get(posting_id)
        if snap and snap.get("text"):
            self.posting_snapshots.setdefault(posting_id, {**snap})  # the text later checks read (preferred headings)
            from aiapply.postings import Posting
            self.postings[posting_id] = Posting(
                posting_id=posting_id, title=snap.get("title") or "", employer=snap.get("employer") or "",
                location=snap.get("location") or "", employment_type=snap.get("employment_type") or "",
                posted_date=snap.get("posted_date") or "", source=snap.get("source_label") or "saved posting",
                text=snap["text"])
            return True
        return False

    def _tool_read_posting(self, posting_id: str) -> ToolResult:
        self._known(posting_id)
        posting = self.postings.get(posting_id)
        if posting is None:
            return _error(f"no saved posting {posting_id!r}")
        prior = self.prior_snapshots.get(posting_id)
        if prior and prior.get("text"):  # read in an earlier session of this search: reuse, no new request
            self.read_postings.add(posting_id)
            out = {k: prior[k] for k in ("posting_id", "title", "employer", "location", "employment_type", "posted_date",
                                         "text", "source", "us_location_eligibility") if k in prior}
            out["note"] = "Saved text from an earlier session of this search (not fetched again)."
            self.posting_snapshots[posting_id] = {**prior}
            return ToolResult(True, out)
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
        if self.us_only:
            out["us_location_eligibility"] = self.eligibility(posting_id)
        self.posting_snapshots[posting_id] = {**out, "source_label": posting.source}
        return ToolResult(True, out)

    def _tool_get_candidate_evidence(self, evidence_ids: list[str]) -> ToolResult:
        records = self.profile.evidence_for_model()
        from aiapply.scout.requirements import bare_evidence_ids
        # blanks and the bare profile version name no record: they mean "all records" (two live calls passed them)
        evidence_ids = [i for i in (evidence_ids or []) if str(i).strip() and str(i).strip() != self.profile.version]
        evidence_ids, bad = bare_evidence_ids(evidence_ids, self.profile.version)
        if bad:
            return _error(bad)
        if evidence_ids:
            known = {r["evidence_id"] for r in records}
            unknown = [i for i in evidence_ids if i not in known]
            if unknown:
                return _error(f"unknown evidence IDs {unknown}; known: {sorted(known)}")
            records = [r for r in records if r["evidence_id"] in set(evidence_ids)]
        for r in records:
            r["ref"] = str(self.profile.ref(r["evidence_id"]))
        out: dict[str, Any] = {"profile_version": self.profile.version, "records": records}
        if self.additional_evidence is not None:
            snap = self.additional_evidence(None, "")
            if snap.items:
                out["additional_evidence"] = snap.for_model()
                self._note_snapshot(snap)
                self._emit({"actor": "database lookup", "kind": "memory_retrieval", "via": "get_candidate_evidence",
                            "posting_id": None, "memory_ids": [i["memory_id"] for i in snap.items],
                            "additional_evidence_sha256": snap.sha256, "supplied": snap.items})
        elif self.profile_memory is not None:
            mem = self.profile_memory()
            if mem:
                out["candidate_assertions"] = mem
                out["candidate_assertions_note"] = ("Answers the candidate gave to earlier questions and marked as applying "
                                                    "to any job. They are candidate-provided assertions, not evidence "
                                                    "records, and have no refs.")
                self.answered_memory |= {m["memory_id"] for m in mem if m.get("status") == "answered"}
                self._note_answers([m for m in mem if m.get("status") == "answered"])
                self._emit({"actor": "database lookup", "kind": "memory_retrieval", "via": "get_candidate_evidence",
                            "posting_id": None, "memory_ids": [m["memory_id"] for m in mem], "supplied": mem})
        return ToolResult(True, out)

    def _note_answers(self, items: list[dict[str, Any]]) -> None:
        """Keep the question and answer of each supplied answer, so a citation can be checked against what the
        answer actually says (memory scope, 2026-11-30)."""
        for i in items or []:
            if isinstance(i, dict) and i.get("question") and i.get("answer"):
                for k in (i.get("memory_id"), i.get("ref")):
                    if k:
                        self.answer_items[k] = i

    def _answer_record(self, ref: str) -> Any:
        """A cited answer as a record: its text is the question and the answer, its title the question."""
        from types import SimpleNamespace
        i = self.answer_items.get(ref)
        if i is None:
            return self.profile.resolve(ref)
        return SimpleNamespace(text="Question: " + i["question"] + chr(10) + "Answer: " + i["answer"], title=i["question"],
                               answer=i["answer"], requirement=i.get("topic") or i.get("requirement") or "")

    def _note_snapshot(self, snap: Any) -> None:
        self._note_answers(snap.items)
        for i in snap.items:
            if i["status"] == "active":
                self.answered_memory |= {i["memory_id"], i["ref"]}
            else:
                self.conflicting_memory |= {i["memory_id"], i["ref"]}

    def _tool_check_history(self, posting_id: str) -> ToolResult:
        if not self._known(posting_id):
            return _error(f"no saved posting {posting_id!r}")
        entries = self.prior_entries(posting_id)
        out: dict[str, Any] = {"posting_id": posting_id, "previously_reviewed": bool(entries), "entries": entries}
        if self.store is not None:
            out["database"] = self.store.history(posting_id)
            self._emit({"actor": "database lookup", "kind": "history_lookup", "posting_id": posting_id,
                        "state": out["database"]["state"], "queue_entry": bool(out["database"]["queue_entry"])})
        if self.memory is not None:
            mem = self.memory(posting_id)
            out["candidate_answers"] = mem
            out["candidate_answers_note"] = ("Questions asked for this job and the candidate's answers. An answered one is "
                                             "candidate-provided additional evidence (cite its ref): it establishes the "
                                             "answer to that question as asked, nothing more specific. Pending, skipped, "
                                             "or unconfirmed questions are not facts.")
            if "database" in out:
                out["database"].pop("clarification", None)
            self.answered_memory |= {m["memory_id"] for m in mem if m.get("status") == "answered"}
            self.answered_memory |= {m["ref"] for m in mem if m.get("status") == "answered" and m.get("ref")}
            self._note_answers([m for m in mem if m.get("status") == "answered"])
            self._emit({"actor": "database lookup", "kind": "memory_retrieval", "via": "check_history",
                        "posting_id": posting_id, "memory_ids": [m["memory_id"] for m in mem], "supplied": mem})
        if self.additional_evidence is not None:  # conflicts across this candidate's answers are shown, not hidden
            snap = self.additional_evidence(posting_id, self.postings[posting_id].text)
            self._note_snapshot(snap)
            clash = [i for i in snap.items if i["status"] == "conflicting"]
            if clash:
                out["conflicting_answers"] = clash
                out["conflicting_answers_note"] = ("These saved answers disagree on the same topic. Neither can be "
                                                   "cited until the candidate resolves it in Memory.")
            self.answered_memory -= self.conflicting_memory
        return ToolResult(True, out)

    # --- terminal actions ----------------------------------------------------

    def _check_terminal(self, posting_id: str, requirements: list[dict[str, Any]]) -> list[str]:
        problems: list[str] = []
        if not self._known(posting_id):
            return [f"no saved posting {posting_id!r}"]
        if self.targeted and self.focus and posting_id not in self.focus:
            names = ", ".join(f"{p} ({self.postings[p].title})" if p in self.postings else p for p in sorted(self.focus))
            return [f"this is a targeted recheck of {names}; a decision can be recorded for that posting only, not "
                    f"{posting_id}. Record the decision for the rechecked posting."]
        if posting_id not in self.read_postings and posting_id not in self.supplied_read:
            problems.append(f"posting {posting_id} has not been read with read_posting in this run")
        for i, req in enumerate(requirements):
            label = f"requirements[{i}] ({req.get('requirement', '?')!r})"
            if req.get("status") not in STATUSES:
                problems.append(f"{label}: status must be one of {list(STATUSES)}")
            refs = req.get("evidence_refs") or []
            if req.get("status") in ("met", "contradicted") and not refs:
                problems.append(f"{label}: status {req.get('status')!r} must cite at least one evidence reference")
            if req.get("status") == "accepted_by_preference":
                from aiapply.scout.requirements import LOCATION
                if not self.search_preferences.get("us_wide") or not LOCATION.search(req.get("requirement", "")):
                    problems.append(f"{label}: accepted_by_preference applies only to a location condition (relocation, "
                                    "commuting, on-site work) under the user's U.S.-wide search preference. Accepting "
                                    "any U.S. location says nothing about willingness to travel; assess travel like any "
                                    "other requirement (not_established when the evidence is silent)")
                continue
            if req.get("status") == "candidate_confirmed":
                clash = [r for r in refs if r in self.conflicting_memory]
                bad = [r for r in refs if r not in self.answered_memory and r not in clash]
                if clash:
                    problems.append(f"{label}: {clash} conflict with another saved answer on the same topic; the "
                                    "candidate must resolve that in Memory before it can establish a requirement")
                if not refs or bad:
                    problems.append(f"{label}: candidate_confirmed must cite the ref (ae:…) or memory_id of an answered "
                                    "question returned by check_history or get_candidate_evidence in this session")
                continue
            for ref in refs:
                if ref in self.conflicting_memory:
                    problems.append(f"{label}: {ref!r} conflicts with another saved answer on the same topic; the "
                                    "candidate must resolve that in Memory before it can be cited")
                    continue
                if ref in self.answered_memory:  # the candidate's own answer, supplied in this session
                    if req.get("status") == "met":
                        problems.append(f"{label}: a requirement the candidate's answer establishes is recorded as "
                                        "candidate_confirmed, not met")
                    continue
                try:
                    self.profile.resolve(ref)
                except (ValueError, LookupError, KeyError) as exc:
                    problems.append(f"{label}: reference {ref!r} does not resolve ({exc})")
        snap = self.posting_snapshots.get(posting_id) or {}
        if snap.get("text"):
            from aiapply.scout.requirements import listed_as_preferred
            for i, req in enumerate(requirements):
                if req.get("required") and req.get("status") in ("not_established", "contradicted"):
                    heading = listed_as_preferred(req.get("requirement", ""), snap["text"])
                    if heading:
                        problems.append(f"requirements[{i}] ({req.get('requirement', '?')!r}) is listed under the "
                                        f"posting's preferred heading ({heading!r}); record it with required=false")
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
        earlier = self._earlier_question(posting_id)
        if earlier or not self.clarifications.take(posting_id):
            return _rejected_action("request_clarification", [earlier or f"a clarification about {posting_id} was already "
                                    "asked in this run; at most one per candidate and posting; decide with the available evidence"])
        record = {
            "posting_id": posting_id, "profile_version": self.profile.version, "question": question,
            "blocking_requirement": blocking_requirement, "requirements": requirements,
        }
        self._record(posting_id, "clarification_requested", question, {"blocking_requirement": blocking_requirement})
        return ToolResult(True, {"accepted": True, "clarification": record}, terminal="clarification_requested")

    def _earlier_question(self, posting_id: str) -> str | None:
        """At most one question per candidate and posting, remembered in the job history across runs."""
        if self.store is None:
            return None
        c = self.store.clarification(posting_id)
        if not c:
            return None
        answer = f"the candidate answered: {c['answer']!r}" if c.get("answer") else "no answer yet"
        return (f"a question about {posting_id} was already asked for this candidate ({c['question']!r}, "
                f"{answer}); at most one per candidate and posting. Decide with the available evidence"
                + (" and the answer" if c.get("answer") else ""))

    # --- discovery dispositions (non-terminal) -----------------------------------------------------

    def _prior_requirements(self, posting_id: str) -> list[dict[str, Any]]:
        """The requirement list this posting was last assessed with: this session's latest attempt, else (for a
        posting this session may decide again) the saved assessment from an earlier session."""
        if posting_id in self.drafts:
            return self.drafts[posting_id]
        if posting_id not in self.focus and posting_id not in self.returned:
            return []
        d = (self.prior_assessments or {}).get(posting_id) or {}
        for key in ("brief", "skip", "question"):
            reqs = (d.get(key) or {}).get("requirements")
            if reqs:
                return [dict(r) for r in reqs if isinstance(r, dict)]
        return []

    def _merged(self, posting_id: str, requirements: list | None) -> list[dict[str, Any]]:
        """Items restated now replace the same requirement (matched by wording); items not restated are kept from the
        previous assessment of this posting, in their original order. Then one mechanical relabel: an item marked met
        that cites only the candidate's saved answers is candidate_confirmed (live 2026-12-01: a recheck was refused
        for this label alone)."""
        new = [dict(r) for r in requirements or [] if isinstance(r, dict)]
        prior = self._prior_requirements(posting_id)
        if prior:
            given = {_norm_words(r.get("requirement", "")): r for r in new}
            out = [given.pop(_norm_words(r.get("requirement", "")), None) or dict(r) for r in prior]
            new = out + [r for r in new if _norm_words(r.get("requirement", "")) in given]
        ids = set(self.profile.ids()) if hasattr(self.profile, "ids") else set()
        qualify = lambda x: f"{self.profile.version}:{x}" if isinstance(x, str) and x in ids else x  # noqa: E731
        for r in new:
            # a bare record ID ("edu-02") is this profile's record: qualified, not refused (live 2026-12-01)
            if r.get("evidence_refs"):
                r["evidence_refs"] = [qualify(x) for x in r["evidence_refs"]]
            for s_ in r.get("support") or []:
                if isinstance(s_, dict) and s_.get("ref"):
                    s_["ref"] = qualify(s_["ref"])
            refs = r.get("evidence_refs") or []
            if r.get("status") == "met" and refs and all(x in self.answered_memory for x in refs):
                r["status"] = "candidate_confirmed"
            elif r.get("status") == "candidate_confirmed" and not any(x in self.answered_memory for x in refs):
                # live 2026-12-01: a pending question's id was cited as if answered; a waiting question is not an
                # answer, so the item stays unknown (never a claim) instead of a paid refusal
                r.update(status="not_established", evidence_refs=[x for x in refs if not str(x).startswith(("ae:", "mem-"))],
                         note="its question is still waiting for the candidate's answer")
        self.drafts[posting_id] = new
        return new

    # --- light discovery (aiapply/scout/light.py) ----------------------------------------------------------------

    def _tool_next_prospects(self) -> ToolResult:
        from aiapply.scout import light
        if self.pool is None:
            return _error("next_prospects needs the candidate pool of a search")
        undecided = [p for p in self.light_shown if p not in self.dispositions]
        if undecided:  # decide what was shown before more is read (each posting gets a decision)
            return _error(f"{len(undecided)} posting(s) shown earlier have no decision yet ({sorted(undecided)[:6]}); "
                          "record them with record_decisions first")
        decided = set(self.dispositions) | self.pool_decided | set(self.listing_verdicts) | self.light_shown
        ids: list[str] = [p for p in self.saved_prospects if p not in decided][:light.PROSPECTS_PER_REQUEST]
        if len(ids) < light.PROSPECTS_PER_REQUEST:
            # at most two per occupation group in a batch (live 2026-12-01: 7 of the first 10 matches were data-science
            # roles, so the candidate's IT, analytics and operations fields never came up)
            # coverage across the candidate's fields (live 2026-12-01: 6-7 of the first 10 matches were data-science
            # roles while 7 years of IT roles never came up): round-robin across occupation groups among the best-ranked
            # prospects, rank deciding within each group; postings with no group follow by rank
            picked = light.varied(self.pool.remaining(decided), light.PROSPECTS_PER_REQUEST - len(ids), set(ids))
            if hasattr(self.pool, "offered"):
                self.pool.offered += [c.identity for c in picked]
            if hasattr(self.pool, "batches"):
                self.pool.batches.append({"postings": [c.identity for c in picked], "light": True})
            ids += [c.identity for c in picked]
        if not ids:
            return ToolResult(True, {"prospects": [], "remaining": 0, "note": "no promising postings remain"})
        from aiapply.sources.adapters import to_posting
        views, problems = [], []
        facts_by = {c.identity: c for c in self.pool.candidates}
        for pid in ids:
            sp = self.sources.postings.get(pid) if self.sources is not None else None
            if sp is not None and pid not in self.postings:
                self.postings[pid] = to_posting(sp)
            _p, err = self._fetch_for_read(pid)
            if err:
                problems.append(f"{pid}: {err}")
                self.light_shown.add(pid)
                self.dispositions[pid] = {"disposition": "skipped", "skip": {
                    "posting_id": pid, "profile_version": self.profile.version, "requirements": [],
                    "reason": "the posting could not be read (" + err[:120] + ")", "by": "software"}}
                continue
            self.read_postings.add(pid)
            self.light_shown.add(pid)
            snap = self.posting_snapshots[pid]
            view = light.compact_view(snap)
            c = facts_by.get(pid)
            if c is not None:
                view["why_ranked"] = c.summary().get("why_ranked")
            conds = light.conditions(snap.get("text") or "")
            if conds:
                view["conditions_found"] = [f"{x['kind']}: {x['line'][:160]}" for x in conds]
                covered = [x for x in conds if self._covering_answer(pid, x)]
                if covered:
                    view["already_answered"] = [f"{x['kind']}: covered by a saved answer" for x in covered]
            views.append(view)
        out: dict[str, Any] = {"prospects": views, "remaining": len(self.pool.remaining(
            decided | set(ids))) if hasattr(self.pool, "remaining") else None,
            "recommended_so_far": self._recommended_count(), "target": self.max_results}
        if problems:
            out["could_not_be_read"] = problems
        if callable(self.budget_view):
            out["budget"] = self.budget_view()
        return ToolResult(True, out)

    def _covering_answer(self, posting_id: str, cond: dict[str, str]) -> dict[str, Any] | None:
        """A saved answered question (this job's or a profile-wide one) that covers the condition, or None."""
        from aiapply.scout.light import answer_covers
        items = list(self.answer_items.values())
        if callable(self.memory):
            try:
                items += [m for m in self.memory(posting_id) or [] if isinstance(m, dict)]
            except Exception:
                pass
        for m in items:
            if (m.get("status") in (None, "answered", "active")) and answer_covers(
                    cond, m.get("question") or "", m.get("answer") or "", m.get("restriction")):
                return m
        return None

    def _tool_record_decisions(self, decisions: list) -> ToolResult:
        from aiapply.scout import light
        results, recorded = [], 0
        for i, d in enumerate(decisions or []):
            d = d if isinstance(d, dict) else {}
            pid = d.get("posting_id")
            probs = self._light_problems(d)
            if probs:
                results.append({"posting_id": pid, "accepted": False, "problems": probs})
                continue
            if d.get("decision") == "recommend" and self._recommended_count() >= self.max_results:
                # the list is full: this job is not processed; it stays in the backlog for a later search
                self.light_shown.discard(pid)
                results.append({"posting_id": pid, "accepted": False, "kept_for_later": True,
                                "problems": [f"the target of {self.max_results} is already reached"]})
                continue
            out = self._light_record(d)
            recorded += 1
            results.append({"posting_id": pid, "accepted": True, **out})
        rec = self._recommended_count()
        payload: dict[str, Any] = {"results": results, "recommended_so_far": rec, "target": self.max_results}
        if self.pool is not None:  # so the Scout knows the queue is not empty
            payload["promising_postings_not_yet_shown"] = len(self.pool.remaining(
                set(self.dispositions) | self.pool_decided | self.light_shown))
        undecided = sorted(p for p in self.light_shown if p not in self.dispositions)
        if undecided:
            payload["shown_not_yet_decided"] = undecided
        ok = recorded > 0
        if ok and self.targeted and self.focus and all(p in self.dispositions for p in self.focus):
            counts: dict[str, int] = {}
            for x in self.dispositions.values():
                counts[x["disposition"]] = counts.get(x["disposition"], 0) + 1
            payload["search"] = {"summary": "Targeted recheck recorded its decision.", "counts": counts,
                                 "reason": "reassessment_complete", "recommended": rec, "target": self.max_results}
            return ToolResult(True, payload, terminal="search_finished")
        if ok and rec >= self.max_results:
            payload["note"] = f"result limit of {self.max_results} reached; the search ends here"
            return ToolResult(True, payload, terminal="search_complete")
        return ToolResult(ok, payload if ok else {"error": "no decision was recorded", **payload})

    def _light_problems(self, d: dict[str, Any]) -> list[str]:
        pid, kind = d.get("posting_id"), d.get("decision")
        if pid in self.supplied_read and pid not in self.posting_snapshots and (self.prior_snapshots or {}).get(pid):
            self.posting_snapshots[pid] = dict(self.prior_snapshots[pid])  # a recheck's saved posting counts as read
        if not pid or pid not in (self.light_shown | self.supplied_read | set(self.focus)):
            return [f"{pid!r} was not shown in this session (next_prospects shows postings to decide)"]
        if pid not in self.posting_snapshots:
            return [f"{pid!r} has no saved text in this session"]
        if pid in self.dispositions and pid not in self.focus and pid not in self.returned:
            return [f"{pid} already has a decision in this search ({self.dispositions[pid]['disposition']})"]
        if self.targeted and self.focus and pid not in self.focus:
            return [f"this is a targeted recheck; only {sorted(self.focus)} can be decided"]
        if kind not in ("recommend", "skip", "ask"):
            return ["decision must be recommend, skip or ask"]
        if not (d.get("reason") or "").strip():
            return ["give a short reason"]
        probs = []
        if kind == "recommend" and d.get("fit_strength") not in ("strong", "reasonable", "stretch"):
            probs.append("fit_strength must be strong, reasonable or stretch")
        if kind == "ask" and not ((d.get("question") or "").strip() and (d.get("condition") or "").strip()):
            probs.append("ask needs the question and the posting's exact wording of the condition")
        if kind == "recommend":
            ids = self._light_ids(d.get("evidence_ids"))
            if not ids:
                probs.append("name at least one record ID the reason rests on (e.g. job-02)")
        return probs

    def _light_ids(self, raw: Any) -> list[str]:
        valid = set(self.profile.ids())
        out = []
        for x in raw or []:
            x = str(x).split(":")[-1].strip()
            if x in valid and x not in out:
                out.append(x)
        return out

    def _light_record(self, d: dict[str, Any]) -> dict[str, Any]:
        """Record one checked decision. Conditions in the posting's required lines that no saved answer covers turn a
        recommendation into a question in the posting's own words (the Scout's fit is kept for when it is answered)."""
        from aiapply.scout import light
        pid, kind = d["posting_id"], d["decision"]
        posting = self.postings.get(pid)
        snap = self.posting_snapshots.get(pid) or {}
        if posting is None and snap:  # a recheck's supplied posting: the saved snapshot stands for it
            from aiapply.postings import Posting
            posting = Posting(pid, snap.get("title") or "", snap.get("employer") or "", snap.get("location") or "",
                              snap.get("employment_type") or "", snap.get("posted_date") or "",
                              snap.get("source_label") or "saved snapshot", snap.get("text") or "")
        gaps = [str(g)[:200] for g in d.get("apparent_gaps") or [] if str(g).strip()][:8]
        confirm = [str(g)[:200] for g in d.get("to_confirm") or [] if str(g).strip()][:6]
        conds = light.conditions(snap.get("text") or "")
        resolved, open_ = [], []
        answered_here = []
        if callable(self.memory):
            try:
                answered_here = [m for m in self.memory(pid) or [] if isinstance(m, dict) and m.get("status") == "answered"]
            except Exception:
                answered_here = []
        for c in conds:
            prior = next((m for m in answered_here if c["line"][:60].lower() in (m.get("question") or "").lower()), None)
            if prior is not None and self._covering_answer(pid, c) is None:
                # asked before and answered with a limit or condition: never asked again; the Scout's decision on this
                # job stands, and the answer is shown with the posting's wording as a point to confirm
                confirm.append(f"{c['kind']}: the posting states “{c['line'][:140]}”; your answer: “{prior.get('answer')}”")
                continue
            m = self._covering_answer(pid, c)
            (resolved if m else open_).append({**c, **({"answer_ref": m.get("ref") or m.get("memory_id"),
                                                         "answer": m.get("answer"),
                                                         "question": m.get("question")} if m else {})})
        title = getattr(posting, "title", None) or snap.get("title")
        employer = getattr(posting, "employer", None) or snap.get("employer")
        brief = {"brief_type": "opportunity_brief", "assessment_level": "discovery", "policy": light.DISCOVERY_POLICY,
                 "run_id": self.run_id, "candidate_id": self.candidate_id, "posting_id": pid, "title": title,
                 "employer": employer, "location": getattr(posting, "location", None) or snap.get("location"),
                 "profile_version": self.profile.version, "requirements": [],
                 "fit_strength": ("reasonable" if d.get("fit_strength") == "strong" and gaps else
                                  d.get("fit_strength") or "stretch"), "fit_reason": d["reason"],
                 "recommendation_reason": d["reason"], "evidence_ids": self._light_ids(d.get("evidence_ids")),
                 "gaps": gaps, "unresolved_gaps": gaps, "material_gap": gaps[0] if gaps else "",
                 "to_confirm": confirm, "conditions_resolved": resolved,
                 "assessment_note": "Discovery assessment: an estimate of relevance from the posting's requirement "
                                    "and duty lines and the candidate's record. Requirements were not checked one by "
                                    "one; preparation verifies every claim in the documents.",
                 "for": "Application Preparer (only if the candidate selects this posting)"}
        source = self.source_of(pid) or snap.get("source")
        if source:
            brief["source"] = source
        if self.us_only:
            brief["us_location_eligibility"] = self.eligibility(pid)
        if kind == "skip":
            rec = {"posting_id": pid, "profile_version": self.profile.version, "requirements": [], "reason": d["reason"],
                   "assessment_level": "discovery"}
            self.dispositions[pid] = {"disposition": "skipped", "skip": rec}
            self._record(pid, "rejected", d["reason"])
            return {"recorded": "skipped"}
        asks: list[tuple[str, str, str]] = []
        if kind == "ask":
            cond = d["condition"].strip()
            ck = next((c["kind"] for c in conds if c["line"][:60].lower() in cond.lower()
                       or cond.lower()[:60] in c["line"].lower()), "other")
            asks.append((d["question"].strip(), cond, ck))
        for c in open_:  # software-found conditions, asked in the posting's words
            if not any(c["line"][:60].lower() in a[1].lower() or a[1].lower()[:60] in c["line"].lower() for a in asks):
                asks.append((light.question_for(c), c["line"], c["kind"]))
        others = [str(x)[:200] for x in d.get("other_blockers") or [] if str(x).strip()]
        if not asks:
            self.dispositions[pid] = {"disposition": "recommended", "brief": brief, "held": False}
            self._record(pid, "recommended", d["reason"])
            out = {"recorded": "recommended", "fit_strength": brief["fit_strength"]}
            if resolved:
                out["conditions_covered_by_saved_answers"] = [c["kind"] for c in resolved]
            return out
        memory_ids, questions = [], []
        for q, cond, _k in asks[:2]:  # at most two distinct questions per candidate and job
            if self.ask_hook is not None:
                rec_m, _why = self.ask_hook(pid, q, cond, posting)
                if rec_m is not None:
                    memory_ids.append(rec_m["clar_id"])
                    questions.append(rec_m["question"])
                    continue
            questions.append(q)
        brief["conditions_pending"] = [{"question": questions[i] if i < len(questions) else q, "condition": c, "kind": k}
                                       for i, (q, c, k) in enumerate(asks)]
        brief["other_blockers"] = others
        record = {"posting_id": pid, "title": title, "employer": employer, "profile_version": self.profile.version,
                  "question": questions[0], "blocking_requirement": asks[0][1], "requirements": [],
                  "questions": questions, "memory_ids": memory_ids, "other_blockers": others,
                  "asked_by_software": kind != "ask", "assessment_level": "discovery"}
        if memory_ids:
            record["memory_id"] = memory_ids[0]
        self.dispositions[pid] = {"disposition": "needs_answer", "question": record, "brief": brief}
        self._record(pid, "clarification_requested", questions[0], {"blocking_requirement": asks[0][1]})
        return {"recorded": "needs_answer", "questions": questions,
                "note": ("asked by the software from the posting's required lines" if kind != "ask" else "asked")}

    def _open_work(self) -> dict[str, Any]:
        """Facts for the next step after a decision: finalists read but not yet decided (never a suggestion)."""
        open_ = sorted(p for p in self.finalists if p not in self.dispositions)
        return {"finalists_not_yet_decided": open_} if open_ else {}

    def _already_decided(self, posting_id: str) -> list[str]:
        if posting_id in self.returned or posting_id in self.focus:
            return []  # returned by the Preparer, or resumed after the candidate answered: the Scout decides again
        d = self.dispositions.get(posting_id)
        return [f"posting {posting_id} already has a disposition in this search ({d['disposition']})"] if d else []

    def _recommended_count(self) -> int:
        """Eligible recommendations only: a recommendation recorded with unassessed hard requirements is held."""
        return sum(d["disposition"] == "recommended" and not d.get("held") for d in self.dispositions.values())

    def _tool_recommend_posting(self, posting_id: str, requirements: list, unresolved_gaps: list, fit_reason: str,
                                material_gap: str, fit_strength: str = "reasonable") -> ToolResult:
        from aiapply.scout.requirements import LEGACY_FIT
        fit_strength = LEGACY_FIT.get(fit_strength, fit_strength)
        d0 = self.dispositions.get(posting_id)
        if d0 and d0["disposition"] == "recommended" and posting_id not in self.focus | self.returned:
            # live 2026-12-01: an accepted recommendation was submitted again (twice in one search). Nothing changes.
            return ToolResult(True, {"accepted": True, "recorded": "already recommended (unchanged)",
                                     "posting_id": posting_id, "note": "This job was already recorded as a match in "
                                     "this search; nothing was changed. Continue with jobs not yet decided.",
                                     **self._open_work()})
        requirements = self._merged(posting_id, requirements)
        # support (aiapply/scout/support.py), first, because items whose support still fails after one correction are
        # recorded as not shown (a disclosed gap) before the fit is weighed
        from aiapply.scout import support as sup
        snap = self.posting_snapshots.get(posting_id) or {}
        per_item: dict[int, list[str]] = {}
        contract, flagged = sup.check(requirements, snap.get("text") or "", self._answer_record,
                                      answers=set(self.answer_items), per_item=per_item)
        support_converted: list[str] = []
        converted_flags: list[dict[str, Any]] = []
        if contract and posting_id in self.contract_warned and per_item and \
                len(sum(per_item.values(), [])) == len(contract):
            for i, why in per_item.items():  # the claim is not shown as made: recorded as a gap, never as met
                requirements[i] = {**requirements[i], "status": "not_established", "support_shown": False,
                                   "support_not_shown": True, "claimed_status": requirements[i].get("status"),
                                   "note": "claimed as met, but its quoted support did not match the cited record",
                                   "support_note": why[0][:200]}
                support_converted.append(requirements[i].get("requirement", ""))
            self.drafts[posting_id] = requirements
            contract, flagged = sup.check(requirements, snap.get("text") or "", self._answer_record,
                                          answers=set(self.answer_items))
        elif contract:
            self.contract_warned.add(posting_id)
        # Industry/environment and travel signals are heuristic readings of the wording (live 2026-12-01: "own 3D
        # assemblies" in a CAD requirement was read as an "assemblies" industry, the refusal lost the match). When
        # only those are not shown, the item is recorded at once as a disclosed gap (travel: to confirm), no refusal.
        # Since the cited records are read in full, a qualifier still not shown is a real gap in what the records show:
        # every such item is recorded at once as a disclosed gap (live 2026-12-01: after a GD&T reminder the Scout
        # abandoned the job). Only a legal prerequisite keeps its reminder and then needs a question.
        from aiapply.scout.requirements import is_legal_prerequisite as _is_legal
        soft = [f for f in flagged if f["not_shown"] and not _is_legal(f["requirement"])]
        if flagged and (posting_id in self.support_warned or soft):
            # still not shown after the one reminder: the item is recorded as not shown (a disclosed gap, travel to
            # confirm); only an unknown legal prerequisite then holds the job (fit policy, 2026-12-01)
            from aiapply.scout.requirements import is_legal_prerequisite as _legal
            convert = flagged if posting_id in self.support_warned else soft
            for f in convert:
                if not _legal(f["requirement"]):
                    was = requirements[f["index"]].get("status")
                    requirements[f["index"]] = {
                        **requirements[f["index"]], "status": "not_established", "support_shown": False,
                        "support_not_shown": True, "claimed_status": was,
                        "note": ("cited a saved answer that does not state this" if was == "candidate_confirmed" else
                                 "claimed as met, but the quoted evidence did not show it"),
                        "support_note": "not shown: " + "; ".join(f["not_shown"])}
                    support_converted.append(f["requirement"])
                    converted_flags.append(f)
            flagged = [f for f in flagged if f not in convert or _legal(f["requirement"])]
            self.drafts[posting_id] = requirements
        problems = self._check_terminal(posting_id, requirements) + self._already_decided(posting_id)
        if not requirements:
            problems.append("a recommendation must list the requirements you assessed")
        no_required = bool(requirements) and not any(r.get("required") for r in requirements if isinstance(r, dict))
        if no_required:
            # live 2026-11-29 (search-20261129T234902Z-8f3b99): a recommendation recorded only preferred items while
            # the posting's hard requirements sat under "What You'll Bring". When the software finds stated
            # requirements, the recommendation is refused; when it finds none, it is held for review (a posting may
            # genuinely state none, and requirements are never invented).
            from aiapply.scout.requirements import review_lines, stated_hard_requirements
            text = (self.posting_snapshots.get(posting_id) or {}).get("text") or ""
            if stated_hard_requirements(text) or review_lines(text):
                problems.append("your assessment records no hard requirement, but the posting states requirements "
                                "(for example: " + " | ".join(x[:120] for x in (stated_hard_requirements(text)
                                                                                 or review_lines(text))[:3])
                                + "). Assess each one before recommending")
        if not fit_reason.strip():
            problems.append("fit_reason must not be blank")
        if fit_strength not in FIT_STRENGTHS:
            problems.append(f"fit_strength must be one of {list(FIT_STRENGTHS)}")
        from aiapply.scout.requirements import unassessed_hard_requirements, unresolved_mandatory
        from aiapply.scout.requirements import FIT_POLICY, LOCATION, fit_gaps, is_legal_prerequisite, to_confirm
        # Requirements the posting states that the assessment left out (live 2026-12-01: each such refusal made the
        # Scout re-send its whole assessment) are added as NOT ASSESSED: a disclosed gap, travel to confirm, a location
        # condition covered by the U.S.-wide preference accepted; never met. A legal prerequisite then needs a question.
        not_assessed: list[str] = []
        if snap.get("text") and requirements and not problems:
            for u in unassessed_hard_requirements(snap["text"], requirements):
                by_pref = bool(self.search_preferences.get("us_wide") and LOCATION.search(u)
                               and not re.search(r"\btravel", u, re.IGNORECASE))
                requirements.append({"requirement": u, "required": True,
                                     "status": "accepted_by_preference" if by_pref else "not_established",
                                     "evidence_refs": [], "not_assessed": True,
                                     "note": "listed from the posting by software; the Scout did not assess it"})
                not_assessed.append(u)
            if not_assessed:
                self.drafts[posting_id] = requirements
        legal = [r for r in requirements if isinstance(r, dict) and r.get("required")
                 and r.get("status") in ("not_established", "contradicted")
                 and is_legal_prerequisite(r.get("requirement", ""))]
        if any(r.get("status") == "contradicted" for r in legal):
            problems.append("a legal or licensing prerequisite is contradicted by the evidence ("
                            + "; ".join(r["requirement"] for r in legal if r.get("status") == "contradicted")
                            + "); this job cannot be recommended")
        elif legal:
            problems.append("a legal or licensing prerequisite is unknown (" + "; ".join(r["requirement"] for r in legal)
                            + "). It is never inferred and is not an ordinary gap: use ask_candidate (it attaches to an "
                              "existing question if one is waiting)")
        gaps = fit_gaps(requirements)
        unresolved = [r["requirement"] for r in legal]  # what still blocks (ordinary gaps are disclosed instead)
        relabelled = None
        if gaps and fit_strength == "strong":  # a label rule, applied instead of a paid refusal (2026-12-01)
            fit_strength, relabelled = "reasonable", "strong needs every hard requirement met; recorded as reasonable"
        unassessed: list[str] = []  # none left: omitted requirements were added above as not assessed
        # Support for required items marked met (checked above). The contract is mechanical: references resolve and
        # passages are copied exactly, which is NOT proof of support. Qualifier signals give one concise reminder; an
        # item that still does not show them is recorded as not shown (a disclosed gap).
        if contract:
            problems += contract + ["Correct only these items: restate just the items you change (or mark them "
                                    "not_established); the other items you listed are kept. If the same problem "
                                    "remains, the item is recorded as not shown (a disclosed gap)."]
        # live 2026-11-30 (search-20261130T024651Z-27628e): one problem class per refusal used up the three-attempt
        # limit while the model was converging, so the one-time reminder now comes with any other problems at once
        if flagged and posting_id not in self.support_warned:
            self.support_warned.add(posting_id)
            problems.append("support does not show these qualifiers: " + " | ".join(
                f"{f['requirement'][:90]!r}: {'; '.join(f['not_shown'])}" for f in flagged)
                + ". Quote a passage that shows each one (a synonym or abbreviation is fine), or the posting's own "
                  "stated alternative in posting_alternative; otherwise record not_established. A comparable system, "
                  "adjacent industry or the location preference does not meet a named one. A saved answer "
                  "establishes only what its question and answer state (a driver's license answer shows the "
                  "license, not willingness or availability to travel); an unanswered point stays not_established, "
                  "never a no. The cited records were read in full. Restate only the items you change; if you "
                  "recommend again without that support, the item is recorded as not shown (a disclosed gap).")
        # No history suppression here: recommending prepares nothing. A job already prepared for this candidate is
        # listed and the workspace offers the saved application instead of new documents.
        if self._recommended_count() >= self.max_results:
            problems.append(f"the search already has {self.max_results} recommendations")
        if problems:
            return _rejected_action("recommend_posting", problems)
        posting = self.postings[posting_id]
        brief = {
            "brief_type": "opportunity_brief",
            "run_id": self.run_id,
            "candidate_id": self.candidate_id,
            "posting_id": posting_id,
            "title": posting.title,
            "employer": posting.employer,
            "location": posting.location,
            "profile_version": self.profile.version,
            "requirements": requirements,
            "unresolved_gaps": list(dict.fromkeys(list(unresolved_gaps or []) + gaps)),
            "recommendation_reason": fit_reason,
            "fit_reason": fit_reason,
            "fit_strength": fit_strength,
            "material_gap": material_gap or (gaps[0] if gaps else ""),
            "fit_policy": FIT_POLICY,
            "gaps": gaps,
            "to_confirm": to_confirm(requirements),
            "for": "Application Preparer (only if the candidate selects this posting)",
        }
        source = self.source_of(posting_id) or (self.posting_snapshots.get(posting_id) or {}).get("source")
        if source:
            brief["source"] = source
        if self.us_only:
            brief["us_location_eligibility"] = self.eligibility(posting_id)
        if unassessed:  # still uncovered after one reminder: recorded, and the job is not eligible to prepare
            brief["unassessed_requirements"] = unassessed
        brief["support_version"] = sup.SUPPORT_VERSION
        if not_assessed:
            brief["requirements_not_assessed"] = not_assessed
        if support_converted:  # claimed met, support not shown after one correction: disclosed as gaps
            brief["support_not_shown_recorded_as_gaps"] = support_converted
        if converted_flags:
            brief["support_not_shown"] = [{"requirement": f["requirement"], "not_shown": f["not_shown"]}
                                          for f in converted_flags]
        if relabelled:
            brief["fit_strength_note"] = relabelled
        if flagged:  # still not shown after one reminder: recorded, and the job is not eligible to prepare
            brief["requirements"] = [dict(r) for r in requirements]
            for f in flagged:
                brief["requirements"][f["index"]]["support_shown"] = False
            brief["support_not_shown"] = [{"requirement": f["requirement"], "not_shown": f["not_shown"]} for f in flagged]
        if no_required:  # no requirement section the software could identify: a person reviews it
            brief["requirements_not_identified"] = True
        from aiapply.scout.requirements import is_application_instruction
        apply_items = [r["requirement"] for r in requirements if isinstance(r, dict)
                       and is_application_instruction(r.get("requirement", ""))]
        if apply_items:  # addressed when applying (e.g. a portfolio); never an eligibility gap
            brief["application_requirements"] = apply_items
        # an answer cited beyond what it states becomes unknown (not a no): only a legal prerequisite then holds the job;
        # anything else is a disclosed gap or, for travel, a point to confirm (memory scope, 2026-11-30)
        from aiapply.scout.requirements import is_legal_prerequisite
        holding = [f for f in flagged if requirements[f["index"]].get("status") != "candidate_confirmed"
                   or is_legal_prerequisite(f["requirement"])]
        held = bool(unassessed or holding or no_required)
        self.dispositions[posting_id] = {"disposition": "recommended", "brief": brief, "held": held}
        job = self.store.job(posting_id) if self.store is not None else None
        self._record(posting_id, "recommended", fit_reason)
        count = self._recommended_count()
        if held:
            # Truthful feedback: the raw recommendation is recorded, but the job is NOT eligible and does not count.
            out = {"accepted": True, "recorded": "held", "posting_id": posting_id,
                   "status": "Held—not an eligible recommendation",
                   "eligible_recommendations_so_far": count, "target": self.max_results,
                   "note": "This job does not count toward the target and cannot be prepared until each outstanding "
                           "item is resolved. review_assessment returns the full record."}
            if unassessed:
                out["outstanding_required_items_not_assessed"] = [u[:200] for u in unassessed]
            if flagged:
                out["qualifiers_not_shown"] = [f"{f['requirement'][:120]}: {'; '.join(f['not_shown'])}" for f in flagged]
        else:
            out = {"accepted": True, "recorded": "recommended", "posting_id": posting_id, "fit_strength": fit_strength,
                   "eligible_recommendations_so_far": count, "target": self.max_results,
                   "full_record": "review_assessment returns it", **self._open_work()}
            if support_converted:
                out["recorded_as_gaps_support_not_shown"] = [x[:120] for x in support_converted]
            by_answer = [f for f in converted_flags if requirements[f["index"]].get("claimed_status") == "candidate_confirmed"]
            if by_answer:
                out["not_established_by_the_cited_answer"] = [
                    f"{f['requirement'][:120]}: {'; '.join(f['not_shown'])} (recorded as unknown: a gap, or to "
                    "confirm for travel)" for f in by_answer]
            if relabelled:
                out["fit_strength_note"] = relabelled
            if not_assessed:
                out["added_as_not_assessed"] = [u[:120] for u in not_assessed]
            if flagged:
                out["not_established_by_the_cited_answer"] = [
                    f"{f['requirement'][:120]}: {'; '.join(f['not_shown'])} (recorded as unknown: a gap, or to "
                    "confirm for travel)" for f in flagged]
        if job and job["state"] not in ("discovered", "recommended"):
            out["job_history_state"] = job["state"]
        if count >= self.max_results:
            out["note"] = f"result limit of {self.max_results} reached; the search ends here"
            return ToolResult(True, out, terminal="search_complete")
        return ToolResult(True, out)

    def _tool_skip_posting(self, posting_id: str, requirements: list, reason: str) -> ToolResult:
        requirements = self._merged(posting_id, requirements)
        problems = self._check_terminal(posting_id, requirements) + self._already_decided(posting_id)
        from aiapply.scout.requirements import is_legal_prerequisite as _legal
        req_items = [r for r in requirements if isinstance(r, dict) and r.get("required")]
        met = [r.get("requirement", "") for r in req_items if r.get("status") in ("met", "candidate_confirmed")]
        blocking = [r for r in req_items if r.get("status") == "contradicted"
                    or (r.get("status") == "not_established" and _legal(r.get("requirement", "")))]
        if not problems and len(met) >= 2 and not blocking and posting_id not in self.skip_warned:
            # live 2026-12-01 (Zipline Production Test recheck): a job whose own assessment showed the degree, results,
            # coordination and on-site items met was skipped for one unmet core requirement. One reminder of the fit
            # policy from the Scout's own assessment; its second choice stands (a consistency check, not a decision).
            self.skip_warned.add(posting_id)
            gaps = [r.get("requirement", "")[:90] for r in req_items if r.get("status") == "not_established"]
            problems.append(
                f"your own assessment records {len(met)} required item(s) as met (" + " | ".join(m[:70] for m in met[:4])
                + ") and no contradicted or legal blocker. Unmet ordinary qualifications (" + (" | ".join(gaps[:3]) or
                "none listed") + ") are disclosed gaps in a reasonable or stretch recommendation; skip only when the "
                "role has no credible connection to the candidate's background (name the missing central background) "
                "or an eligibility prerequisite is contradicted. To recommend, call recommend_posting with your fit "
                "fields: the requirements already listed are kept (restate only what you change). If you still judge "
                "there is no credible connection, call skip_posting again; that decision stands.")
        if not reason.strip():
            problems.append("reason must not be blank")
        from aiapply.scout.requirements import UNRESOLVED, is_application_instruction
        open_items = [r.get("requirement", "") for r in requirements or [] if isinstance(r, dict)
                      and r.get("required") and r.get("status") in UNRESOLVED]
        from aiapply.scout.requirements import is_legal_prerequisite
        unknown_only = [r.get("requirement", "") for r in requirements or [] if isinstance(r, dict) and r.get("required")
                        and r.get("status") == "not_established"]
        if open_items and len(unknown_only) == len(open_items) and all(
                is_legal_prerequisite(x) or re.search(r"\btravel", x, re.IGNORECASE) for x in open_items):
            problems.append("the only open items are unknown legal eligibility or travel (" + " | ".join(
                x[:90] for x in open_items) + "); unknown is pending, not absent. Use ask_candidate (it attaches to an "
                "existing question if one is waiting), or recommend with travel left to confirm")
        if open_items and all(is_application_instruction(x) for x in open_items):
            problems.append("the only unmet items are application instructions (" + " | ".join(x[:90] for x in open_items)
                            + "): what to send with an application, not a qualification. Record them with "
                              "required=false and decide on the posting's qualifications")
        if problems:
            return _rejected_action("skip_posting", problems)
        record = {"posting_id": posting_id, "profile_version": self.profile.version, "requirements": requirements,
                  "reason": reason}
        self.dispositions[posting_id] = {"disposition": "skipped", "skip": record}
        self._record(posting_id, "rejected", reason)
        return ToolResult(True, {"accepted": True, "recorded": "skipped", "posting_id": posting_id,
                                 "full_record": "review_assessment returns it"})

    def _tool_ask_candidate(self, posting_id: str, question: str, blocking_requirement: str, requirements: list) -> ToolResult:
        requirements = self._merged(posting_id, requirements)
        problems = self._check_terminal(posting_id, requirements) + self._already_decided(posting_id)
        if not question.strip():
            problems.append("question must not be blank")
        if not blocking_requirement.strip():
            problems.append("blocking_requirement must not be blank")
        from aiapply.scout.requirements import is_legal_prerequisite as _legal
        if not problems and re.search(r"\btravel", f"{blocking_requirement} {question}", re.IGNORECASE) \
                and not _legal(blocking_requirement) \
                and self._covering_answer(posting_id, {"kind": "travel", "line": blocking_requirement}):
            # travel is asked when no saved answer covers the posting's stated scope (2026-12-01, reversed blanket rule)
            problems.append("a saved answer already covers this travel condition at the posting's stated scope; "
                            "do not ask again. Decide with recommend_posting or skip_posting.")
        if problems:
            return _rejected_action("ask_candidate", problems)
        contradicted = [r["requirement"] for r in requirements if r.get("required") and r.get("status") == "contradicted"]
        if contradicted:
            return _rejected_action("ask_candidate", [
                "inconsistent with your own assessment: the evidence contradicts hard requirement(s) "
                + "; ".join(contradicted) + ", so no answer can make this job eligible"])
        posting = self.postings[posting_id]
        if self.search_preferences.get("us_wide") and re.search(
                r"relocat|commut|\blocal to\b|on-?site in|in-office|in office|based in|live in|move to|city|metro",
                f"{question} {blocking_requirement}", re.IGNORECASE):
            return _rejected_action("ask_candidate", [
                "the user's search preference already covers location: any U.S. location is acceptable with no relocation "
                "restriction, so do not ask about relocating, commuting, or working on site in a U.S. city. Treat such a "
                "requirement as acceptable for this search. The preference is not evidence and says nothing about work "
                "authorization, citizenship, or export-control status; those remain unknown unless evidence or an "
                "answer establishes them."])
        # Consistency with the Scout's own assessment (not a qualification decision): an item the assessment records
        # as preferred never pauses a job.
        preferred = {_norm_words(r.get("requirement", "")) for r in requirements if not r.get("required")}
        if _norm_words(blocking_requirement) in preferred:
            return _rejected_action("ask_candidate", [
                "your assessment records this as a preferred item (required=false); a missing preferred qualification "
                "does not pause a job. Record the disposition instead."])
        memory_record = None
        if self.ask_hook is not None:
            memory_record, why = self.ask_hook(posting_id, question, blocking_requirement, posting)
            if memory_record is None:
                return _rejected_action("ask_candidate", [why + "; check_history shows the saved questions and answers"])
        else:
            earlier = self._earlier_question(posting_id)
            if earlier or not self.clarifications.take(posting_id):
                return _rejected_action("ask_candidate", [earlier or f"a question about {posting_id} was already asked in "
                                        "this search; at most one per candidate and posting"])
        record = {"posting_id": posting_id, "title": posting.title, "employer": posting.employer,
                  "location": posting.location, "profile_version": self.profile.version, "question": question,
                  "blocking_requirement": blocking_requirement, "requirements": requirements}
        linked = bool(memory_record and memory_record.get("linked"))
        if memory_record is not None:
            record["memory_id"] = memory_record["clar_id"]
        if linked:
            record["linked_to_existing_question"] = {"memory_id": memory_record["clar_id"],
                                                     "question": memory_record["question"],
                                                     "asked_for": memory_record.get("posting_title")
                                                     or memory_record.get("posting_id")}
        self.dispositions[posting_id] = {"disposition": "needs_answer", "question": record}
        self._record(posting_id, "clarification_requested", memory_record["question"] if linked else question,
                     {"blocking_requirement": blocking_requirement, "linked_memory": memory_record["clar_id"]}
                     if linked else {"blocking_requirement": blocking_requirement})
        if linked:
            return ToolResult(True, {"accepted": True, "recorded": "needs_answer", "posting_id": posting_id,
                                     "linked_question": memory_record["clar_id"],
                                     "observation": "This job is waiting on your existing question about "
                                                    f"{memory_record['requirement']!r} ({memory_record['clar_id']}); "
                                                    "no new question was asked. When the candidate answers, this job "
                                                    "needs its other requirements assessed again."})
        return ToolResult(True, {"accepted": True, "recorded": "needs_answer", "posting_id": posting_id,
                                 "memory_id": record.get("memory_id"),
                                 "effect": "this posting cannot be prepared until the candidate answers"})

    def _tool_review_assessment(self, posting_id: str) -> ToolResult:
        """The full recorded assessment of one posting (this session, or an earlier session of this candidate's
        search). Read-only; returns what was recorded, never a new judgment."""
        d = self.dispositions.get(posting_id)
        if d is not None:
            return ToolResult(True, {"posting_id": posting_id, "recorded_in": "this session", **d})
        prior = (self.prior_assessments or {}).get(posting_id)
        if prior is not None:
            return ToolResult(True, {"posting_id": posting_id, "recorded_in": "an earlier session", **prior})
        if posting_id in self.drafts:  # live 2026-12-01: after a refusal the Scout looked here and found nothing
            return ToolResult(True, {"posting_id": posting_id, "recorded": "nothing yet: the last attempt was refused",
                                     "last_attempt_requirements": self.drafts[posting_id],
                                     "note": "Send the decision again restating only the items you change; these "
                                             "items are kept."})
        return _error(f"no recorded assessment for {posting_id}")

    def _tool_finish_search(self, summary: str, reason: str = "other") -> ToolResult:
        counts: dict[str, int] = {}
        for d in self.dispositions.values():
            counts[d["disposition"]] = counts.get(d["disposition"], 0) + 1
        rec = self._recommended_count()
        if reason not in ("target_reached", "no_relevant_candidates_remain", "budget_low", "other"):
            return _rejected_action("finish_search", ["reason must be target_reached, no_relevant_candidates_remain, "
                                                      "budget_low, or other"])
        budget = self.budget_view() if callable(self.budget_view) else None
        if reason == "budget_low" and budget is not None and (budget.get("about_requests_left") or 0) >= LOW_BUDGET_REQUESTS:
            return _rejected_action("finish_search", [
                f"budget_low is accepted only when the budget estimate shows fewer than {LOW_BUDGET_REQUESTS} more "
                f"requests at the recent reservation size; ${budget['left_usd']:.4f} is left, an estimated "
                f"{budget['about_requests_left']} or more. This is an estimate, not a spending refusal: the ledger "
                "decides each request and stops the search itself when one does not fit. Continue, or finish with the "
                "actual reason."])
        if reason == "target_reached" and rec < self.max_results:
            return _rejected_action("finish_search", [f"target_reached needs {self.max_results} recommendations; this "
                                                      f"search has {rec}. {len(self._remaining())} candidate(s) have not "
                                                      "been offered yet (next_candidates)."])
        remaining = len(self._remaining()) if self.pool is not None else None
        if (self.light and remaining and rec < self.max_results and reason in ("other", "no_relevant_candidates_remain")
                and not getattr(self, "_early_finish_reminded", False)):
            # light discovery (live comparison 2026-12-01: two models ended "because the queue is empty" with promising
            # postings unread): one reminder whatever the budget estimate; the Scout's second choice stands
            self._early_finish_reminded = True
            return _rejected_action("finish_search", [
                f"{remaining} promising posting(s) ranked for this candidate have not been shown yet and {rec} of the "
                f"{self.max_results} wanted matches are recorded. next_prospects shows them (already read). Finish "
                "again if you still judge that stopping is right (your reason is recorded)."])
        if (reason == "other" and remaining and rec < self.max_results and budget is not None
                and (budget.get("about_requests_left") or 0) >= LOW_BUDGET_REQUESTS
                and not getattr(self, "_early_finish_reminded", False)):
            # one reminder per session (live 2026-11-30: a search ended because one job awaited the candidate's
            # answer, with 1,140 filtered listings unread and $0.14 left). The Scout's own second choice is final.
            self._early_finish_reminded = True
            return _rejected_action("finish_search", [
                f"{remaining} listing(s) that passed the filters have not been offered yet, {rec} of the "
                f"{self.max_results} wanted matches are recorded, and an estimated {budget['about_requests_left']} or "
                "more requests fit the budget. A question waiting for the candidate's answer pauses only that job; it "
                "does not block other jobs. Continue (next_candidates), or call finish_search again if you still "
                "judge that stopping is right (your reason is recorded)."])
        return ToolResult(True, {"accepted": True, "search": {"summary": summary, "counts": counts, "reason": reason,
                                                              "recommended": rec, "target": self.max_results,
                                                              "remaining_unoffered_candidates": remaining,
                                                              **({"budget_at_finish": budget} if budget else {})}},
                          terminal="search_finished")


LOW_BUDGET_REQUESTS = 2  # a read and a decision; a heuristic for the Scout's own choice, never a ledger refusal


def budget_facts(budget: Any) -> dict[str, Any]:
    """The real remaining search budget, as the ledger-backed budget object holds it (no estimate of the Scout's).
    A request is sent only while its reservation fits what is left, so the count uses the recent reservations."""
    left = max(0.0, float(budget.remaining_usd))
    recent = (budget.log or [])[-3:]
    known = [x["usd"] for x in recent if x.get("status") == "known" and x.get("usd") is not None]
    ups = [x["upper_bound_usd"] for x in recent if x.get("upper_bound_usd")]
    res = max(ups) if ups else None
    cost = (sum(known) / len(known)) if known else None
    # Each request is sent only while its reservation (a conservative upper bound) fits what is left; afterwards only
    # its actual cost is charged and the rest is released (live 2026-11-29: "about 5 requests left" was shown with
    # $0.25 left, then 14 requests cost $0.109). So: none if the reservation does not fit, else one plus what the
    # remainder above one reservation covers at the recent actual cost.
    if res is None:
        about = None
    elif left < res:
        about = 0
    else:
        about = 1 + int((left - res) // max(max(known) if known else res, 1e-6))  # largest recent actual cost
    return {"left_usd": round(left, 4),
            "recent_request_cost_usd": round(cost, 4) if cost is not None else None,
            "recent_reservation_usd": round(res, 4) if res else None,
            "about_requests_left": about,
            "note": "left_usd is from the spending ledger. Each request needs its reservation (recent_reservation_usd, "
                    "a conservative upper bound) to fit what is left; only its actual cost (about "
                    "recent_request_cost_usd) is then charged. about_requests_left is an ESTIMATE at the recent actual "
                    "cost; larger requests (long decisions, many postings) cost more. Only the ledger's decision on the "
                    "next request is authoritative; it stops the search itself when a request does not fit."}


def _error(message: str) -> ToolResult:
    return ToolResult(False, {"error": message})


def _rejected_action(name: str, problems: list[str]) -> ToolResult:
    return ToolResult(False, {"error": f"{name} was not accepted; the run continues", "problems": problems})
