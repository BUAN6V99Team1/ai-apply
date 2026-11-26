"""Scout → Preparer workflow: the handoff entry point is ``run_workflow``.

One workflow run ID, one shared budget ledger, and one shared step counter cover
both agents. Each agent keeps its own conversation (role and decision history).
``run_workflow`` makes no choices for either agent; it only routes terminal
results:

* The Scout produces a valid ``handoff`` brief. The Preparer starts with that
  brief and its source references.
* The Preparer returns the posting with a reason. That return is appended to
  the *Scout's* session as a new observation, the Scout's model chooses its next
  action, and the Scout's in-run history records the handoff and the return.
* Any other terminal result (clarification, rejection, queue) or a stop
  (steps, budget, provider error) ends the workflow with that actual outcome.

Handoffs are capped at ``max_handoffs``, and total model steps at
``max_total_steps``, so one posting cannot bounce indefinitely.

CLI:
    python -m aiapply.workflow --scenario strong-fit-0388 --scripted tests/workflow_scripts/strong_fit_e2e.json
    python -m aiapply.workflow --scenario strong-fit-0388 --live --max-usd 0.15
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.agentcore import ClarificationLedger, StepCounter, now, tool_set
from aiapply.evidence import REPO_ROOT
from aiapply.judge import ENTRY_POINT as JUDGE_ENTRY_POINT
from aiapply.judge import JUDGE_INSTRUCTIONS, REVIEW_SCHEMA
from aiapply.liveguard import existing_live_traces
from aiapply.preparer.agent import DECISION_POINT as PREPARER_DECISION_POINT
from aiapply.preparer.agent import SeededDraft, run_preparer
from aiapply.preparer.render import Renderer
from aiapply.scout.agent import DECISION_POINT as SCOUT_DECISION_POINT
from aiapply.scout.agent import DEFAULT_MODEL, SCENARIO_DIR, load_scenario, new_run_id, run_scout
from aiapply.scout.budget import Budget, BudgetError, rates_for
from aiapply.scout.provider import ModelProvider, OpenAIResponsesProvider, ProviderError, ScriptedProvider

HANDOFF_ENTRY_POINT = "aiapply/workflow.py::run_workflow"
DEFAULT_MAX_TOTAL_STEPS = 32
DEFAULT_MAX_HANDOFFS = 2
LIVE_WORKFLOW_CAP_USD = 0.15


@dataclass
class WorkflowRun:
    run_id: str
    mode: str
    status: str
    agent: str  # which agent produced the final outcome
    stop_reason: str
    detail: str
    result: dict[str, Any] | None
    handoffs: int
    returns: int
    trace: dict[str, Any]
    out_dir: Path


def _code_commit() -> str | None:
    try:
        import subprocess
        out = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5)
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True, timeout=5)
        return out.stdout.strip() + ("+uncommitted-changes" if dirty.stdout.strip() else "") if out.returncode == 0 else None
    except Exception:
        return None


def _input_snapshot(scenario: dict[str, Any], posting_ids: set[str]) -> dict[str, Any]:
    """Versioned references sufficient to reconstruct the synthetic case (no prompts, no contact data)."""
    from aiapply.evidence import DEFAULT_PROFILE_PATH, load_profile
    from aiapply.judge import sha
    from aiapply.postings import DEFAULT_JOBS_DIR, load_posting

    scen_path = SCENARIO_DIR / f"{scenario['scenario_id']}.json"
    return {
        "profile": {"path": DEFAULT_PROFILE_PATH.relative_to(REPO_ROOT).as_posix(), "version": load_profile().version},
        "postings": {pid: {"path": (DEFAULT_JOBS_DIR / f"{pid}.md").relative_to(REPO_ROOT).as_posix(),
                           "text_sha256": sha(load_posting(pid).text)} for pid in sorted(posting_ids)},
        "scenario": {"path": scen_path.relative_to(REPO_ROOT).as_posix(),
                     "sha256": sha(scen_path.read_text(encoding="utf-8")) if scen_path.exists() else None},
        "code_commit": _code_commit(),
    }


def _sha(text: str) -> str:
    from aiapply.judge import sha
    return sha(text)


def _availability_for(brief: dict[str, Any], sources: Any):
    """Release-time availability check for a job-board posting (None for saved synthetic postings)."""
    if not brief.get("source") or sources is None:
        return None
    from aiapply.sources.availability import check_availability
    sp = sources.postings[brief["posting_id"]]
    client = sources.client_for(sp.employer)
    return lambda: check_availability(client, sp)


def derive_judge_cycles(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Link each judge review to the Preparer's next action, the changed text, and the recheck (derived, not model output)."""
    cycles = []
    for i, e in enumerate(events):
        if e.get("kind") != "review" or not e.get("findings"):
            continue
        later = events[i + 1:]
        same = [x for x in later if x.get("session") == e["session"]]
        nxt = next((x for x in same if x.get("kind") == "tool_call"), None)
        recheck = next((x for x in same if x.get("kind") == "review"), None)
        upto = recheck["seq"] if recheck else 10 ** 9
        revisions = [{"seq": x["seq"], "version": x["result"].get("saved"),
                      "changes_from_previous": x["result"].get("changes_from_previous"), "artifacts": x.get("artifacts")}
                     for x in same if x.get("kind") == "observation" and x.get("ok")
                     and x.get("tool") in ("save_resume_draft", "save_cover_letter_draft") and x["seq"] < upto]
        queued = next((x for x in same if x.get("kind") == "observation" and x.get("tool") == "queue_for_review" and x.get("ok")), None)
        cycles.append({
            "derived": "computed from the timeline by aiapply/workflow.py::derive_judge_cycles; not a model output",
            "review": {"seq": e["seq"], "review_id": e["review_id"], "status": e["status"], "selected_by": e["selected_by"],
                       "reviewed": {k: e["reviewed"][k] for k in ("resume_version", "cover_letter_version")}},
            "findings": [{k: f.get(k) for k in ("finding_id", "document", "version", "location", "excerpt", "issue_type",
                                                 "severity", "evidence_ref", "source_quote", "explanation")}
                         for f in e["findings"]],
            "preparer_next_action": None if nxt is None else {"seq": nxt["seq"], "tool": nxt["tool"], "why": nxt.get("why"),
                                                               "selected_by": nxt.get("selected_by")},
            "revisions_before_recheck": revisions,
            "recheck": None if recheck is None else {"seq": recheck["seq"], "review_id": recheck["review_id"],
                                                     "status": recheck["status"],
                                                     "reviewed": {k: recheck["reviewed"][k] for k in ("resume_version", "cover_letter_version")}},
            "queued": None if queued is None else {"seq": queued["seq"],
                                                   "resume_version": queued["result"]["package"]["documents"]["resume"]["version"],
                                                   "cover_letter_version": queued["result"]["package"]["documents"]["cover_letter"]["version"]},
        })
    return cycles


def run_workflow(
    scenario: dict[str, Any],
    provider: ModelProvider,
    budget: Budget,
    *,
    out_dir: Path | None = None,
    renderer: Renderer | None = None,
    model: str = DEFAULT_MODEL,
    max_total_steps: int = DEFAULT_MAX_TOTAL_STEPS,
    max_handoffs: int = DEFAULT_MAX_HANDOFFS,
    preparer_seeded_drafts: list[SeededDraft] | None = None,
    sources: Any = None,
    store: Any = None,
    allow_network: bool = False,
    reservation_ttl_s: float = 900.0,
) -> WorkflowRun:
    """Route terminal results between the agents. Scenarios with ``"start": "preparer"`` begin from a SEEDED
    handoff brief (and optional seeded drafts) instead of a Scout search."""
    run_id = new_run_id("wf")
    started_at = now()
    label = "LIVE" if provider.mode == "live" else "SCRIPTED"
    out_dir = Path(out_dir) if out_dir else REPO_ROOT / "runs" / "workflow" / provider.mode / f"{label}-{scenario['scenario_id']}-{run_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = StepCounter(max_total_steps)
    clarifications = ClarificationLedger(asked={pid: 1 for pid in scenario.get("clarifications_already_asked", [])})
    events: list[dict[str, Any]] = []
    tool_sets: dict[str, Any] = {}
    judge_ts_id, judge_ts = tool_set("judge", JUDGE_INSTRUCTIONS, None, REVIEW_SCHEMA)
    tool_sets[judge_ts_id] = judge_ts
    preparer_traces: list[dict[str, Any]] = []
    handoffs = returns = 0
    posting_ids: set[str] = set()
    source_postings: dict[str, Any] = {}
    if sources is None and scenario.get("source_employers"):
        from aiapply.sources.registry import build_registry
        sources = build_registry(scenario["source_employers"], allow_network=allow_network)
    scout = None
    final: tuple[str, str, str, str, dict | None]

    if scenario.get("start") == "preparer":
        brief = scenario["seeded_brief"]
        seeded = [SeededDraft(d["document"], d["content"], label=d.get("label", "TEST-SUPPLIED (scenario)"),
                              model_label=d.get("model_label", "TEST-SUPPLIED starting draft"),
                              trace_note=d.get("trace_note", "")) for d in scenario.get("seeded_drafts", [])]
        events.append({"actor": "scenario (seeded)", "kind": "seeded_brief", "at": now(), "brief": brief,
                       "note": "SEEDED: the Scout did not run in this scenario; this handoff brief is test-supplied."})
        posting_ids.add(brief["posting_id"])
        prep = run_preparer(brief, provider, budget, out_dir=out_dir / "preparer-1", workflow_run_id=run_id,
                            as_of=scenario["as_of"], renderer=renderer, model=model, steps=steps, events=events,
                            seeded_drafts=seeded, clarifications=clarifications, session="preparer-1", tool_sets=tool_sets)
        preparer_traces.append(prep.trace)
        detail = prep.detail + (" (the Scout is not part of this scenario)" if prep.status == "returned_to_scout" else "")
        final = (prep.status, "preparer", prep.stop_reason, detail, prep.result)
    else:
        scout = run_scout(scenario, provider, budget, model=model, steps=steps, events=events, run_id=run_id,
                          clarifications=clarifications, session_label="scout-1", tool_sets=tool_sets,
                          sources=sources, store=store, reservation_ttl_s=reservation_ttl_s)
        while True:
            if scout.status != "handoff":
                final = (scout.status, "scout", scout.stop_reason, scout.detail, scout.result)
                break
            if handoffs >= max_handoffs:
                if store is not None and scout.session.world.reservation is not None:
                    store.release(scout.session.world.reservation, "max_handoffs")
                events.append({"actor": "workflow", "kind": "stop", "at": now(), "stop_reason": "max_handoffs",
                               "detail": f"handoff limit of {max_handoffs} reached; Preparer not started"})
                final = ("stopped", "workflow", "max_handoffs", f"handoff limit of {max_handoffs} reached", scout.result)
                break
            brief = scout.result
            handoffs += 1
            posting_obj = scout.session.world.postings[brief["posting_id"]]
            if brief.get("source"):
                source_postings[brief["posting_id"]] = {"source": brief["source"], "text_sha256": _sha(posting_obj.text)}
            else:
                posting_ids.add(brief["posting_id"])
            scout.session.world.history.setdefault(brief["posting_id"], []).append(
                {"date": scenario["as_of"], "action": "handoff", "note": f"handed off in this workflow run ({run_id})"})
            events.append({"actor": "workflow", "kind": "handoff", "at": now(), "from": "scout", "to": "preparer",
                           "handoff_number": handoffs, "posting_id": brief["posting_id"], "brief": brief})
            session = f"preparer-{handoffs}"
            prep = run_preparer(brief, provider, budget, out_dir=out_dir / session, workflow_run_id=run_id,
                                as_of=scenario["as_of"], renderer=renderer, model=model, steps=steps, events=events,
                                seeded_drafts=preparer_seeded_drafts if handoffs == 1 else None,
                                clarifications=clarifications, session=session, tool_sets=tool_sets,
                                posting=posting_obj, store=store,
                                availability=_availability_for(brief, sources),
                                reservation=scout.session.world.reservation, reservation_ttl_s=reservation_ttl_s)
            res = scout.session.world.reservation
            scout.session.world.reservation = None
            if store is not None and res is not None and prep.status != "queued":
                released = store.release(res, prep.status if prep.status != "stopped" else f"stopped: {prep.stop_reason}")
                events.append({"actor": "database write", "kind": "reservation", "at": now(), "posting_id": res.identity,
                               "result": "released" if released else "not ours anymore (left untouched)",
                               "outcome": prep.status, "stop_reason": prep.stop_reason})
            preparer_traces.append(prep.trace)
            if prep.status != "returned_to_scout":
                final = (prep.status, "preparer", prep.stop_reason, prep.detail, prep.result)
                break

            returns += 1
            ret = prep.result
            scout.session.world.history[brief["posting_id"]].append(
                {"date": scenario["as_of"], "action": "returned_by_preparer", "note": ret["reason"],
                 "gap_requirement": ret["gap_requirement"]})
            events.append({"actor": "workflow", "kind": "return", "at": now(), "from": "preparer", "to": "scout", "return": ret})
            if store is not None:
                store.set_state(ret["posting_id"], "returned_by_preparer", ret["reason"], run_id,
                                {"gap_requirement": ret["gap_requirement"]})
            observation = ("RETURNED BY PREPARER. This is a workflow event; you did not choose it. The Application Preparer "
                           f"returned posting {ret['posting_id']} with this reason: {json.dumps(ret, ensure_ascii=False)}\n"
                           "Choose your next action.")
            scout = run_scout(scenario, provider, budget, model=model, steps=steps, events=events,
                              session=scout.session, incoming_observation=observation, session_label="scout-1",
                              tool_sets=tool_sets, sources=sources, store=store)

    status, agent, stop_reason, detail, result = final
    for seq, e in enumerate(events, 1):
        e["seq"] = seq
    (out_dir / "tool_sets.json").write_text(json.dumps(tool_sets, indent=2, ensure_ascii=False) + "\n",
                                             encoding="utf-8", newline="\n")
    trace = {
        "trace_format": "aiapply-workflow-trace-v2",
        "mode": "LIVE model run" if provider.mode == "live"
        else "SCRIPTED offline test double: model and judge outputs were written by a test, not chosen by a model "
             "(tools, code checks, renderer, and page counts are real)",
        "workflow_run_id": run_id,
        "scenario": scenario["scenario_id"],
        "started_at": started_at,
        "requested_model": model,
        "decision_points": {"scout": SCOUT_DECISION_POINT, "preparer": PREPARER_DECISION_POINT},
        "judge_entry_point": JUDGE_ENTRY_POINT,
        "handoff_entry_point": HANDOFF_ENTRY_POINT,
        "limits": {"max_total_steps": max_total_steps, "max_handoffs": max_handoffs, "budget_usd": budget.limit_usd},
        "outcome": {"status": status, "final_agent": agent, "stop_reason": stop_reason, "detail": detail,
                    "handoffs": handoffs, "returns": returns, "model_steps_used": steps.used},
        "result": result,
        "replay": {
            "artifact_paths": "relative to the directory containing this trace.json (works under runs/ or evidence/)",
            "tool_sets_file": "tool_sets.json",
            "event_kinds": {"model_input": "exact text a model received at session start or as an incoming workflow message",
                            "tool_call": "selection by a model (selected_by LIVE model) or a test script (SCRIPTED)",
                            "observation": "deterministic tool result returned to the selecting agent",
                            "review": "independent judge output plus code validation (code_validation)",
                            "seeded_brief/seeded_draft": "test-supplied inputs", "handoff/return/stop/terminal": "workflow events"},
            "preceding_event": "seq of the latest model_input or observation the selecting agent had seen",
        },
        "tool_sets": {k: {kk: v[kk] for kk in ("agent", "tool_names", "sha256")} for k, v in tool_sets.items()},
        "input_snapshot": {**_input_snapshot(scenario, posting_ids), "job_board_postings": source_postings},
        "scout_seeded_observations": scout.trace.get("seeded_observations", []) if scout else [],
        "preparer_sessions": [{k: t.get(k) for k in ("session", "decision_point", "posting_id", "renderer", "seeded_drafts",
                                                      "terminal", "versions", "renders", "reviews")} for t in preparer_traces],
        "judge_cycles": derive_judge_cycles(events),
        "timeline": events,
        "budget": budget.summary(),
    }
    if provider.mode != "live":
        trace["budget"]["note"] = "SCRIPTED: usage figures are placeholders from the test script; no API request was made and $0 was spent."
    (out_dir / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return WorkflowRun(run_id, provider.mode, status, agent, stop_reason, detail, result, handoffs, returns, trace, out_dir)


def main(argv: list[str] | None = None) -> int:
    from aiapply.envfile import load_local_env
    load_local_env()  # <repo>/.env; variables already in the environment take precedence
    parser = argparse.ArgumentParser(prog="python -m aiapply.workflow")
    parser.add_argument("--scenario", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="real, paid OpenAI calls")
    mode.add_argument("--scripted", type=Path, help="JSON list of scripted model steps (offline)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-usd", type=float, default=LIVE_WORKFLOW_CAP_USD)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--allow-rerun", action="store_true")
    parser.add_argument("--db", default=None, help="job history SQLite path (default: $AIAPPLY_DB or runs/history.sqlite3; ':memory:' for a throwaway run)")
    parser.add_argument("--allow-network", action="store_true", help="fetch configured LIVE job boards (read-only public endpoints)")
    args = parser.parse_args(argv)

    scenario = load_scenario(args.scenario)
    try:
        budget = Budget(limit_usd=args.max_usd)
    except BudgetError as exc:
        parser.error(str(exc))
    if args.live:
        if args.max_usd > LIVE_WORKFLOW_CAP_USD:
            parser.error(f"M1b live workflow runs are capped at ${LIVE_WORKFLOW_CAP_USD}")
        try:
            rates_for(args.model)
        except BudgetError as exc:
            parser.error(str(exc))
        earlier = existing_live_traces(args.scenario)
        if earlier and not args.allow_rerun:
            print(f"refusing: a LIVE trace for scenario {args.scenario!r} already exists "
                  f"({earlier[0].relative_to(REPO_ROOT)}). Do not rerun a paid scenario to get a preferred outcome.",
                  file=sys.stderr)
            return 2
        try:
            provider: ModelProvider = OpenAIResponsesProvider()
        except ProviderError as exc:
            print(f"cannot start live run: {exc}", file=sys.stderr)
            return 2
    else:
        provider = ScriptedProvider(json.loads(args.scripted.read_text(encoding="utf-8")))

    from aiapply.history import HistoryStore, default_db_path
    store = HistoryStore(args.db or default_db_path())
    run = run_workflow(scenario, provider, budget, out_dir=args.out, model=args.model, store=store,
                       allow_network=args.allow_network)
    print(f"mode: {run.trace['mode']}")
    print(f"outcome: {run.status} by {run.agent} (stop_reason={run.stop_reason}); handoffs={run.handoffs}, returns={run.returns}")
    for e in run.trace["timeline"]:
        if e["kind"] == "tool_call":
            print(f"  {e['seq']:>3} {e['actor']:<14} {e['tool']}")
        elif e["kind"] == "observation" and e["tool"] == "render_draft" and e["ok"]:
            r = e["result"]
            print(f"  {e['seq']:>3} {'renderer':<14} {r['version']}: {r['measured_pages']} page(s), within_limit={r['within_limit']}")
        elif e["kind"] == "availability_check":
            print(f"  {e['seq']:>3} {'availability':<14} {e['posting_id']}: {e['result'].upper()} at {e['checked_at']} ({e['mode']})")
            print(f"      reason: {e['reason']}")
        elif e["kind"] == "review":
            print(f"  {e['seq']:>3} judge          {e['review_id']}: {e['status']} ({len(e.get('findings', []))} finding(s))")
        elif e["actor"] == "workflow" and e["kind"] != "model_input":
            print(f"  {e['seq']:>3} workflow       {e['kind']}")
    b = run.trace["budget"]
    if run.mode == "live":
        print(f"spend: known ${b['known_spend_usd']:.6f}, uncertain up to ${b['uncertain_spend_upper_bound_usd']:.6f}, requests {b['requests_sent']}")
    else:
        print("spend: $0 (scripted; no API request made)")
    rel = run.out_dir.relative_to(REPO_ROOT) if run.out_dir.is_relative_to(REPO_ROOT) else run.out_dir
    print(f"job history: {store.path}")
    print(f"output: {rel} (trace.json{', package/' if (run.out_dir / 'preparer-1' / 'package').exists() else ''})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
