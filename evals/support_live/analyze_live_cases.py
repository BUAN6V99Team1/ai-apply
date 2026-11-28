"""Per-case record of the fixed-case live check from the saved traces (no model call).

    python evals/support_live/analyze_live_cases.py <out_dir with result.json> [summary.json]
"""
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
DECIDE = ("recommend_posting", "skip_posting", "ask_candidate")


def short_reqs(args):
    out = []
    for r in args.get("requirements") or []:
        x = {"requirement": r.get("requirement"), "required": r.get("required"), "status": r.get("status"),
             "refs": [ref.split(":")[-1] for ref in r.get("evidence_refs") or []]}
        if r.get("support"):
            x["support"] = [{"ref": s["ref"].split(":")[-1], "passage": s["passage"]} for s in r["support"]]
        if r.get("explanation"):
            x["explanation"] = r["explanation"]
        if r.get("posting_alternative"):
            x["posting_alternative"] = r["posting_alternative"]
        out.append(x)
    return out


def case_record(case_dir: Path) -> dict:
    trace_path = next(case_dir.rglob("trace.json"), None)
    if trace_path is None:
        return {"ran": False}
    t = json.loads(trace_path.read_text(encoding="utf-8"))
    attempts, requests = [], []
    for e in t["timeline"]:
        if e.get("kind") == "tool_call":
            c = e.get("cost") or {}
            requests.append({k: c.get(k) for k in ("usd", "input_tokens", "cached_input_tokens", "output_tokens",
                                                     "reasoning_tokens", "preflight_upper_bound_usd", "status")})
            if e["tool"] in DECIDE:
                attempts.append({"seq": e["seq"], "tool": e["tool"], "why": e.get("why"),
                                 "requirements": short_reqs(e["arguments"]),
                                 **({"question": e["arguments"].get("question")} if e["tool"] == "ask_candidate" else {}),
                                 **({"reason": e["arguments"].get("reason")} if e["tool"] == "skip_posting" else {}),
                                 **({"fit_reason": e["arguments"].get("fit_reason")} if e["tool"] == "recommend_posting"
                                    else {})})
            else:
                attempts.append({"seq": e["seq"], "tool": e["tool"], "why": e.get("why")})
        elif e.get("kind") == "observation" and attempts and attempts[-1]["seq"] == e.get("seq", 0) - 1:
            r = e.get("result") or {}
            attempts[-1]["software"] = ({"accepted": True, "recorded": r.get("recorded"), "status": r.get("status"),
                                         "qualifiers_not_shown": r.get("qualifiers_not_shown")}
                                        if e.get("ok", r.get("accepted")) and not r.get("problems") else
                                        {"accepted": False, "problems": r.get("problems") or r.get("error")})
    incomplete = [s for s in t.get("steps", []) if s.get("response_status") == "incomplete"]
    stop = next((e for e in t["timeline"] if e.get("kind") in ("stop", "terminal")), {})
    return {"ran": True, "run_id": t.get("workflow_run_id"), "attempts": attempts, "requests": requests,
            "incomplete_outputs": len(incomplete), "stop": {k: stop.get(k) for k in ("status", "stop_reason", "detail")}}


if __name__ == "__main__":
    out = Path(sys.argv[1])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    recs = {}
    for c in res["cases"]:
        d = out / c["id"]
        recs[c["id"]] = {**{k: c.get(k) for k in ("status", "stop_reason", "detail", "requests", "known_usd",
                                                    "uncertain_usd")},
                         **(case_record(d) if d.exists() else {"ran": False})}
    print(json.dumps(recs, indent=1, ensure_ascii=False))
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(recs, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
