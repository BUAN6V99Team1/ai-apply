"""Replay the saved live Samwise plans and drafts through the current deterministic checks (no model call).

    python evals/samwise_live/replay_checks.py [out.json]

Reads evidence/experiments/samwise-live-preparations-20261128 (unchanged). For each review the live Preparer
requested, it applies the plan/citation checks that now run BEFORE a review is bought, using the plan in force at
that moment, and it applies the line-completeness rule to every saved plan. It reports what the software would now
detect. It does not judge wording and does not invent reasons for anything the model left out.
"""
import json
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
EV = ROOT / "evidence/experiments/samwise-live-preparations-20261128"


def replay(tag: str) -> dict:
    from aiapply.candidates import get_candidate
    from aiapply.preparer.tools import PreparerWorld, line_decision_problems
    prof = get_candidate("samwise-gamgee").profile
    d = EV / tag
    t = json.loads((d / "trace.json").read_text(encoding="utf-8"))
    plans = json.loads((d / "preparer-1/evidence_plans.json").read_text(encoding="utf-8"))
    drafts = {}
    for f in sorted((d / "preparer-1/drafts").glob("*.json")):
        dr = json.loads(f.read_text(encoding="utf-8"))
        drafts[f.stem] = SimpleNamespace(document="resume" if f.stem.startswith("resume") else "cover_letter",
                                         content=dr["content"])
    plan_seqs = [e["seq"] for e in t["timeline"] if e.get("kind") == "tool_call" and e["tool"] == "record_evidence_plan"]
    out = {"plans": [], "review_requests": []}
    for p in plans:
        out["plans"].append({"version": p["version"], "items": len(p["items"]),
                             "line_level_items": sum("." in x["evidence_ref"].split(":")[-1] for x in p["items"]),
                             "omit_items": sum(x["decision"] == "omit" for x in p["items"]),
                             "now_refused_for": line_decision_problems(prof, p["items"])})
    for e in t["timeline"]:
        if e.get("kind") != "tool_call" or e["tool"] != "request_review":
            continue
        in_force = [p for p, s in zip(plans, plan_seqs) if s < e["seq"]]
        plan = in_force[-1] if in_force else None
        ns = SimpleNamespace(evidence_plans=[plan] if plan else [], require_plan=True, profile=prof, drafts=drafts)
        rv, lv = e["arguments"]["resume_version"], e["arguments"]["cover_letter_version"]
        problems = PreparerWorld._plan_problems(ns, rv, lv)
        judge = next((x for x in t["timeline"] if x.get("kind") == "review" and x.get("seq", 0) > e["seq"]), {})
        out["review_requests"].append({"seq": e["seq"], "pair": [rv, lv], "plan_in_force": plan["version"] if plan else None,
                                       "historical_review": judge.get("status"),
                                       "historical_judge_usd": (judge.get("cost") or {}).get("usd"),
                                       "now_refused_before_review": problems})
    return out


if __name__ == "__main__":
    res = {"note": "Replay of saved outputs through the current deterministic checks; the saved files are unchanged.",
           "analytics": replay("analytics"), "production": replay("production")}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
