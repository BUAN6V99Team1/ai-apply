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

from aiapply.agentcore import ClarificationLedger, StepCounter
from aiapply.evidence import REPO_ROOT
from aiapply.liveguard import existing_live_traces
from aiapply.preparer.agent import DECISION_POINT as PREPARER_DECISION_POINT
from aiapply.preparer.agent import SeededDraft, run_preparer
from aiapply.preparer.render import Renderer
from aiapply.scout.agent import DECISION_POINT as SCOUT_DECISION_POINT
from aiapply.scout.agent import DEFAULT_MODEL, load_scenario, new_run_id, run_scout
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
) -> WorkflowRun:
    run_id = new_run_id("wf")
    label = "LIVE" if provider.mode == "live" else "SCRIPTED"
    out_dir = Path(out_dir) if out_dir else REPO_ROOT / "runs" / "workflow" / provider.mode / f"{label}-{scenario['scenario_id']}-{run_id}"
    out_dir.mkdir(parents=True, exist_ok=True)
    steps = StepCounter(max_total_steps)
    clarifications = ClarificationLedger(max_total=1, used=int(scenario.get("clarifications_already_used", 0)))
    events: list[dict[str, Any]] = []
    preparer_traces: list[dict[str, Any]] = []
    handoffs = returns = 0

    scout = run_scout(scenario, provider, budget, model=model, steps=steps, events=events, run_id=run_id,
                      clarifications=clarifications)
    final: tuple[str, str, str, str, dict | None]
    while True:
        if scout.status != "handoff":
            final = (scout.status, "scout", scout.stop_reason, scout.detail, scout.result)
            break
        if handoffs >= max_handoffs:
            events.append({"actor": "workflow", "kind": "stop", "stop_reason": "max_handoffs",
                           "detail": f"handoff limit of {max_handoffs} reached; Preparer not started"})
            final = ("stopped", "workflow", "max_handoffs", f"handoff limit of {max_handoffs} reached", scout.result)
            break
        brief = scout.result
        handoffs += 1
        scout.session.world.history.setdefault(brief["posting_id"], []).append(
            {"date": scenario["as_of"], "action": "handoff", "note": f"handed off in this workflow run ({run_id})"})
        events.append({"actor": "workflow", "kind": "handoff", "from": "scout", "to": "preparer",
                       "handoff_number": handoffs, "posting_id": brief["posting_id"], "brief": brief})

        prep = run_preparer(brief, provider, budget, out_dir=out_dir / f"preparer-{handoffs}", workflow_run_id=run_id,
                            as_of=scenario["as_of"], renderer=renderer, model=model, steps=steps, events=events,
                            seeded_drafts=preparer_seeded_drafts if handoffs == 1 else None,
                            clarifications=clarifications)
        preparer_traces.append(prep.trace)
        if prep.status != "returned_to_scout":
            final = (prep.status, "preparer", prep.stop_reason, prep.detail, prep.result)
            break

        returns += 1
        ret = prep.result
        scout.session.world.history[brief["posting_id"]].append(
            {"date": scenario["as_of"], "action": "returned_by_preparer", "note": ret["reason"],
             "gap_requirement": ret["gap_requirement"]})
        events.append({"actor": "workflow", "kind": "return", "from": "preparer", "to": "scout", "return": ret})
        observation = ("RETURNED BY PREPARER. This is a workflow event; you did not choose it. The Application Preparer "
                       f"returned posting {ret['posting_id']} with this reason: {json.dumps(ret, ensure_ascii=False)}\n"
                       "Choose your next action.")
        scout = run_scout(scenario, provider, budget, model=model, steps=steps, events=events,
                          session=scout.session, incoming_observation=observation)

    status, agent, stop_reason, detail, result = final
    for seq, e in enumerate(events, 1):
        e["seq"] = seq
    trace = {
        "trace_format": "aiapply-workflow-trace-v1",
        "mode": "LIVE model run" if provider.mode == "live"
        else "SCRIPTED offline test double: model actions were written by a test, not chosen by a model "
             "(tools, renderer, and page counts are real)",
        "workflow_run_id": run_id,
        "scenario": scenario["scenario_id"],
        "started_at": scout.trace["started_at"],
        "requested_model": model,
        "decision_points": {"scout": SCOUT_DECISION_POINT, "preparer": PREPARER_DECISION_POINT},
        "handoff_entry_point": HANDOFF_ENTRY_POINT,
        "limits": {"max_total_steps": max_total_steps, "max_handoffs": max_handoffs, "budget_usd": budget.limit_usd},
        "outcome": {"status": status, "final_agent": agent, "stop_reason": stop_reason, "detail": detail,
                    "handoffs": handoffs, "returns": returns, "model_steps_used": steps.used},
        "result": result,
        "scout_seeded_observations": scout.trace.get("seeded_observations", []),
        "preparer_sessions": [{k: t[k] for k in ("decision_point", "posting_id", "renderer", "seeded_drafts",
                                                  "terminal", "versions", "renders")} for t in preparer_traces],
        "timeline": events,
        "budget": budget.summary(),
    }
    if provider.mode != "live":
        trace["budget"]["note"] = "SCRIPTED: usage figures are placeholders from the test script; no API request was made and $0 was spent."
    (out_dir / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return WorkflowRun(run_id, provider.mode, status, agent, stop_reason, detail, result, handoffs, returns, trace, out_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aiapply.workflow")
    parser.add_argument("--scenario", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="real, paid OpenAI calls")
    mode.add_argument("--scripted", type=Path, help="JSON list of scripted model steps (offline)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-usd", type=float, default=LIVE_WORKFLOW_CAP_USD)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--allow-rerun", action="store_true")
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

    run = run_workflow(scenario, provider, budget, out_dir=args.out, model=args.model)
    print(f"mode: {run.trace['mode']}")
    print(f"outcome: {run.status} by {run.agent} (stop_reason={run.stop_reason}); handoffs={run.handoffs}, returns={run.returns}")
    for e in run.trace["timeline"]:
        if e["kind"] == "tool_call":
            print(f"  {e['seq']:>3} {e['actor']:<14} {e['tool']}")
        elif e["kind"] == "observation" and e["tool"] == "render_draft" and e["ok"]:
            r = e["result"]
            print(f"  {e['seq']:>3} {'renderer':<14} {r['version']}: {r['measured_pages']} page(s), within_limit={r['within_limit']}")
        elif e["actor"] == "workflow":
            print(f"  {e['seq']:>3} workflow       {e['kind']}")
    b = run.trace["budget"]
    if run.mode == "live":
        print(f"spend: known ${b['known_spend_usd']:.6f}, uncertain up to ${b['uncertain_spend_upper_bound_usd']:.6f}, requests {b['requests_sent']}")
    else:
        print("spend: $0 (scripted; no API request made)")
    rel = run.out_dir.relative_to(REPO_ROOT) if run.out_dir.is_relative_to(REPO_ROOT) else run.out_dir
    print(f"output: {rel} (trace.json{', package/' if (run.out_dir / 'preparer-1' / 'package').exists() else ''})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
