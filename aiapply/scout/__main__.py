"""Command line for the Scout.

Scripted (offline, free):
    python -m aiapply.scout --scenario duplicate-history --scripted tests/scout_scripts/duplicate_history.json
Live (paid; needs OPENAI_API_KEY in the environment; one run per scenario unless --allow-rerun):
    python -m aiapply.scout --scenario duplicate-history --live --max-usd 0.10
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from aiapply.evidence import REPO_ROOT
from aiapply.liveguard import existing_live_traces
from aiapply.scout.agent import DEFAULT_MAX_STEPS, DEFAULT_MODEL, load_scenario, run_scout, write_trace
from aiapply.scout.budget import Budget, BudgetError, rates_for
from aiapply.scout.provider import OpenAIResponsesProvider, ProviderError, ScriptedProvider


def main(argv: list[str] | None = None) -> int:
    from aiapply.envfile import load_local_env
    load_local_env()  # <repo>/.env; variables already in the environment take precedence
    parser = argparse.ArgumentParser(prog="python -m aiapply.scout")
    parser.add_argument("--scenario", required=True, help="file stem in data/scout/scenarios/")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--live", action="store_true", help="make real, paid OpenAI calls")
    mode.add_argument("--scripted", type=Path, help="JSON list of scripted model steps (offline)")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--max-usd", type=float, default=0.10, help="budget for this run (hard ceiling 0.50)")
    parser.add_argument("--max-steps", type=int, default=DEFAULT_MAX_STEPS)
    parser.add_argument("--out", type=Path, default=None, help="trace directory (default runs/scout/<mode>/)")
    parser.add_argument("--allow-rerun", action="store_true", help="permit a second live run of a scenario")
    args = parser.parse_args(argv)

    scenario = load_scenario(args.scenario)
    try:
        budget = Budget(limit_usd=args.max_usd)
    except BudgetError as exc:
        parser.error(str(exc))

    if args.live:
        try:
            rates_for(args.model)
        except BudgetError as exc:
            parser.error(str(exc))
        earlier = existing_live_traces(args.scenario, [args.out] if args.out else None)
        if earlier and not args.allow_rerun:
            print(f"refusing: a live trace for this scenario already exists ({earlier[0].name}). "
                  "Do not rerun a paid scenario to get a preferred decision. Use --allow-rerun only for a documented reason.",
                  file=sys.stderr)
            return 2
        try:
            provider = OpenAIResponsesProvider()
        except ProviderError as exc:
            print(f"cannot start live run: {exc}", file=sys.stderr)
            return 2
    else:
        provider = ScriptedProvider(json.loads(args.scripted.read_text(encoding="utf-8")))

    run = run_scout(scenario, provider, budget, model=args.model, max_steps=args.max_steps)
    path = write_trace(run, args.out)
    b = run.budget
    print(f"mode: {run.trace['mode']}")
    print(f"status: {run.status} (stop_reason={run.stop_reason})")
    for s in run.trace["steps"]:
        action = s.get("model_action", {})
        print(f"  step {s['step']}: {action.get('tool', s.get('provider_error', '-'))} {json.dumps(action.get('arguments', {}), ensure_ascii=False)[:120]}")
    if run.mode == "live":
        print(f"spend: known ${b['known_spend_usd']:.6f}, uncertain up to ${b['uncertain_spend_upper_bound_usd']:.6f}, "
              f"requests {b['requests_sent']}")
    else:
        print("spend: $0 (scripted; no API request made)")
    print(f"trace: {path.relative_to(REPO_ROOT) if path.is_relative_to(REPO_ROOT) else path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
