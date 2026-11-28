"""Per-attempt record of the live Samwise preparations from saved files (no model call).

    python evals/samwise_live/analyze.py <out_dir with result.json> [record.json]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")


def attempt(a: dict) -> dict:
    d = Path(a["out_dir"])
    t = json.loads((d / "trace.json").read_text(encoding="utf-8"))
    calls = [e for e in t["timeline"] if e.get("kind") == "tool_call"]
    obs = {e.get("seq"): e for e in t["timeline"] if e.get("kind") == "observation"}
    steps = []
    by_agent = {}
    for e in calls:
        c = e.get("cost") or {}
        agent = e.get("agent") or e.get("actor", "")
        by_agent.setdefault(agent, {"requests": 0, "usd": 0.0})
        by_agent[agent]["requests"] += 1
        by_agent[agent]["usd"] = round(by_agent[agent]["usd"] + (c.get("usd") or 0), 6)
        o = obs.get(e["seq"] + 1, {})
        res = o.get("result") or {}
        steps.append({"seq": e["seq"], "agent": agent, "tool": e["tool"], "why": e.get("why"),
                      "ok": o.get("ok", not res.get("error")),
                      "result": {k: res[k] for k in ("saved", "version", "measured_pages", "counts", "error", "status",
                                                     "problems", "changes") if k in res},
                      "usage": {k: c.get(k) for k in ("usd", "input_tokens", "cached_input_tokens", "output_tokens",
                                                      "reasoning_tokens", "preflight_upper_bound_usd")}})
    reviews = [e for e in t["timeline"] if e.get("kind") == "review"]
    plans = json.loads((d / "preparer-1/evidence_plans.json").read_text(encoding="utf-8")) \
        if (d / "preparer-1/evidence_plans.json").exists() else []
    drafts = {}
    for f in sorted((d / "preparer-1").glob("drafts/*.json")) if (d / "preparer-1/drafts").exists() else []:
        drafts[f.stem] = json.loads(f.read_text(encoding="utf-8"))
    stop = next((e for e in t["timeline"] if e.get("kind") in ("stop", "terminal")), {})
    return {"status": a["status"], "detail": a["detail"], "requests": a["requests"], "known_usd": a["known_usd"],
            "uncertain_usd": a["uncertain_usd"], "by_agent": by_agent, "reviews": len(reviews),
            "stop": {k: stop.get(k) for k in ("status", "stop_reason", "detail")}, "steps": steps,
            "plans": plans, "draft_files": sorted(drafts), "outcome": t.get("outcome")}


if __name__ == "__main__":
    out = Path(sys.argv[1])
    res = json.loads((out / "result.json").read_text(encoding="utf-8"))
    rec = {a["posting_id"]: attempt(a) for a in res["attempts"] if a.get("out_dir")}
    for pid, r in rec.items():
        print("=" * 8, pid, r["status"], r["requests"], r["known_usd"], r["by_agent"], "| stop:", r["stop"])
        for s in r["steps"]:
            print(f"  {s['seq']:3} {s['agent']:10} {s['tool']:24} ok={s['ok']} {json.dumps(s['result'], ensure_ascii=False)[:160]}"
                  f" | out={s['usage']['output_tokens']} $={s['usage']['usd']} ub={s['usage']['preflight_upper_bound_usd']}")
        for p in r["plans"]:
            items = p["items"]
            lines = [x for x in items if "." in x["evidence_ref"].split(":")[-1]]
            print(f"  plan {p['version']}: {len(items)} items ({len(lines)} line-level); counts",
                  {k: sum(1 for x in items if x['decision'] == k) for k in ('include', 'condense', 'omit')},
                  "| note:", (p.get("change_note") or "")[:200])
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(rec, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
