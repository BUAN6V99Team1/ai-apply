"""Candidate workspace: explicit discovery and selected-job preparation entry points (M4 workspace).

The interactive journey is split in two, and nothing in the first step starts the second:

``run_discovery``
    The Scout searches the configured employers in *discovery mode* and records one disposition per
    investigated posting: recommend (saves a selectable opportunity brief), skip, or ask the candidate
    (inline, at most one question per candidate and posting). It makes **no Preparer or judge
    request**, reserves nothing, and generates no documents. Up to ``max_results`` (10) recommendations.

``prepare_selected``
    The candidate selected exactly one recommended posting. The Preparer receives that posting's saved
    Scout brief and the same profile version used for discovery. The usual reservation, judge review,
    rendering, and release-time availability checks apply. A second call for the same candidate and
    posting while one is running gets "in progress" and sends no request; a queued package for the same
    candidate, profile version, and posting is offered instead of new work.

**Shared allowance.** ``Allowance`` holds one $0.50 limit for the search and one package. Discovery
may use at most ``DISCOVERY_SHARE_USD`` so a package stays fundable; preparation gets what remains.
Both phases are recorded separately and saved next to the search, so a second button press never
resets the budget. Each phase still uses a ``Budget`` (preflight upper bound, uncertain spend stops).

The end-to-end runner ``aiapply.workflow.run_workflow`` is unchanged and still used by the regression
tests and the historical demos.

Outputs go under ``runs/workspace/<candidate_id>/`` (gitignored). Traces use the workflow timeline
format, with event numbers continuing from the search into preparation, so the replay views can show
one ordered run.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from aiapply.agentcore import ClarificationLedger, StepCounter, now, tool_set
from aiapply.evidence import REPO_ROOT
from aiapply.judge import JUDGE_INSTRUCTIONS, REVIEW_SCHEMA
from aiapply.postings import Posting, load_posting
from aiapply.scout.agent import DECISION_POINT as SCOUT_DECISION_POINT
from aiapply.scout.agent import DEFAULT_MODEL, DISCOVERY_MAX_OUTPUT_TOKENS, ScoutSession, build_world, new_run_id, run_scout
from aiapply.scout.budget import RUN_CEILING_USD, Budget
from aiapply.scout.provider import ModelProvider

WORKSPACE_ROOT = REPO_ROOT / "runs" / "workspace"
JOURNEY_LIMIT_USD = 0.50
DISCOVERY_SHARE_USD = 0.25
DISCOVERY_MAX_STEPS = 40
PREPARATION_MAX_STEPS = 24
MAX_RESULTS = 10
FICTIONAL_EMPLOYERS = ["Brightwater Home Goods", "Keystone Ridge Foods", "Arden Lake Therapeutics",
                       "Riverside Market Logistics", "Northline Parts Supply"]
PREPARER_DECISION_POINT = "aiapply/preparer/agent.py::run_preparer"
ENTRY_POINTS = {"discovery": "aiapply/workspace.py::run_discovery", "preparation": "aiapply/workspace.py::prepare_selected"}

_locks: dict[tuple[str, str], threading.Lock] = {}
_locks_guard = threading.Lock()


# --- shared allowance ----------------------------------------------------------------------------

@dataclass
class Allowance:
    """One spending limit for a search plus one package. Phases are recorded separately."""

    limit_usd: float = JOURNEY_LIMIT_USD
    phases: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 0 < self.limit_usd <= RUN_CEILING_USD:
            raise ValueError(f"allowance must be in (0, {RUN_CEILING_USD}] USD")

    @property
    def spent_usd(self) -> float:
        return sum(p["known_usd"] + p["uncertain_usd"] for p in self.phases)

    @property
    def remaining_usd(self) -> float:
        return round(self.limit_usd - self.spent_usd, 6)

    def budget_for(self, cap_usd: float | None = None) -> Budget | None:
        avail = self.remaining_usd if cap_usd is None else min(cap_usd, self.remaining_usd)
        return Budget(limit_usd=avail) if avail > 0 else None

    def record(self, phase: str, budget: Budget, mode: str) -> dict[str, Any]:
        entry = {"phase": phase, "mode": mode, "limit_usd": budget.limit_usd, "known_usd": round(budget.known_usd, 6),
                 "uncertain_usd": round(budget.uncertain_usd, 6), "requests": budget.requests_sent, "at": now()}
        if mode != "live":
            entry["note"] = "SCRIPTED or saved replay: no API request was made; $0 spent"
            entry["known_usd"] = entry["uncertain_usd"] = 0.0
        self.phases.append(entry)
        return entry

    def to_json(self) -> dict[str, Any]:
        return {"limit_usd": self.limit_usd, "phases": self.phases, "spent_usd": round(self.spent_usd, 6),
                "remaining_usd": self.remaining_usd}

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> "Allowance":
        return cls(limit_usd=d.get("limit_usd", JOURNEY_LIMIT_USD), phases=list(d.get("phases", [])))


class EventLog(list):
    """The run timeline. Each appended event gets its sequence number at once, so a UI can show progress
    from real events while the run is still going (``on_event``)."""

    def __init__(self, initial: list[dict[str, Any]] | None = None, on_event: Callable[[dict], None] | None = None):
        super().__init__(initial or [])
        self.on_event = on_event

    def append(self, event: dict[str, Any]) -> None:  # type: ignore[override]
        event.setdefault("seq", len(self) + 1)
        super().append(event)
        if self.on_event is not None:
            try:
                self.on_event(event)
            except Exception:  # a display problem must never break a run
                pass


def text_sha(text: str) -> str:
    """Full SHA-256 of posting text: the 'materially unchanged posting' part of the reuse key."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def safe_name(posting_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", posting_id)[:80]


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


# --- discovery -----------------------------------------------------------------------------------

@dataclass
class SearchResult:
    run_id: str
    out_dir: Path
    status: str  # search_finished | search_complete | stopped
    stop_reason: str
    detail: str
    results: list[dict[str, Any]]  # every posting with a disposition, recommended first
    searched: list[dict[str, Any]]
    allowance: Allowance
    trace: dict[str, Any]


def _searched(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for i, e in enumerate(events):
        if e.get("kind") == "observation" and e.get("agent") == "scout" and e.get("tool") == "search_postings":
            r = e.get("result") or {}
            out.append({"employer": r.get("employer") or "?", "ok": e.get("ok"), "results": r.get("result_count"),
                        "error": r.get("error"), "seq": e.get("seq")})
    return out


# The Scout's screening policy version recorded on each assessment (instructions and deterministic consistency checks).
# Reuse across sessions: the deterministic checks are re-applied to every saved assessment for free (current_state).
# A change to model-judgment policy is not re-run automatically for older assessments; an operator correction or an
# explicit reassessment is needed (documented fallback in docs/review/discovery_yield_audit_2026-11-28.md).
SCOUT_POLICY_VERSION = "scout-policy-2026-11-30-fit"  # progress.FIT_POLICY_SCOUT


def _results(world: Any, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seq_of: dict[tuple[str, str], int] = {}
    for e in events:
        if e.get("kind") == "observation" and e.get("tool") == "record_decisions" and e.get("ok"):
            for x in (e.get("result") or {}).get("results") or []:
                if x.get("accepted") and x.get("posting_id"):
                    seq_of[(x["posting_id"], "record_decisions")] = e["seq"]
        if e.get("kind") == "observation" and e.get("ok") and e.get("tool") in ("recommend_posting", "skip_posting",
                                                                                  "ask_candidate"):
            res = e.get("result") or {}
            pid = (res.get("posting_id") or res.get("brief", {}).get("posting_id")
                   or res.get("skip", {}).get("posting_id") or res.get("question", {}).get("posting_id"))
            if pid:
                seq_of[(pid, e["tool"])] = e["seq"]
    rows = []
    for pid, d in world.dispositions.items():
        p = world.postings.get(pid)
        snap = world.posting_snapshots.get(pid, {})
        src = world.source_of(pid) or {}
        row = {"posting_id": pid, "disposition": d["disposition"], "title": p.title if p else snap.get("title"),
               "employer": p.employer if p else snap.get("employer"), "location": (p.location if p else None) or None,
               "posting_url": src.get("posting_url"), "application_url": src.get("application_url"),
               "source": "job board" if src else "fictional saved posting"}
        if getattr(world, "us_only", False):
            row["us_location_eligibility"] = world.eligibility(pid)
        # inputs a later session checks before reusing this assessment (aiapply/live.py::discovery_progress)
        row.update(assessed_profile_version=world.profile.version, scout_policy=SCOUT_POLICY_VERSION,
                   posting_text_sha256=text_sha(snap["text"]) if snap.get("text") else None)
        if d.get("held"):
            row["effective_disposition"] = "held"
            parts = []
            if d["brief"].get("unassessed_requirements"):
                parts.append("required items not assessed: " + "; ".join(
                    u[:120] for u in d["brief"]["unassessed_requirements"]))
            if d["brief"].get("support_not_shown"):
                parts.append("support not shown for: " + "; ".join(
                    f"{x['requirement'][:100]} ({', '.join(x['not_shown'])})" for x in d["brief"]["support_not_shown"]))
            row["held_reason"] = " | ".join(parts)
        if d["disposition"] == "recommended":
            reqs = d["brief"].get("requirements") or []
            row.update(fit_reason=d["brief"]["fit_reason"], material_gap=d["brief"]["material_gap"],
                       fit_strength=d["brief"].get("fit_strength", "moderate"),
                       required_met=sum(1 for r in reqs if r.get("required") and r.get("status") == "met"),
                       required_total=sum(1 for r in reqs if r.get("required")),
                       required_unconfirmed=[r["requirement"] for r in reqs
                                             if r.get("required") and r.get("status") != "met"],
                       brief_file=f"briefs/{safe_name(pid)}.json", decided_at_event=seq_of.get((pid, "recommend_posting")))
        elif d["disposition"] == "skipped":
            row.update(reason=d["skip"]["reason"], decided_at_event=seq_of.get((pid, "skip_posting")))
        else:
            row.update(question=d["question"]["question"], blocking_requirement=d["question"]["blocking_requirement"],
                       decided_at_event=seq_of.get((pid, "ask_candidate")))
            if d.get("brief"):  # light discovery: the Scout's fit, kept for when the question is answered
                row.update(brief_file=f"briefs/{safe_name(pid)}.json", fit_reason=d["brief"].get("fit_reason"),
                           material_gap=d["brief"].get("material_gap"), provisional_fit=d["brief"].get("fit_strength"))
        level = ((d.get("brief") or d.get("skip") or d.get("question") or {}).get("assessment_level"))
        row["assessment_level"] = level or "detailed"
        if level == "discovery":
            row["decided_at_event"] = seq_of.get((pid, "record_decisions"))
        rows.append(row)
    order = {"recommended": 0, "needs_answer": 1, "skipped": 2}
    strength = {"strong": 0, "reasonable": 1, "moderate": 1, "stretch": 2, "partial": 2}
    # Recommended first, ordered by the Scout's own fit assessment (strength, then hard requirements met with cited
    # evidence, then unmet ones); no invented percentages.
    return sorted(rows, key=lambda r: (order[r["disposition"]], strength.get(r.get("fit_strength"), 1),
                                       -(r.get("required_met") or 0),
                                       (r.get("required_total") or 0) - (r.get("required_met") or 0),
                                       r.get("decided_at_event") or 0))


def _counts(world: Any, events: list[dict[str, Any]], results: list[dict[str, Any]]) -> dict[str, Any]:
    """Fetched, shown, read, assessed, and recommended are different numbers; never imply one is another."""
    fetched: dict[str, int] = {}
    for e in events:
        if e.get("kind") == "source_fetch" and e.get("ok"):
            fetched[e["employer"]] = e.get("posting_count") or 0
    saved = {p.employer for p in world.postings.values() if not (world.sources and p.posting_id in world.sources.postings)}
    for emp in world.employers:
        if emp not in fetched and emp in saved:
            fetched[emp] = sum(1 for p in world.postings.values() if p.employer == emp)
    obs = [e for e in events if e.get("kind") == "observation" and e.get("tool") == "search_postings" and e.get("ok")]
    supplied = set(getattr(world, "supplied_read", set()) or set())
    if supplied:  # live 2026-12-01: a recheck given the saved posting reported "1 fetched from boards, 0 read"
        fetched = {emp: n for emp, n in fetched.items() if not any(
            world.postings.get(p) is not None and world.postings[p].employer == emp for p in supplied)}
    return {"fetched_from_boards": sum(fetched.values()), "fetched_by_employer": fetched,
            "listed_to_scout": sum((e.get("result") or {}).get("result_count", 0) for e in obs),
            "excluded_outside_us": sum((e.get("result") or {}).get("excluded_outside_us", 0) for e in obs),
            "read_in_full": len(set(world.read_postings) | supplied),
            "saved_posting_supplied": len(supplied), "assessed": len(world.dispositions),
            "recommended": sum(r["disposition"] == "recommended" for r in results),
            "needs_answer": sum(r["disposition"] == "needs_answer" for r in results),
            "skipped": sum(r["disposition"] == "skipped" for r in results)}


def _stop_category(scout: Any, outcome: dict[str, Any], target: int) -> str:
    """Why the search ended, in one of a few explicit categories (shown to the user)."""
    if scout.status == "search_complete":
        return "target_reached"
    if scout.status == "search_finished":
        reason = ((scout.result or {}).get("reason")) or "other"
        if reason == "target_reached":
            return "target_reached"
        if outcome.get("remaining_candidates") == 0:
            return "candidates_exhausted"
        return {"no_relevant_candidates_remain": "model_judged_rest_irrelevant",
                "budget_low": "model_finished_low_budget",
                "reassessment_complete": "reassessed"}.get(reason, "model_finished")
    if scout.status == "screening_scope_failure":
        return "screening_failure"
    return {"budget_exhausted": "budget_limit", "paid_disabled": "paid_execution_off", "max_steps": "step_limit",
            "max_total_steps": "step_limit", "provider_error": "technical_failure", "usage_unknown": "technical_failure",
            "repeated_invalid_action": "invalid_actions",
            "budget_config_error": "technical_failure", "invalid_action": "invalid_actions", "output_limit": "output_limit",
            "allowance_exhausted": "budget_limit"}.get(scout.stop_reason, scout.stop_reason or "stopped")


def _coverage(world: Any, events: list[dict[str, Any]], results: list[dict[str, Any]], pool: Any,
              board_status: list) -> list[dict[str, Any]]:
    """Per employer: fetched, filtered, offered to the model, read, assessed, recommended (all different numbers)."""
    status = {b.employer: b for b in board_status}
    offered: dict[str, int] = {}
    for b in pool.batches:
        for pid in b["postings"]:
            emp = world.sources.postings[pid].employer if pid in world.sources.postings else "?"
            offered[emp] = offered.get(emp, 0) + 1
    listed: dict[str, set] = {}
    for e in events:
        if e.get("kind") == "observation" and e.get("tool") == "search_postings" and e.get("ok"):
            listed.setdefault(e["result"]["employer"], set()).update(r["posting_id"] for r in e["result"]["results"])
    emp_of = lambda pid: (world.postings[pid].employer if pid in world.postings else None)  # noqa: E731
    rows = []
    for name, st in pool.stats.items():
        b = status.get(name)
        read = sum(1 for pid in world.read_postings if emp_of(pid) == name)
        screened = sum(1 for pid in (getattr(world, "listing_verdicts", {}) or {})
                       if pid in world.sources.postings and world.sources.postings[pid].employer == name)
        assessed = sum(1 for r in results if r.get("employer") == name)
        rec = sum(1 for r in results if r.get("employer") == name and r["disposition"] == "recommended")
        rows.append({"employer": name, "board_ok": bool(b and b.ok), "from_cache": bool(b and b.from_cache),
                     "fetched_at": b.fetched_at if b else None, "error": b.error if b else None,
                     "fetched": st["fetched"], "outside_us_excluded": st["outside_us"],
                     "us_or_unknown": st["us_or_unknown"], "title_matches": st["title_match"],
                     "offered_in_batches": offered.get(name, 0), "model_screened": screened,
                     "listed_by_search": len(listed.get(name, ())),
                     "read_in_full": read, "assessed": assessed, "recommended": rec})
    for name, b in status.items():
        if name not in pool.stats:
            rows.append({"employer": name, "board_ok": False, "from_cache": False, "fetched_at": None, "error": b.error,
                         "fetched": 0, "outside_us_excluded": 0, "us_or_unknown": 0, "title_matches": 0,
                         "offered_in_batches": 0, "model_screened": 0, "listed_by_search": 0, "read_in_full": 0,
                         "assessed": 0, "recommended": 0})
    return sorted(rows, key=lambda r: (-r["recommended"], -r["assessed"], -r["title_matches"], r["employer"]))


def screening_counts(world: Any, pool: Any, results: list[dict[str, Any]]) -> dict[str, Any]:
    """Stage counts for one session, each a different number (discovery-screening-2026-11-29): fetched, rule-screened
    (location and occupation rules), rule-passed, shown to the model, model-screened (an explicit verdict), read in
    full, and assessed (a recorded disposition), plus the employers at each model stage."""
    verdicts = getattr(world, "listing_verdicts", {}) or {}
    emp = lambda pid: (world.sources.postings[pid].employer if world.sources is not None  # noqa: E731
                       and pid in world.sources.postings else (world.postings[pid].employer if pid in world.postings else "?"))
    by: dict[str, int] = {}
    for v in verdicts.values():
        by[v["verdict"]] = by.get(v["verdict"], 0) + 1
    shown = [pid for b in pool.batches for pid in b["postings"]]
    screened_emp: dict[str, int] = {}
    for pid in verdicts:
        screened_emp[emp(pid)] = screened_emp.get(emp(pid), 0) + 1
    skips = getattr(world, "screening_skips", {}) or {}
    return {"fetched": sum(s["fetched"] for s in pool.stats.values()),
            "rule_screened": sum(s["us_or_unknown"] for s in pool.stats.values()),
            "rule_passed": sum(s["title_match"] for s in pool.stats.values()),
            "shown_to_model": len(set(shown)), "model_screened": len(verdicts), "model_verdicts": by,
            "read_in_full": len(world.read_postings), "assessed": len(results),
            "screening_skips": {k: sum(1 for x in skips.values() if x == k) for k in ("clear_gap", "not_relevant")},
            "full_assessments": len(results) - len(skips),
            "employers_screened": len(screened_emp),
            "largest_employer_share": round(max(screened_emp.values()) / len(verdicts), 3) if verdicts else None,
            "employers_read": len({emp(p) for p in world.read_postings})}


def _batches(pool: Any, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seqs = [e["seq"] for e in events if e.get("kind") == "observation" and e.get("tool") == "next_candidates" and e.get("ok")]
    return [{**b, "event": seqs[i] if i < len(seqs) else None} for i, b in enumerate(pool.batches)]


def _timeline_trace(kind: str, *, run_id: str, provider_mode: str, candidate: Any, model: str, events: list[dict],
                    outcome: dict[str, Any], allowance: Allowance, budget: Budget | None, extra: dict[str, Any]) -> dict[str, Any]:
    trace = {
        "trace_format": "aiapply-workspace-trace-v1",
        "phase": kind,
        "mode": "LIVE model run" if provider_mode == "live"
        else "SCRIPTED offline test double: model and judge outputs were written by a script, not chosen by a model "
             "(tools, code checks, renderer, and page counts are real)",
        "workflow_run_id": run_id,
        "entry_point": ENTRY_POINTS[kind],
        "candidate_id": candidate.candidate_id,
        "candidate_uploaded": candidate.uploaded,
        "profile_version": candidate.profile.version,
        "started_at": extra.pop("started_at"),
        "requested_model": model,
        "decision_points": {"scout": SCOUT_DECISION_POINT, "preparer": PREPARER_DECISION_POINT},
        "outcome": outcome,
        "allowance": allowance.to_json(),
        "budget": budget.summary() if budget is not None else None,
        "replay": {"event_numbers": "continue from the search into preparation, so one run reads in order",
                   "tool_sets_file": "tool_sets.json"},
        **extra,
        "timeline": events,
    }
    if provider_mode != "live" and trace["budget"]:
        trace["budget"]["note"] = "SCRIPTED: usage figures are placeholders; no API request was made and $0 was spent."
    return trace


def run_discovery(candidate: Any, provider: ModelProvider, *, store: Any = None, sources: Any = None,
                  employers: list[str] | None = None, out_root: Path | None = None, as_of: str | None = None,
                  model: str = DEFAULT_MODEL, max_results: int = MAX_RESULTS, max_steps: int = DISCOVERY_MAX_STEPS,
                  allowance: Allowance | None = None, on_event: Callable[[dict], None] | None = None,
                  budget: Budget | None = None, hooks: dict[str, Any] | None = None, us_only: bool = False,
                  scenario_extra: dict[str, Any] | None = None, run_id: str | None = None,
                  context: dict[str, Any] | None = None, pool: Any = None, board_status: list | None = None,
                  pool_decided: set[str] | None = None) -> SearchResult:
    """Find up to ``max_results`` opportunities for this candidate. Never starts the Preparer or the judge.

    The live account workspace passes a ledger-backed ``budget`` (aiapply/ledger.py), memory ``hooks``
    (aiapply/memory.py), and ``us_only``; the older ``Allowance`` path remains for the offline sample tests."""
    run_id = run_id or new_run_id("search")
    started = now()
    label = "LIVE" if provider.mode == "live" else "SCRIPTED"
    out_dir = Path(out_root or WORKSPACE_ROOT) / candidate.candidate_id / f"{label}-{run_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    allowance = allowance or Allowance()
    if store is not None and store.candidate != candidate.candidate_id:
        store = store.for_candidate(candidate.candidate_id)
    scenario = {"scenario_id": "workspace-search", "mode": "discovery", "candidate_id": candidate.candidate_id,
                "as_of": as_of or datetime.now(timezone.utc).date().isoformat(),
                "configured_employers": list(employers or FICTIONAL_EMPLOYERS), "max_results": max_results,
                "us_only": us_only, **(scenario_extra or {})}
    hooks = dict(hooks or {})
    if pool is not None:
        failed = {b.employer: b.error for b in board_status or [] if not b.ok}
        hooks.update(pool=pool, pool_decided=set(pool_decided or ()), pool_errors=failed)
        remaining = len(pool.remaining(set(pool_decided or ())))
        scenario["pool_note"] = (f"Target: {max_results} recommendation(s). Candidate pool: {remaining} plausible U.S. "
                                 f"posting(s) not yet assessed, from {sum(1 for b in board_status or [] if b.ok)} "
                                 f"job board(s) read successfully"
                                 + (f"; {len(failed)} board(s) unavailable: {', '.join(sorted(failed))}" if failed else "")
                                 + ". Use next_candidates for ranked batches.\n\nCANDIDATE SUMMARY (facts copied from "
                                 "the profile with record IDs; get_candidate_evidence returns the full records and the "
                                 "versioned refs to cite):\n"
                                 + __import__("aiapply.sources.pool", fromlist=["candidate_context"])
                                 .candidate_context(candidate.profile))
    events = EventLog(on_event=on_event)
    tool_sets: dict[str, Any] = {}
    budget = budget if budget is not None else allowance.budget_for(DISCOVERY_SHARE_USD)
    if budget is None:
        outcome = {"status": "stopped", "stop_reason": "allowance_exhausted",
                   "detail": "the shared allowance for this search and package is used up"}
        trace = _timeline_trace("discovery", run_id=run_id, provider_mode=provider.mode, candidate=candidate, model=model,
                                events=list(events), outcome=outcome, allowance=allowance, budget=None,
                                extra={"started_at": started, "scenario": scenario})
        _write_json(out_dir / "trace.json", trace)
        return SearchResult(run_id, out_dir, "stopped", "allowance_exhausted", outcome["detail"], [], [], allowance, trace)
    scout = run_scout(scenario, provider, budget, model=model, max_steps=max_steps, steps=StepCounter(max_steps),
                      events=events, run_id=run_id, clarifications=ClarificationLedger(), session_label="scout-1",
                      tool_sets=tool_sets, sources=sources, store=store, profile=candidate.profile, hooks=hooks,
                      max_output_tokens=DISCOVERY_MAX_OUTPUT_TOKENS)
    phase = allowance.record("discovery", budget, provider.mode)
    if store is not None:
        store.record_spend(run_id, "discovery", provider.mode, phase["known_usd"], phase["uncertain_usd"], phase["requests"])
    world = scout.session.world
    results = _results(world, events)
    if store is not None:
        for r in results:  # refreshing a search never regenerates documents: point at the saved application
            q = store.queue_entry(r["posting_id"])
            if q and q["package_usable"]:
                r["already_prepared"] = {"run_id": q["run_id"], "queued_at": q["queued_at"],
                                         "package_dir": q["package_dir"]}
    for r in results:
        if not world.dispositions[r["posting_id"]].get("brief"):  # recommendations, and light-discovery questions
            continue                                              # (their provisional brief, used once answered)
        brief = world.dispositions[r["posting_id"]]["brief"]
        snap = world.posting_snapshots.get(r["posting_id"], {})
        _write_json(out_dir / r["brief_file"], {
            "brief": brief, "decided_at_event": r["decided_at_event"],
            "posting_snapshot": snap, "posting_text_sha256": text_sha(snap.get("text", "")) if snap else None})
    searched = _searched(events)
    outcome = {"status": scout.status, "stop_reason": scout.stop_reason, "detail": scout.detail,
               "recommended": sum(r["disposition"] == "recommended" and r.get("effective_disposition") != "held"
                                  for r in results),
               "held": sum(r.get("effective_disposition") == "held" for r in results),
               "needs_answer": sum(r["disposition"] == "needs_answer" for r in results),
               "skipped": sum(r["disposition"] == "skipped" for r in results),
               "counts": _counts(world, events, results), "requests": budget.requests_sent,
               "preparer_requests": 0, "judge_requests": 0}
    if pool is not None:
        decided = set(world.dispositions) | set(pool_decided or ())
        outcome["remaining_candidates"] = len(pool.remaining(decided))
        outcome["coverage"] = _coverage(world, events, results, pool, board_status or [])
        # Boards were fetched before the session (no Scout events), so fetched/filtered counts come from the pool.
        outcome["counts"]["fetched_from_boards"] = sum(s["fetched"] for s in pool.stats.values())
        outcome["counts"]["fetched_by_employer"] = {e: s["fetched"] for e, s in pool.stats.items()}
        outcome["counts"]["excluded_outside_us"] = sum(s["outside_us"] for s in pool.stats.values())
        outcome["counts"]["offered_in_batches"] = sum(len(b["postings"]) for b in pool.batches)
        outcome["batches"] = _batches(pool, events)
        outcome["screening"] = screening_counts(world, pool, results)
        outcome["board_status"] = [vars(b) for b in board_status or []]
    outcome["stop_category"] = _stop_category(scout, outcome, max_results)
    if getattr(world, "light", False):
        from aiapply.scout.light import DISCOVERY_POLICY
        outcome["discovery_policy"] = DISCOVERY_POLICY
        outcome["light"] = {"shown_already_read": len(world.light_shown | world.supplied_read),
                            "decided": len(world.dispositions),
                            "asked_by_software": sum(1 for d in world.dispositions.values()
                                                     if (d.get("question") or {}).get("asked_by_software"))}
    if getattr(world, "listing_verdicts", None):  # listing-level screening (not job decisions), reused later
        from aiapply.sources.pool import SCREENING_VERSION
        _write_json(out_dir / "listing_screening.json", {
            "profile_version": candidate.profile.version, "screening_version": SCREENING_VERSION,
            "note": "model verdicts on listing rows (titles and locations only); not job decisions",
            "verdicts": world.listing_verdicts})
    _write_json(out_dir / "tool_sets.json", tool_sets)
    _write_json(out_dir / "results.json", {"run_id": run_id, "candidate_id": candidate.candidate_id,
                                           "profile_version": candidate.profile.version, "outcome": outcome,
                                           "results": results, "searched": searched, **(context or {})})
    _write_json(out_dir / "allowance.json", allowance.to_json())
    _write_json(out_dir / "scout_session.json", {
        "scenario": scenario, "input_items": scout.session.input_items, "pending_terminal": scout.session.pending_terminal,
        "read_postings": sorted(world.read_postings), "dispositions": world.dispositions,
        "posting_snapshots": world.posting_snapshots, "last_seen_event": scout.session.last_seen_event,
        "asked": world.clarifications.asked})
    trace = _timeline_trace("discovery", run_id=run_id, provider_mode=provider.mode, candidate=candidate, model=model,
                            events=list(events), outcome=outcome, allowance=allowance, budget=budget,
                            extra={"started_at": started, "scenario": scenario, "searched": searched, **(context or {})})
    _write_json(out_dir / "trace.json", trace)
    return SearchResult(run_id, out_dir, scout.status, scout.stop_reason, scout.detail, results, searched, allowance, trace)


# --- preparation of the one selected posting -----------------------------------------------------

@dataclass
class PreparationResult:
    status: str  # queued | held | needs_answer | returned_to_scout | stopped | existing_package | changed | in_progress | refused
    detail: str
    out_dir: Path | None = None
    package_dir: Path | None = None
    trace: dict[str, Any] | None = None
    existing: dict[str, Any] | None = None
    preparer_requests: int = 0
    judge_requests: int = 0


def load_search(search_dir: Path) -> dict[str, Any]:
    search_dir = Path(search_dir)
    return {"dir": search_dir, "trace": json.loads((search_dir / "trace.json").read_text(encoding="utf-8")),
            "results": json.loads((search_dir / "results.json").read_text(encoding="utf-8")),
            "tool_sets": json.loads((search_dir / "tool_sets.json").read_text(encoding="utf-8")),
            "allowance": Allowance.from_json(json.loads((search_dir / "allowance.json").read_text(encoding="utf-8")))}


def _posting_for(entry: dict[str, Any]) -> tuple[Posting | None, str | None]:
    """The posting the brief was written for, or the reason it cannot be used any more."""
    brief, snap = entry["brief"], entry.get("posting_snapshot") or {}
    # a job-board posting: the brief's source, or (targeted rechecks, 2026-11-30) the saved snapshot's own source
    if brief.get("source") or (snap.get("source") and snap.get("text")):
        if not snap:
            return None, "the posting text read during the search was not saved; search again"
        return Posting(snap["posting_id"], snap["title"], snap["employer"], snap.get("location") or "",
                       snap.get("employment_type") or "", snap.get("posted_date") or "",
                       snap.get("source_label") or "job board", snap["text"]), None
    try:
        posting = load_posting(brief["posting_id"])
    except (FileNotFoundError, ValueError) as exc:
        return None, f"the saved posting is no longer available ({exc}); search again"
    if entry.get("posting_text_sha256") and text_sha(posting.text) != entry["posting_text_sha256"]:
        return None, "the posting text changed after the search; search again so the Scout reassesses it"
    return posting, None


def _package_additional_evidence_sha(entry: dict[str, Any]) -> str:
    """The additional-evidence snapshot hash a queued package was built and reviewed with (a package queued before
    additional evidence existed had none)."""
    from aiapply.additional_evidence import EMPTY
    try:
        manifest = json.loads((Path(entry["package_path"]) / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return EMPTY.sha256
    return ((manifest.get("additional_evidence") or {}).get("sha256")) or EMPTY.sha256


def reuse_decision(store: Any, posting_id: str, profile_version: str, posting_sha: str | None,
                   additional_evidence_sha: str | None = None) -> tuple[str, dict | None, str]:
    """Server-side reuse check, before any paid work. Keyed by candidate (the store's scope), posting identity,
    profile version, and posting text, never by file name or browser session.

    Returns ("none", None, "") | ("reuse", entry, why) | ("changed", entry, why) | ("unusable", entry, why)."""
    entry = store.queue_entry(posting_id)
    if entry is None:
        return "none", None, ""
    if not entry["package_usable"]:
        return "unusable", entry, ("the saved package's files are missing or were changed after it was queued, so it "
                                   "cannot be reopened; purge that run to generate again")
    reasons = []
    if entry.get("profile_version") not in (None, profile_version):
        reasons.append(f"the candidate's evidence changed (package built from {entry['profile_version']}, current "
                       f"profile is {profile_version}), so a new version could cite the updated experience")
    if posting_sha and entry.get("posting_text_sha256") not in (None, posting_sha):
        reasons.append("the posting text changed since the package was prepared, so its requirements may differ")
    if additional_evidence_sha is not None and _package_additional_evidence_sha(entry) != additional_evidence_sha:
        # The saved package keeps the evidence and review it was built with; it never acquires the new answers.
        reasons.append("your additional evidence (saved answers) changed since the package was prepared; the saved "
                       "package keeps the evidence and review it had, and a new version would be needed to use the "
                       "change")
    if reasons:
        return "changed", entry, "; ".join(reasons)
    return "reuse", entry, "same candidate, profile version, posting, and posting text"


def prepare_selected(search_dir: Path, posting_id: str, candidate: Any, provider: ModelProvider, *, store: Any,
                     sources: Any = None, renderer: Any = None, model: str = DEFAULT_MODEL,
                     max_steps: int = PREPARATION_MAX_STEPS, as_of: str | None = None, availability: Any = None,
                     on_event: Callable[[dict], None] | None = None, reservation_ttl_s: float = 900.0,
                     new_version: bool = False, budget: Budget | None = None, hooks: dict[str, Any] | None = None,
                     max_reviews: int | None = None, availability_client: Any = None,
                     run_id: str | None = None, context: dict[str, Any] | None = None,
                     effective_requirements: list[dict[str, Any]] | None = None,
                     preserve_search_files: bool = False, compare: bool = False,
                     baseline_cache: Path | None = None, comparison_seed: int | None = None,
                     comparator: bool = True, current_disposition: str | None = None) -> PreparationResult:
    """Prepare the one posting the candidate selected, from its saved Scout brief.

    Reuse comes first: a usable package for the same candidate, profile version, and posting text is returned
    with no request. ``new_version=True`` (an explicit user choice) keeps an older package built from different
    evidence or posting text and prepares a new one. ``compare`` generates the zero-model baseline from the same
    snapshot and, unless ``comparator=False``, the one paid blinded comparison."""
    from aiapply.preparer.agent import run_preparer
    from aiapply.workflow import derive_judge_cycles

    search = load_search(search_dir)
    if search["results"]["candidate_id"] != candidate.candidate_id:
        return PreparationResult("refused", "this search belongs to another candidate")
    row = next((r for r in search["results"]["results"] if r["posting_id"] == posting_id), None)
    if row is None:
        return PreparationResult("refused", "this posting is not among the search results")
    # a light-discovery question answered since (its saved condition applied): the job's current state decides
    answered = current_disposition == "recommended" and row.get("brief_file") and row["disposition"] == "needs_answer"
    if row["disposition"] == "needs_answer" and not answered:
        return PreparationResult("needs_answer", f"the Scout's question must be answered first: {row['question']}")
    if row["disposition"] != "recommended" and not answered:
        return PreparationResult("refused", f"the Scout did not recommend this posting ({row.get('reason', '')})")
    entry = json.loads((Path(search_dir) / row["brief_file"]).read_text(encoding="utf-8"))
    brief = entry["brief"]
    if not brief.get("source") and (entry.get("posting_snapshot") or {}).get("source"):
        # a brief recorded in a targeted recheck (2026-11-30): the saved snapshot's source identifies the job-board
        # posting, so the release-time availability check still applies (the saved file is not changed)
        brief = entry["brief"] = {**brief, "source": entry["posting_snapshot"]["source"]}
    from aiapply.scout.requirements import unresolved_mandatory
    reqs_now = effective_requirements if effective_requirements is not None else brief.get("requirements") or []
    unresolved = unresolved_mandatory(reqs_now, None if effective_requirements is not None
                                      else brief.get("unassessed_requirements"))
    if brief.get("requirements_not_identified"):
        unresolved = unresolved + ["the posting's requirements could not be identified; needs review"]
    if unresolved:  # consistency with the Scout's own assessment (and any recorded corrections)
        return PreparationResult("held", "unresolved hard requirement(s): " + "; ".join(unresolved))
    if brief["profile_version"] != candidate.profile.version:
        return PreparationResult("refused", f"the profile changed after this search (search used {brief['profile_version']}, "
                                            f"current is {candidate.profile.version}); search again with the current evidence")
    posting, problem = _posting_for(entry)
    if posting is None:
        return PreparationResult("refused", problem)
    if store.candidate != candidate.candidate_id:
        store = store.for_candidate(candidate.candidate_id)

    ae = (hooks or {}).get("additional_evidence")
    kind, existing, why = reuse_decision(store, posting_id, candidate.profile.version, text_sha(posting.text),
                                         ae(posting_id, posting.text).sha256 if callable(ae) else None)
    if kind == "reuse":
        return PreparationResult("existing_package", f"opened the saved application ({why}); no request was sent",
                                 package_dir=package_path(existing), existing=existing)
    if kind == "unusable":
        return PreparationResult("refused", why, existing=existing)
    if kind == "changed":
        if not new_version:
            return PreparationResult("changed", why, package_dir=package_path(existing), existing=existing)
        store.supersede(posting_id, existing["run_id"], f"kept as an earlier version: {why}")

    key = (candidate.candidate_id, posting_id)
    with _locks_guard:
        lock = _locks.setdefault(key, threading.Lock())
    if not lock.acquire(blocking=False):
        return PreparationResult("in_progress", "preparation for this posting is already running in this app; "
                                                "no second request was sent")
    try:
        allowance: Allowance = search["allowance"]
        run_id = run_id or new_run_id("prep")
        status, res = store.reserve(posting_id, run_id, reservation_ttl_s)
        if status == "in_progress":
            return PreparationResult("in_progress", f"preparation in progress in run {res['run_id']} (reserved at "
                                                    f"{res['acquired_at']}); no Preparer or judge request was sent")
        if status == "queued":
            return PreparationResult("existing_package", "a package was queued meanwhile", existing=res)
        budget = budget if budget is not None else allowance.budget_for()
        if budget is None:
            store.release(res, "allowance_exhausted")
            return PreparationResult("refused", "the shared $%.2f allowance for this search and package is used up"
                                     % allowance.limit_usd)
        started = now()
        out_dir = Path(search_dir) / f"prep-{safe_name(posting_id)}-{run_id}"
        prior = list(search["trace"]["timeline"])
        events = EventLog(prior, on_event=on_event)
        tool_sets = dict(search["tool_sets"])
        judge_ts_id, judge_ts = tool_set("judge", JUDGE_INSTRUCTIONS, None, REVIEW_SCHEMA)
        tool_sets[judge_ts_id] = judge_ts
        brief_for_model = {k: v for k, v in brief.items() if k != "for"}
        if effective_requirements is not None:
            # Corrections recorded after the assessment: the free-text gap notes are regenerated from the corrected
            # statuses so the Preparer never sees a superseded gap (INC-011).
            brief_for_model["requirements"] = effective_requirements
            from aiapply.scout.requirements import requirement_category
            label = {"required": "required", "preferred": "preferred", "duty": "job duty; prior experience"}
            gaps = [f"{r['requirement']} ({label[requirement_category(r)]}; {r['status']})"
                    for r in effective_requirements if r.get("status") not in ("met", "candidate_confirmed",
                                                                                  "accepted_by_preference")]
            brief_for_model["unresolved_gaps"] = gaps
            brief_for_model["material_gap"] = gaps[0] if gaps else ""
            if any(r.get("corrected") for r in effective_requirements):
                brief_for_model["assessment_note"] = ("Requirement statuses include review corrections made after the "
                                                      "Scout's assessment; its original gap notes are superseded.")
        brief_for_model["for"] = "Application Preparer"
        events.append({"actor": "workflow", "kind": "handoff", "at": now(), "from": "scout", "to": "preparer",
                       "handoff_number": 1, "posting_id": posting_id, "brief": brief_for_model,
                       "selected_by": "candidate", "scout_decision_event": entry.get("decided_at_event"),
                       "note": "The candidate selected this recommendation; the Preparer starts from the Scout's saved brief."})
        events.append({"actor": "database write", "kind": "reservation", "at": now(), "posting_id": posting_id,
                       "result": "acquired", "reservation": res.public()})
        if availability is None and brief.get("source") and sources is not None and posting_id in sources.postings:
            from aiapply.sources.availability import check_availability
            sp = sources.postings[posting_id]
            availability = (lambda: check_availability(sources.client_for(sp.employer), sp))
        elif availability is None and brief.get("source") and availability_client is not None:
            # After a restart the registry is gone: rebuild the posting from the saved snapshot and source block.
            from aiapply.sources.availability import check_availability
            sp = source_posting_from(entry)
            availability = (lambda: check_availability(availability_client, sp))
        clar = ClarificationLedger(asked=dict(json.loads((Path(search_dir) / "scout_session.json").read_text(
            encoding="utf-8")).get("asked", {})))
        # One evidence snapshot for this run: the Preparer, the rule-based baseline, the Judge and the comparison
        # all receive exactly these profile records and saved-answer versions.
        hooks = dict(hooks or {})
        snapshot = None
        if callable(hooks.get("additional_evidence")):
            snapshot = hooks["additional_evidence"](posting_id, posting.text)
            hooks["additional_evidence"] = snapshot
        baseline = None
        if compare:  # generated before the Preparer starts, from the inputs only (never from the agent's work)
            baseline = _baseline_for(out_dir / "baseline", candidate.profile, snapshot, posting, renderer,
                                     as_of or datetime.now(timezone.utc).date().isoformat(), baseline_cache)
            events.append({"actor": "rule-based baseline (no model)", "kind": "baseline", "at": now(),
                           "status": baseline["status"], "reused": baseline.get("reused", False),
                           "baseline_version": baseline["baseline_version"], "model_calls": 0,
                           "inputs": baseline["inputs"], "artifacts": ["baseline/manifest.json"]})
        prep = run_preparer(brief_for_model, provider, budget, out_dir=out_dir / "preparer-1", workflow_run_id=run_id,
                            as_of=as_of or datetime.now(timezone.utc).date().isoformat(), renderer=renderer,
                            model=model, steps=StepCounter(max_steps), events=events, clarifications=clar,
                            session="preparer-1", tool_sets=tool_sets, posting=posting, store=store,
                            availability=availability, reservation=res, reservation_ttl_s=reservation_ttl_s,
                            profile=candidate.profile, hooks=hooks, max_reviews=max_reviews)
        if prep.status != "queued":
            released = store.release(res, prep.status if prep.status != "stopped" else f"stopped: {prep.stop_reason}")
            events.append({"actor": "database write", "kind": "reservation", "at": now(), "posting_id": posting_id,
                           "result": "released" if released else "not ours anymore (left untouched)",
                           "outcome": prep.status, "stop_reason": prep.stop_reason})
        scout_after = None
        if prep.status == "returned_to_scout":
            scout_after = _resume_scout_after_return(Path(search_dir), prep.result, candidate, provider, budget, store,
                                                     sources, events, tool_sets, model, persist=not preserve_search_files)
        if compare and not comparator:  # baseline only: the paid comparison was not requested for this run
            comparison = {"status": "not_run_not_requested", "detail": "the paid comparison was not requested for "
                                                                       "this run; the baseline was generated"}
            _write_json(out_dir / "comparison.json", comparison)
            events.append({"actor": "workflow", "kind": "comparison", "at": now(), "status": comparison["status"],
                           "detail": comparison["detail"], "artifacts": ["comparison.json"]})
        elif compare:
            comparison = _compare(prep, baseline, out_dir, provider, budget, model, posting, candidate.profile,
                                  snapshot, comparison_seed)
            events.append({"actor": "comparison reviewer" if comparison.get("cost") else "workflow",
                           "kind": "comparison", "at": now(), "status": comparison["status"],
                           "preferred": comparison.get("preferred"), "preferences": comparison.get("preferences"),
                           "detail": comparison.get("detail"),
                           "cost": comparison.get("cost"), "artifacts": ["comparison.json"]})
        phase = allowance.record("preparation", budget, provider.mode)
        store.record_spend(run_id, "preparation", provider.mode, phase["known_usd"], phase["uncertain_usd"],
                           phase["requests"])
        new_events = list(events)[len(prior):]
        reqs = {"preparer": sum(1 for e in new_events if e.get("kind") == "tool_call" and e.get("actor") == "preparer model"),
                "judge": sum(1 for e in new_events if e.get("kind") == "review")}
        held = next((e for e in new_events if e.get("kind") == "availability_check" and e.get("result") != "open"), None)
        status = "held" if held and prep.status != "queued" else prep.status
        unresolved = []
        if prep.stop_reason == "review_limit_reached":
            status = "needs_attention"
            last = prep.world.reviews[-1] if prep.world.reviews else None
            if last is not None:
                unresolved = [{"finding_id": x["finding_id"], "document": x["document"],
                               "version": last.reviewed.get(f"{x['document']}_version"), "excerpt": x["excerpt"],
                               "issue_type": x["issue_type"], "evidence_ref": x.get("evidence_ref"),
                               "explanation": x.get("explanation"), "review_id": last.review_id}
                              for x in last.blocking] or [{
                    "review_id": last.review_id,
                    "issue_type": "review_validation_failed" if last.status == "invalid" else last.status,
                    "explanation": ("the reviewer's output failed code validation (" + "; ".join(last.problems)
                                    + "); no valid review cleared these drafts. This is not a finding about the "
                                      "candidate's qualifications.") if last.status == "invalid"
                    else ("; ".join(last.problems) or last.status)}]
        elif prep.status == "clarification_requested":
            status = "needs_answer"
        elif prep.status == "stopped" and status != "held":
            status = {"provider_error": "technical_failure", "usage_unknown": "technical_failure",
                      "budget_config_error": "technical_failure", "budget_exhausted": "stopped_budget",
                      "paid_disabled": "stopped_budget"}.get(prep.stop_reason, "stopped")
        outcome = {"status": status, "stop_reason": prep.stop_reason, "detail": prep.detail,
                   "posting_id": posting_id, "preparer_requests": reqs["preparer"], "judge_requests": reqs["judge"],
                   "requests": budget.requests_sent, "reviews": len(prep.world.reviews), "max_reviews": max_reviews,
                   "judge_calls": prep.world.review_calls,
                   "review_states": [rv.status for rv in prep.world.reviews],
                   "unresolved_claims": unresolved, "drafts_kept": sorted(prep.world.drafts),
                   "held_reason": held.get("reason") if held else None, "scout_after_return": scout_after,
                   "return": prep.result if prep.status == "returned_to_scout" else None}
        _write_json(out_dir / "tool_sets.json", tool_sets)
        trace = _timeline_trace("preparation", run_id=run_id, provider_mode=provider.mode, candidate=candidate,
                                model=model, events=new_events, outcome=outcome, allowance=allowance, budget=budget,
                                extra={"started_at": started, "search_run_id": search["results"]["run_id"],
                                       "search_dir": "..", "first_event": len(prior) + 1,
                                       "preparer_session": {k: prep.trace.get(k) for k in
                                                            ("versions", "renders", "reviews", "terminal")},
                                       "judge_cycles": derive_judge_cycles(new_events), **(context or {})})
        _write_json(out_dir / "trace.json", trace)
        if not preserve_search_files:  # the account workspace keeps a search's files as recorded (ledger holds spend)
            _write_json(Path(search_dir) / "allowance.json", allowance.to_json())
        pkg = out_dir / "preparer-1" / "package"
        return PreparationResult(status, prep.detail, out_dir, pkg if pkg.exists() else None, trace,
                                 preparer_requests=reqs["preparer"], judge_requests=reqs["judge"])
    except BaseException as exc:  # INC-019: a stopped run must not keep the job reserved or vanish without a record
        _record_interruption(locals(), exc, posting_id, candidate, model)
        raise
    finally:
        lock.release()


def _record_interruption(scope: dict[str, Any], exc: BaseException, posting_id: str, candidate: Any,
                         model: str) -> None:
    """Release this run's reservation and write a partial trace with every event recorded so far (drafts, renders and
    reviews stay on disk). Best effort: a failure here never hides the original exception."""
    what = f"{type(exc).__name__}: {str(exc)[:200]}"
    try:
        res, store = scope.get("res"), scope.get("store")
        if res is not None and hasattr(res, "token") and store is not None:
            store.release(res, f"interrupted ({what})")
    except Exception:  # noqa: BLE001
        pass
    try:
        events, out_dir, prior = scope.get("events"), scope.get("out_dir"), scope.get("prior") or []
        if events is None or out_dir is None or not Path(out_dir).exists():
            return
        if (Path(out_dir) / "trace.json").exists():
            return
        budget = scope.get("budget")
        new_events = list(events)[len(prior):]
        outcome = {"status": "interrupted", "stop_reason": "interrupted",
                   "detail": f"the preparation stopped before finishing ({what}); every step recorded before that is "
                             "kept, and nothing was released as an application",
                   "posting_id": posting_id, "requests": getattr(budget, "requests_sent", None),
                   "preparer_requests": sum(1 for e in new_events if e.get("kind") == "tool_call"
                                            and e.get("actor") == "preparer model"),
                   "judge_requests": sum(1 for e in new_events if e.get("kind") == "review"),
                   "review_states": [e.get("status") for e in new_events if e.get("kind") == "review"]}
        new_events.append({"actor": "workflow", "kind": "interrupted", "at": now(), "error": what,
                           "seq": len(events) + 1})
        provider = scope.get("provider")
        trace = _timeline_trace("preparation", run_id=scope.get("run_id") or "", provider_mode=getattr(provider, "mode", "live"),
                                candidate=candidate, model=model, events=new_events, outcome=outcome,
                                allowance=scope.get("allowance"), budget=budget,
                                extra={"started_at": scope.get("started"), "search_dir": "..",
                                       "first_event": len(prior) + 1, "interrupted": what})
        _write_json(Path(out_dir) / "trace.json", trace)
    except Exception:  # noqa: BLE001
        pass


def _baseline_for(out: Path, profile: Any, snapshot: Any, posting: Any, renderer: Any, as_of: str,
                  cache: Path | None) -> dict[str, Any]:
    """The rule-based baseline pair for exactly these inputs: reused when the same profile version, evidence snapshot,
    posting text and baseline rules were already rendered for this account; otherwise generated (zero model calls)."""
    import shutil
    from aiapply.baseline import generate, inputs_key
    from aiapply.preparer.render import ReportLabRenderer
    key = inputs_key(profile.version, snapshot.sha256 if snapshot is not None else "", posting.text)
    cached = cache / key if cache is not None else None
    if cached is not None and (cached / "manifest.json").exists():
        shutil.copytree(cached, out, dirs_exist_ok=True)
        m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        return {**m, "reused": True}
    m = generate(profile, snapshot, posting, renderer or ReportLabRenderer(), out, as_of)
    if cached is not None and m["status"] == "completed":
        shutil.copytree(out, cached, dirs_exist_ok=True)
    return {**m, "reused": False}


def _compare(prep: Any, baseline: dict[str, Any] | None, out_dir: Path, provider: ModelProvider, budget: Budget,
             model: str, posting: Any, profile: Any, snapshot: Any, seed: int | None,
             as_of: Any = None) -> dict[str, Any]:
    """At most one blinded comparison request, only when both final pairs exist. Recorded in comparison.json."""
    from aiapply import comparison
    agentic = None
    versions: dict[str, Any] = {}
    manifest = out_dir / "preparer-1" / "package" / "manifest.json"
    if prep.status == "queued" and manifest.exists():
        m = json.loads(manifest.read_text(encoding="utf-8"))
        rv, lv = m["documents"]["resume"]["version"], m["documents"]["cover_letter"]["version"]
        agentic = {"resume": prep.world.drafts[rv].content, "cover_letter": prep.world.drafts[lv].content}
        versions["agentic"] = {"resume": rv, "cover_letter": lv,
                               "resume_hash": m["documents"]["resume"]["content_hash"],
                               "cover_letter_hash": m["documents"]["cover_letter"]["content_hash"]}
    base = None
    if baseline is not None and baseline.get("status") == "completed":
        bdir = out_dir / "baseline"
        base = {d: json.loads((bdir / f"{d}.json").read_text(encoding="utf-8")) for d in ("resume", "cover_letter")}
        versions["baseline"] = {"baseline_version": baseline["baseline_version"],
                                "resume_hash": baseline["documents"]["resume"]["content_hash"],
                                "cover_letter_hash": baseline["documents"]["cover_letter"]["content_hash"]}
    record = comparison.run(provider=provider, budget=budget, model=model, posting=posting, profile=profile,
                            snapshot=snapshot, agentic=agentic, baseline=base, versions=versions, seed=seed,
                            as_of=as_of or getattr(getattr(prep, "world", None), "as_of", None))
    if agentic is None:
        record["agentic_outcome"] = prep.status
    _write_json(out_dir / "comparison.json", record)
    return record


def _resume_scout_after_return(search_dir: Path, ret: dict[str, Any], candidate: Any, provider: ModelProvider,
                               budget: Budget, store: Any, sources: Any, events: EventLog,
                               tool_sets: dict[str, Any], model: str, persist: bool = True) -> dict[str, Any] | None:
    """The Preparer returned the posting: the Scout's saved session receives the reason and chooses again.

    Saved posting snapshots are made available, so the Scout can inspect a job-board posting it read earlier even
    though the board is not fetched again (INC-011). With ``persist=False`` (the account workspace), the search's
    own results.json is left as recorded; the outcome lives in the preparation trace."""
    saved = json.loads((search_dir / "scout_session.json").read_text(encoding="utf-8"))
    scenario = saved["scenario"]
    world = build_world(scenario, saved["scenario"].get("run_id", "search"), sources, candidate.profile)
    world.run_id = json.loads((search_dir / "results.json").read_text(encoding="utf-8"))["run_id"]
    world.read_postings = set(saved["read_postings"])
    world.dispositions = saved["dispositions"]
    world.posting_snapshots = saved["posting_snapshots"]
    for pid, snap in saved["posting_snapshots"].items():
        if pid not in world.postings and snap.get("text"):
            world.postings[pid] = Posting(pid, snap.get("title", ""), snap.get("employer", ""), snap.get("location") or "",
                                          snap.get("employment_type") or "", snap.get("posted_date") or "",
                                          snap.get("source_label") or "job board", snap["text"])
    world.prior_snapshots = dict(saved["posting_snapshots"])
    world.clarifications = ClarificationLedger(asked=dict(saved.get("asked", {})))
    world.returned.add(ret["posting_id"])
    session = ScoutSession(world, saved["input_items"], {"steps": [], "seeded_observations": []},
                           pending_terminal=saved["pending_terminal"], last_seen_event=saved.get("last_seen_event"))
    if store is not None:
        store.set_state(ret["posting_id"], "returned_by_preparer", ret["reason"], world.run_id,
                        {"gap_requirement": ret["gap_requirement"]})
    events.append({"actor": "workflow", "kind": "return", "at": now(), "from": "preparer", "to": "scout", "return": ret})
    observation = ("RETURNED BY PREPARER. This is a workflow event; you did not choose it. The Application Preparer "
                   f"returned posting {ret['posting_id']} with this reason: {json.dumps(ret, ensure_ascii=False)}\n"
                   "Choose your next action.")
    scout = run_scout(scenario, provider, budget, model=model, steps=StepCounter(8), events=events, session=session,
                      incoming_observation=observation, session_label="scout-1", tool_sets=tool_sets, sources=sources,
                      store=store, max_steps=8, max_output_tokens=DISCOVERY_MAX_OUTPUT_TOKENS)
    new = world.dispositions.get(ret["posting_id"], {})
    if persist:
        results = json.loads((search_dir / "results.json").read_text(encoding="utf-8"))
        for r in results["results"]:
            if r["posting_id"] == ret["posting_id"]:
                r["returned_by_preparer"] = ret["reason"]
                if new.get("disposition") == "skipped":
                    r.update(disposition="skipped", reason=new["skip"]["reason"])
        _write_json(search_dir / "results.json", results)
    return {"status": scout.status, "stop_reason": scout.stop_reason,
            "new_disposition": new.get("disposition"), "detail": scout.detail}


def source_posting_from(entry: dict[str, Any]):
    """A SourcePosting rebuilt from a saved brief and posting snapshot (for the release-time availability check)."""
    from aiapply.sources.adapters import SourcePosting
    src, snap = entry["brief"]["source"], entry.get("posting_snapshot") or {}
    return SourcePosting(provider=src["provider"], board=src["board"], source_posting_id=src["source_posting_id"],
                         employer=src["employer"], title=snap.get("title", ""), location=snap.get("location") or "",
                         description=snap.get("text", ""), posting_url=src["posting_url"],
                         application_url=src["application_url"], retrieved_at=src["retrieved_at"],
                         simulated=src.get("retrieval", "").startswith("SIMULATED"))


# --- small helpers for the UI ---------------------------------------------------------------------

def latest_preparation(search_dir: Path, posting_id: str) -> Path | None:
    preps = sorted(Path(search_dir).glob(f"prep-{safe_name(posting_id)}-*/trace.json"))
    return preps[-1].parent if preps else None


def combined_timeline(search_dir: Path, prep_dir: Path | None) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Search events followed by the selected posting's preparation events, with their tool sets."""
    search = load_search(search_dir)
    events, sets = list(search["trace"]["timeline"]), dict(search["tool_sets"])
    if prep_dir is not None and (prep_dir / "trace.json").exists():
        events += json.loads((prep_dir / "trace.json").read_text(encoding="utf-8"))["timeline"]
        sets.update(json.loads((prep_dir / "tool_sets.json").read_text(encoding="utf-8")))
    return events, sets


def package_path(entry: dict[str, Any] | None) -> Path | None:
    if not entry:
        return None
    if entry.get("package_path"):
        return Path(entry["package_path"])
    p = Path(entry["package_dir"])
    return p if p.is_absolute() else REPO_ROOT / p


def run_dir_of(entry: dict[str, Any]) -> Path:
    """prep-<posting>-<run>/preparer-1/package -> prep-<posting>-<run>"""
    return package_path(entry).parent.parent


@dataclass
class PurgeResult:
    status: str  # purged | stale | active | refused
    detail: str
    removed: list[str] = field(default_factory=list)


def purge_plan(store: Any, posting_id: str) -> dict[str, Any] | None:
    """What a purge of this candidate's current package for the posting would remove (shown before confirming)."""
    entry = store.queue_entry(posting_id)
    if entry is None:
        return None
    run_dir = run_dir_of(entry)
    files = sorted(str(p.relative_to(run_dir)).replace("\\", "/") for p in run_dir.rglob("*") if p.is_file()) \
        if run_dir.exists() else []
    job = store.job(posting_id) or {}
    return {"candidate": store.candidate, "posting_id": posting_id, "title": job.get("title"), "employer": job.get("employer"),
            "run_id": entry["run_id"], "manifest_sha256": entry["manifest_sha256"], "queued_at": entry["queued_at"],
            "run_dir": str(run_dir), "files": files, "state": job.get("state")}


def purge_run(store: Any, posting_id: str, run_id: str, manifest_sha256: str, allowed_root: Path) -> PurgeResult:
    """Delete one completed run's generated files and its active reuse entry. Makes no model call.

    Kept: the search, other runs and candidates, tracked evidence, job events, human states such as
    applied_confirmed, and the spending record (no refund). ``allowed_root`` is the workspace or session
    sandbox; nothing outside it is ever deleted."""
    entry = store.queue_entry(posting_id)
    if entry is None or entry["run_id"] != run_id:
        return PurgeResult("stale", "that run is no longer this job's current application (a newer version may exist "
                                    "or it was already purged); nothing was removed")
    run_dir = run_dir_of(entry).resolve()
    root = Path(allowed_root).resolve()
    evidence = (REPO_ROOT / "evidence").resolve()
    if root not in run_dir.parents or evidence == run_dir or evidence in run_dir.parents:
        return PurgeResult("refused", "this run is not inside the session's own workspace; nothing was removed")
    status, info = store.purge(posting_id, run_id, manifest_sha256)
    if status == "active":
        return PurgeResult("active", "a preparation for this job is running; wait for it to finish")
    if status == "stale":
        return PurgeResult("stale", "the application changed since this page was loaded (a newer version exists); "
                                    "nothing was removed. Reload to see the current version.")
    removed = [str(p) for p in run_dir.rglob("*") if p.is_file()] if run_dir.exists() else []
    shutil.rmtree(run_dir, ignore_errors=True)
    return PurgeResult("purged", f"removed run {run_id} ({len(removed)} files) and its reuse entry", removed)


# --- finalizing reviewed documents saved by an earlier attempt (INC-018) ------------------------------------------

_REPLAYED = ("read_posting", "record_evidence_plan", "save_resume_draft", "save_cover_letter_draft")
_finalize_locks: dict[str, threading.Lock] = {}


@dataclass
class FinalizeResult:
    status: str  # finalized | already_saved | refused | in_progress
    detail: str
    package_dir: Path | None = None
    verification: dict[str, Any] = field(default_factory=dict)
    availability: dict[str, Any] | None = None


def finalizable(run_dir: Path) -> dict[str, Any] | None:
    """The clear review an ended preparation attempt left unsaved, from its trace (None when there is none). Reads
    saved files only; makes no request."""
    tf = Path(run_dir) / "trace.json"
    if not tf.exists():
        return None
    tl = json.loads(tf.read_text(encoding="utf-8")).get("timeline") or []
    if not any(e.get("kind") in ("terminal", "stop") and e.get("actor") == "preparer" for e in tl):
        return None  # the attempt has not ended
    if any(e.get("kind") == "observation" and e.get("tool") == "queue_for_review" and e.get("ok") for e in tl):
        return None  # it saved its own package
    clear = [e for e in tl if e.get("kind") == "review" and e.get("status") == "clear"]
    return clear[-1] if clear else None


def finalize_from_saved(run_dir: Path, search_dir: Path, candidate: Any, store: Any, *, availability: Any,
                        renderer: Any = None, on_event: Callable[[dict], None] | None = None) -> FinalizeResult:
    """Save the reviewed documents of an ended preparation attempt through the normal release path, without any
    model call: the attempt's recorded deterministic steps (posting read, evidence plans, draft saves) are replayed
    and must reproduce the recorded content hashes; the original PDFs must match a fresh render of those drafts; the
    recorded CLEAR review must cover exactly those versions, posting text, profile version, Judge instructions and
    saved-answer snapshot. Then ``queue_for_review`` runs with every release check (renders, page limits, evidence
    plan and citations, review, availability, one package per job). The failed attempt's files and trace are not
    changed; this writes ``finalize-<n>/`` and ``finalization-<n>.json`` beside them. Idempotent: an existing package
    for the job is returned, never duplicated."""
    from aiapply.additional_evidence import Snapshot
    from aiapply.judge import Review, sha
    from aiapply.preparer.render import ReportLabRenderer, measure_pdf, scrub
    from aiapply.preparer.tools import PreparerWorld, RenderRecord, PAGE_LIMITS

    run_dir = Path(run_dir)
    trace = json.loads((run_dir / "trace.json").read_text(encoding="utf-8"))
    tl = trace["timeline"]
    run_id = trace.get("workflow_run_id") or run_dir.name.rsplit("-prep-", 1)[-1]
    handoff = next((e for e in tl if e.get("kind") == "handoff" and e.get("to") == "preparer"), None)
    if handoff is None:
        return FinalizeResult("refused", "this run has no preparation handoff")
    posting_id = handoff["posting_id"]
    if store.candidate != candidate.candidate_id:
        store = store.for_candidate(candidate.candidate_id)
    lock = _finalize_locks.setdefault(f"{store.candidate}:{posting_id}", threading.Lock())
    if not lock.acquire(blocking=False):
        return FinalizeResult("in_progress", "saving these documents is already in progress; nothing else was started")
    try:
        existing = store.queue_entry(posting_id)
        if existing:
            return FinalizeResult("already_saved", f"this job already has a saved application (run {existing['run_id']}); "
                                                   "no second package was made", Path(existing["package_path"]))
        review_ev = finalizable(run_dir)
        if review_ev is None:
            return FinalizeResult("refused", "this attempt has no passed review of unsaved documents to save "
                                             "(it is still running, saved its own package, or no review passed)")
        key = review_ev["reviewed"]
        rv, lv = key["resume_version"], key["cover_letter_version"]
        checks: dict[str, Any] = {"review_id": review_ev["review_id"], "resume_version": rv, "cover_letter_version": lv}
        brief = handoff["brief"]
        if brief.get("profile_version") != candidate.profile.version:
            return FinalizeResult("refused", f"the profile changed since this attempt (attempt used "
                                             f"{brief.get('profile_version')}, current is {candidate.profile.version})")
        search = load_search(search_dir)
        row = next((r for r in search["results"]["results"] if r["posting_id"] == posting_id), None)
        if row is None or not row.get("brief_file"):
            return FinalizeResult("refused", "the search that recommended this job no longer has its saved brief")
        entry = json.loads((Path(search_dir) / row["brief_file"]).read_text(encoding="utf-8"))
        posting, problem = _posting_for(entry)
        if posting is None:
            return FinalizeResult("refused", problem)
        if sha(posting.text) != key["posting_text_sha256"]:
            return FinalizeResult("refused", "the saved posting text differs from the text the Judge reviewed")
        session = review_ev.get("session") or "preparer-1"
        orig = run_dir / session
        snap = None
        if (orig / "additional_evidence.json").exists():
            snap = Snapshot.from_json(json.loads((orig / "additional_evidence.json").read_text(encoding="utf-8")))
        if (snap.sha256 if snap is not None else None) != key.get("additional_evidence_sha256"):
            return FinalizeResult("refused", "the saved-answer snapshot differs from the one the Judge reviewed")
        n = 1
        while (run_dir / f"finalize-{n}").exists():
            n += 1
        out_dir = run_dir / f"finalize-{n}"
        events: list[dict[str, Any]] = []

        def emit(e: dict[str, Any]) -> None:
            ev = {**e, "agent": "finalization", "session": f"finalize-{n}", "at": now()}
            events.append(ev)
            if on_event is not None:
                on_event(ev)
        world = PreparerWorld(profile=candidate.profile, posting=posting, brief=brief,
                              renderer=renderer or ReportLabRenderer(), out_dir=out_dir,
                              as_of=trace.get("started_at", now())[:10],
                              run_label="SCRIPTED" if "SCRIPTED" in str(trace.get("mode", "")).upper() else "LIVE",
                              workflow_run_id=run_id)
        world.artifact_prefix = f"finalize-{n}"
        world.source = brief.get("source")
        world.store = store
        world.require_plan = any(e.get("tool") == "record_evidence_plan" for e in tl)
        world.additional_evidence = snap
        world.emit = emit
        # 1. replay the attempt's deterministic steps in order; each must reproduce its recorded outcome
        obs_by_step = {(e.get("session"), e.get("agent_step")): e for e in tl
                       if e.get("kind") == "observation" and e.get("agent") == "preparer"}
        replayed = []
        for c in [e for e in tl if e.get("kind") == "tool_call" and e.get("actor") == "preparer model"
                  and e.get("session") == session and e.get("tool") in _REPLAYED]:
            rec = obs_by_step.get((session, c.get("agent_step")))
            res = world.execute(c["tool"], json.dumps(c.get("arguments") or {}))
            if rec is not None and bool(rec.get("ok")) != res.ok:
                return FinalizeResult("refused", f"replaying step {c.get('agent_step')} ({c['tool']}) did not reproduce "
                                                 "its recorded outcome; nothing was saved", verification=checks)
            if c["tool"].startswith("save_") and rec is not None and rec.get("ok"):
                if (res.output.get("saved"), res.output.get("content_hash")) != (rec["result"].get("saved"),
                                                                                rec["result"].get("content_hash")):
                    return FinalizeResult("refused", f"replaying {c['tool']} gave {res.output.get('saved')} "
                                                     f"{res.output.get('content_hash')}, not the recorded "
                                                     f"{rec['result'].get('saved')} {rec['result'].get('content_hash')}",
                                          verification=checks)
            replayed.append(f"{c.get('agent_step')}:{c['tool']}")
        if not world.posting_read:
            world.execute("read_posting", json.dumps({"posting_id": posting.posting_id}))
        checks["replayed_steps"] = replayed
        # 2. the saved draft files are the replayed versions; the reviewed hashes match
        for v, hkey in ((rv, "resume_hash"), (lv, "cover_letter_hash")):
            d = world.drafts.get(v)
            saved = json.loads((orig / "drafts" / f"{v}.json").read_text(encoding="utf-8"))
            if d is None or d.content_hash != key[hkey] or saved["content_hash"] != key[hkey] or saved["content"] != d.content:
                return FinalizeResult("refused", f"{v}: the saved draft does not match the reviewed version "
                                                 f"(reviewed {key[hkey]})", verification=checks)
        checks["drafts_match_review"] = True
        # 3. the original PDFs are renders of exactly these drafts (fresh render, same page texts and count)
        renders = {}
        context = {"contact": candidate.profile.contact, "as_of": world.as_of,
                   "posting": {"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer}}
        for v in (rv, lv):
            d = world.drafts[v]
            pdf = orig / "renders" / f"{v}.pdf"
            if not pdf.exists():
                return FinalizeResult("refused", f"{v}: the rendered PDF is missing", verification=checks)
            pages, texts = measure_pdf(pdf.read_bytes())
            fresh = world.renderer.render(d.document, d.content, context)
            if pages != fresh.pages or [t.strip() for t in texts] != [t.strip() for t in fresh.page_texts]:
                return FinalizeResult("refused", f"{v}: the saved PDF is not a render of the reviewed draft",
                                      verification=checks)
            lo, hi = PAGE_LIMITS[d.document]
            world.renders[v] = RenderRecord(v, d.content_hash, True, pages, lo <= pages <= hi, None, pdf,
                                            [scrub(t, candidate.profile.contact) for t in texts])
            renders[v] = {"pages": pages, "pdf_sha256": hashlib.sha256(pdf.read_bytes()).hexdigest()}
        checks["pdfs_match_drafts"] = renders
        # 4. the recorded review, as recorded (the release check compares it with the current review key)
        world.reviews.append(Review(review_ev["review_id"], review_ev["status"], key, review_ev.get("findings") or [],
                                    review_ev.get("validation_errors") or review_ev.get("problems") or [],
                                    review_ev.get("summary") or "",
                                    review_ev.get("judge") or {"api_reported_model": (review_ev.get("cost") or {}).get(
                                        "api_reported_model")}))
        status, res_ = store.reserve(posting_id, run_id)
        if status == "in_progress":
            return FinalizeResult("in_progress", f"another preparation of this job is running ({res_['run_id']}); "
                                                 "nothing was saved", verification=checks)
        if status == "queued":
            return FinalizeResult("already_saved", "this job already has a saved application; no second package was "
                                                   "made", Path(res_["package_path"]), verification=checks)
        world.reservation = res_
        world.availability = availability
        note = next((e.get("arguments", {}).get("note") for e in reversed(tl) if e.get("kind") == "tool_call"
                     and e.get("tool") == "queue_for_review"), None) or "Reviewed documents saved by finalization."
        out = world.execute("queue_for_review", json.dumps({"resume_version": rv, "cover_letter_version": lv,
                                                            "note": note}))
        avail = next((e for e in events if e.get("kind") == "availability_check"), None)
        if not out.ok:
            store.release(res_, "finalization refused")
            record = {"status": "refused", "problems": out.output.get("problems") or [out.output.get("error")]}
        else:
            record = {"status": "finalized", "package_dir": world.rel("package")}
        _write_json(run_dir / f"finalization-{n}.json", {
            "kind": "finalization", "mechanism": "reviewed documents saved without a model call",
            "at": now(), "run_id": run_id, "posting_id": posting_id, "model_calls": 0, "spend_usd": 0,
            "original_outcome": (trace.get("outcome") or {}).get("status"),
            "verification": checks, "events": events, **record})
        if not out.ok:
            return FinalizeResult("refused", "; ".join(record["problems"]), verification=checks,
                                  availability=avail)
        return FinalizeResult("finalized", "the reviewed documents were saved", world.package_dir, checks, avail)
    finally:
        lock.release()
