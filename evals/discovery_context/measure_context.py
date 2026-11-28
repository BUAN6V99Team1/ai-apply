"""Offline measurement of decision compaction on the saved live Renata search (no model call, no network).

    python evals/discovery_context/measure_context.py <saved search dir> [out.json]

Replays the 2026-11-28 context rules over the conversation the live Scout actually had (scout_session.json input
items and trace.json usage): after each accepted decision, its arguments become the short decision record, refused
attempts for the same posting become stubs, and accepted decision outputs are the new compact acknowledgements.
Character counts are exact. Token figures are ESTIMATES (characters / 4); the actual input tokens per request come
from the provider's usage records in the trace. Caching is not modelled: cached tokens are billed at a lower rate, so
the cost effect is smaller than the token effect.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from aiapply.scout.agent import DECIDE_TOOLS, decision_summary  # noqa: E402


def main(search_dir: str, out: str | None = None) -> dict:
    d = Path(search_dir)
    sess = json.loads((d / "scout_session.json").read_text(encoding="utf-8"))
    trace = json.loads((d / "trace.json").read_text(encoding="utf-8"))
    items, disp = sess["input_items"], sess["dispositions"]
    calls = {i["call_id"]: i for i in items if i.get("type") == "function_call"}
    outs = {i["call_id"]: i for i in items if i.get("type") == "function_call_output"}
    order = [i["call_id"] for i in items if i.get("type") == "function_call"]
    step_of = {cid: n for n, cid in enumerate(order, 1)}  # one call per request: request n chose call n
    savings_from: dict[int, int] = {}
    per_decision = []
    by_pid: dict[str, list[str]] = {}
    for cid in order:
        c = calls[cid]
        if c["name"] in DECIDE_TOOLS:
            by_pid.setdefault(json.loads(c["arguments"]).get("posting_id"), []).append(cid)
    for pid, cids in by_pid.items():
        if pid not in disp:
            continue
        accepted = cids[-1]
        before = sum(len(calls[x]["arguments"]) + len(outs[x]["output"]) for x in cids)
        summary = json.dumps(decision_summary(pid, disp[pid]), ensure_ascii=False, separators=(",", ":"))
        rec = "held" if disp[pid].get("held") else disp[pid]["disposition"]
        new_out = json.dumps({"accepted": True, "recorded": rec, "posting_id": pid,
                              "full_record": "review_assessment returns it"}, separators=(",", ":"))
        after = len(summary) + len(new_out) + sum(len('{"posting_id":"%s","compacted":true,"earlier_attempt":"not '
                                                      'accepted; superseded by the recorded decision"}' % pid)
                                                  + len('{"compacted":true,"note":"refusal of an earlier attempt"}')
                                                  for x in cids[:-1])
        saved = before - after
        savings_from[step_of[accepted] + 1] = savings_from.get(step_of[accepted] + 1, 0) + saved
        per_decision.append({"posting_id": pid, "calls": len(cids), "characters_before": before,
                             "characters_after": after})
    reqs = [e for e in trace["timeline"] if e.get("kind") == "tool_call" and e.get("cost")]
    rows, cum = [], 0
    for n, e in enumerate(reqs, 1):
        cum += savings_from.get(n, 0)
        actual = e["cost"]["input_tokens"]
        rows.append({"request": n, "actual_input_tokens": actual, "estimated_tokens_removed": round(cum / 4),
                     "estimated_input_tokens_after": actual - round(cum / 4)})
    total_actual = sum(r["actual_input_tokens"] for r in rows)
    total_after = sum(r["estimated_input_tokens_after"] for r in rows)
    final_chars = sum(len(i.get("arguments") or i.get("output") or i.get("content") or "") for i in items)
    result = {"source": "live Renata search search-20261128T053817Z-30f043 (saved conversation and usage)",
              "decisions": len(per_decision),
              "decision_characters_before": sum(x["characters_before"] for x in per_decision),
              "decision_characters_after": sum(x["characters_after"] for x in per_decision),
              "final_context_characters_before": final_chars,
              "final_context_characters_after_estimate": final_chars - cum,
              "last_request": rows[-1], "all_requests_actual_input_tokens": total_actual,
              "all_requests_estimated_input_tokens_after": total_after,
              "estimated_reduction": round(1 - total_after / total_actual, 3),
              "note": "token figures after compaction are estimates (characters / 4); actual tokens are provider-reported",
              "per_request": rows, "per_decision": per_decision}
    if out:
        Path(out).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8", newline="\n")
    return result


if __name__ == "__main__":
    r = main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print(json.dumps({k: v for k, v in r.items() if k not in ("per_request", "per_decision")}, indent=1))
