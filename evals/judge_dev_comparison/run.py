"""Judge-only development comparison (PAID, run once, explicitly authorized). Evaluation code: runtime code never
imports it.

Usage (operator):
  python -m aiapply.admin authorize-experiment --owner OWNER --profile PROFILE --cap 0.30 \
      --models gpt-5.4-mini,gpt-5.6-luna --purpose "..." --authorized-by "..."
  python evals/judge_dev_comparison/run.py --owner OWNER --journey JOURNEY_ID --out runs/experiments/<id>

Every request goes through aiapply.agentcore.call_model with a ledger budget on the experiment journey: the
conservative upper bound is reserved before sending and must fit the experiment cap and the account and
application allowances; the app's paid switch is not changed. SDK retries are disabled (max_retries=0). A provider
error that may have been billed, or a response without usage, keeps the upper bound charged as uncertain and stops
the experiment. No case is ever rerun. The frozen cases and expectations are in cases.json (written before any call).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from aiapply.accounts import AppStore  # noqa: E402
from aiapply.additional_evidence import Snapshot  # noqa: E402
from aiapply.agentcore import call_model  # noqa: E402
from aiapply.envfile import load_local_env  # noqa: E402
from aiapply.evidence import load_profile  # noqa: E402
from aiapply.judge import INSTRUCTIONS_SHA, build_request, incomplete_reason, passages, review_output_cap, validate_review  # noqa: E402
from aiapply.ledger import Ledger, make_budget  # noqa: E402
from aiapply.postings import Posting  # noqa: E402

CASES = Path(__file__).with_name("cases.json")
ORDER = [("gpt-5.6-luna", "dev-01"), ("gpt-5.4-mini", "dev-01"), ("gpt-5.6-luna", "dev-02"), ("gpt-5.4-mini", "dev-02"),
         ("gpt-5.6-luna", "dev-03"), ("gpt-5.4-mini", "dev-03"), ("gpt-5.6-luna", "dev-04"), ("gpt-5.4-mini", "dev-04")]


def score(case: dict, status: str, findings: list[dict], problems: list[str]) -> dict:
    valid = status != "invalid"
    blocking = {(f["document"], f.get("location")) for f in findings if f.get("severity") == "blocking"}
    advisory = {(f["document"], f.get("location")) for f in findings if f.get("severity") == "advisory"}
    missed = [m for m in case["must_flag"] if (m["document"], m["location"]) not in blocking] if valid else case["must_flag"]
    alarms = [s for s in case["expect_supported"] if (s["document"], s["location"]) in blocking] if valid else []
    soft = [s for s in case["expect_supported"] if (s["document"], s["location"]) in advisory] if valid else []
    agree = valid and status == case["expected_status"] and not missed and not alarms
    return {"agreement": agree, "valid_and_complete": valid, "status": status, "expected_status": case["expected_status"],
            "missed_unsupported": missed, "false_alarms_blocking": alarms, "advisory_on_supported": soft,
            "validation_problems": problems}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", required=True)
    ap.add_argument("--journey", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--data-root", default=str(ROOT / "runs/app"))
    args = ap.parse_args()
    load_local_env()  # the key is read from the ignored .env; it is never printed or written
    from aiapply.scout.provider import OpenAIResponsesProvider
    provider = OpenAIResponsesProvider()
    app = AppStore(Path(args.data_root))
    if app.paid_enabled():
        raise SystemExit("refusing: ordinary paid execution is ON; this experiment runs only while it is OFF")
    acct = app.account_by_username(args.owner)
    ledger = Ledger(app)
    auth = ledger.experiment(args.journey)
    if auth is None or acct is None or auth["account_id"] != acct.account_id:
        raise SystemExit("refusing: no experiment authorization for this account and journey")
    data = json.loads(CASES.read_text(encoding="utf-8"))
    assert data["frozen_before_calls"]
    profile = load_profile()
    assert profile.version == data["profile_version"]
    p = data["posting"]
    posting = Posting(p["posting_id"], p["title"], p["employer"], p["location"], "", "", "saved snapshot", p["text"])
    by_id = {c["id"]: c for c in data["cases"]}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    run_id = out.name
    record = {"experiment": run_id, "journey_id": args.journey, "cap_usd": auth["cap_usd"], "started_at": _now(),
              "judge_instructions_sha256": INSTRUCTIONS_SHA, "cases_file": "evals/judge_dev_comparison/cases.json",
              "requests": [], "stopped": None}
    for model, cid in ORDER:
        case = by_id[cid]
        docs = {k: {"version": v["version"], "passages": passages(k, v["content"])} for k, v in case["documents"].items()}
        snap = Snapshot(case["additional_evidence"]) if case["additional_evidence"] else None
        cap = review_output_cap(sum(len(d["passages"]) for d in docs.values()))
        request = build_request(model, posting, profile, docs, cap, None, snap)
        budget = make_budget(ledger, account_id=acct.account_id, journey_id=args.journey, run_id=run_id,
                             phase="judge_experiment", phase_cap=None, mode="live", model=model)
        entry = {"model": model, "case": cid, "max_output_tokens": cap, "at": _now()}
        if budget is None:
            entry["outcome"] = "not_sent: no balance left"
            record["requests"].append(entry)
            record["stopped"] = "no balance left"
            break
        t0 = time.perf_counter()
        turn = call_model(provider, budget, request)
        entry["latency_s"] = round(time.perf_counter() - t0, 2)
        entry["cost"] = turn.cost
        if turn.response is None or turn.stop_reason:
            entry["outcome"] = f"{turn.stop_reason}: {turn.detail}"
            record["requests"].append(entry)
            record["stopped"] = f"{model}/{cid}: {turn.stop_reason}"
            break
        raw = turn.response.output_text or ""
        status, findings, problems, summary = validate_review(raw, {}, docs, profile, f"{run_id}/{model}/{cid}", snap)
        inc = incomplete_reason(turn.response)
        if inc:
            status, problems = "invalid", [f"incomplete output ({inc}; max_output_tokens {cap})"] + problems
        entry.update(response_status=getattr(turn.response, "status", None), raw_output=raw, summary=summary,
                     findings=findings, score=score(case, status, findings, problems))
        record["requests"].append(entry)
        (out / "result.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    record["finished_at"] = _now()
    record["ledger"] = ledger.journey_summary(args.journey)
    (out / "result.json").write_text(json.dumps(record, indent=1, ensure_ascii=False), encoding="utf-8")
    for e in record["requests"]:
        s = e.get("score") or {}
        print(f"{e['model']:14} {e['case']} {e.get('outcome') or s.get('status'):10} agree={s.get('agreement')} "
              f"usd={e.get('cost', {}).get('usd')} status={e.get('cost', {}).get('status')} {e.get('latency_s')}s")
    print("stopped:", record["stopped"])
    print(json.dumps(record["ledger"]["phases"]))
    return 0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


if __name__ == "__main__":
    raise SystemExit(main())
