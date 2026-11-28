"""Offline development run of the support check (aiapply/scout/support.py) on the item-level development cases.
No model call, no network. The submissions are SCRIPTED (developer-authored, dev_submissions_2026-11-28.json), so this
shows what the software does with them, not how a live Scout will assess. Labels are developer-authored development
labels, not a held-out evaluation.

    python evals/assessment_support/run_dev_cases.py [--sessions <renata runs dir>] [out.json]

With --sessions it also measures the serialized growth of the recommend_posting tool definition, and of the saved
live recommendations if each required "met" item carried support (passages chosen by scripted_support), with
costs ESTIMATED at the verified gpt-5.4-mini rates and 4 characters per token.
"""
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from aiapply.candidates import get_candidate  # noqa: E402
from aiapply.scout import support  # noqa: E402

HERE = Path(__file__).resolve().parent
TODAY = date(2026, 11, 28)


def run_case(profile, case, sub) -> dict:
    pv = profile.version
    requirement = sub.get("requirement_override") or case["requirement"]
    item = {"requirement": requirement, "required": True, "status": "met",
            "evidence_refs": [f"{pv}:{r}" for r in case["scout_refs"]],
            "support": [{"ref": f"{pv}:{s['ref']}", "passage": s["passage"]} for s in sub["support"]],
            "explanation": sub["explanation"], "posting_alternative": sub.get("posting_alternative")}
    for s in item["support"]:  # a submission may cite a record the Scout did not (it must be listed to be used)
        if s["ref"] not in item["evidence_refs"]:
            item["evidence_refs"].append(s["ref"])
    problems, flagged = support.check([item], requirement, profile.resolve, TODAY)
    return {"contract_problems": problems, "reminder": bool(flagged),
            "not_shown": flagged[0]["not_shown"] if flagged else []}


def dev_cases() -> dict:
    cases = json.loads((HERE / "dev_cases_2026-11-28.json").read_text(encoding="utf-8"))["cases"]
    subs = json.loads((HERE / "dev_submissions_2026-11-28.json").read_text(encoding="utf-8"))["submissions"]
    profile = get_candidate("renata-okafor").profile
    rows = []
    for c in cases:
        for variant, sub in subs.get(c["id"], {}).items():
            r = run_case(profile, c, sub)
            unsupported = c["expected"] != "met"
            r.update(id=c["id"], variant=variant, expected=c["expected"], category=c["category"],
                     outcome=("contract refused" if r["contract_problems"] else
                              "reminder" if r["reminder"] else "accepted"))
            r["assessment"] = ("true reminder" if unsupported and r["reminder"] else
                               "MISSED (accepted)" if unsupported and r["outcome"] == "accepted" else
                               "false reminder" if not unsupported and r["reminder"] else
                               "correctly accepted" if not unsupported and r["outcome"] == "accepted" else r["outcome"])
            rows.append(r)
    # the Scout's own shortened wording of con-06 is refused by the contract (alternatives and qualifiers dropped)
    con6 = next(c for c in cases if c["id"] == "con-06")
    short = dict(subs["con-06"]["first_attempt"])
    full = short.pop("requirement_override")
    item = {"requirement": con6["requirement"], "required": True, "status": "met",
            "evidence_refs": [f"{profile.version}:edu-01"],
            "support": [{"ref": f"{profile.version}:edu-01", "passage": short["support"][0]["passage"]}],
            "explanation": short["explanation"], "posting_alternative": None}
    p, _ = support.check([item], full, profile.resolve, TODAY)
    rows.append({"id": "con-06", "variant": "scout_shortened_wording", "outcome": "contract refused" if p else "accepted",
                 "contract_problems": p, "assessment": "wording refused (alternatives must be kept)" if p else "accepted"})
    first = [r for r in rows if r["variant"] == "first_attempt"]
    return {"note": "SCRIPTED developer-authored submissions; development labels; not live accuracy.",
            "first_attempt": {
                "unsupported_cases": sum(r["expected"] != "met" for r in first),
                "unsupported_reminded": sum(r["assessment"] == "true reminder" for r in first),
                "unsupported_missed": [r["id"] for r in first if r["assessment"] == "MISSED (accepted)"],
                "supported_cases": sum(r["expected"] == "met" for r in first),
                "supported_accepted": sum(r["assessment"] == "correctly accepted" for r in first),
                "false_reminders": [r["id"] for r in first if r["assessment"] == "false reminder"]},
            "rows": rows}


def growth(runs_dir: Path) -> dict:
    """Serialized size, before and after, ESTIMATED tokens at 4 characters per token."""
    from aiapply.scout.tools import _REQUIREMENTS, _REQUIREMENTS_SUPPORTED
    from aiapply.scout.budget import rates_for
    rates = rates_for("gpt-5.4-mini")
    schema_before = len(json.dumps(_REQUIREMENTS))
    schema_after = len(json.dumps(_REQUIREMENTS_SUPPORTED))
    profile = get_candidate("renata-okafor").profile
    recs = []
    for d in sorted(runs_dir.glob("LIVE-search-*")):
        t = json.loads((d / "trace.json").read_text(encoding="utf-8"))
        for e in t["timeline"]:
            if e.get("kind") == "tool_call" and e["tool"] == "recommend_posting":
                args = e["arguments"]
                before = len(json.dumps(args, ensure_ascii=False))
                with_support = dict(args, requirements=[
                    {**r, "support": None, "explanation": None, "posting_alternative": None}
                    if not (r.get("required") and r.get("status") == "met") else r
                    for r in support.scripted_support(profile, args["requirements"])])
                for r in with_support["requirements"]:  # a realistic explanation length instead of the scripted one
                    if r.get("explanation"):
                        r["explanation"] = "x" * 180
                after = len(json.dumps(with_support, ensure_ascii=False))
                recs.append({"run": t.get("workflow_run_id"), "posting_id": args["posting_id"],
                             "required_met_items": sum(1 for r in args["requirements"]
                                                       if r.get("required") and r.get("status") == "met"),
                             "output_chars_before": before, "output_chars_after": after})
    extra_out_tokens = [round((r["output_chars_after"] - r["output_chars_before"]) / 4) for r in recs]
    per_rec_usd = [round(x * rates["output"] / 1e6, 5) for x in extra_out_tokens]
    return {"method": ("ESTIMATED: characters / 4 = tokens; output priced at the verified gpt-5.4-mini output rate; "
                       "support passages chosen by scripted_support from the cited records; explanations 180 "
                       "characters each."),
            "recommend_posting_requirements_schema_chars": {"before": schema_before, "after": schema_after,
                                                            "extra_tokens_per_request_estimate": round(
                                                                (schema_after - schema_before) / 4)},
            "schema_note": ("The tool definitions are sent with every request (mostly served from cache after the "
                            "first). At the uncached input rate the schema growth costs about "
                            f"${round((schema_after - schema_before) / 4 * rates['input'] * 1.25 / 1e6, 6)} per "
                            "request; when cached, about a tenth of that."),
            "saved_recommendations": recs, "extra_output_tokens_per_recommendation": extra_out_tokens,
            "extra_output_usd_per_recommendation_estimate": per_rec_usd,
            "context_note": ("After a decision is recorded, compaction replaces its arguments (including the support) "
                             "with the short record, so support stays in the conversation only until the decision. "
                             "A reminder costs one more request.")}


if __name__ == "__main__":
    args = sys.argv[1:]
    out = {"version": support.SUPPORT_VERSION, "dev_cases": dev_cases()}
    if "--sessions" in args:
        i = args.index("--sessions")
        out["growth"] = growth(Path(args[i + 1]))
        del args[i:i + 2]
    print(json.dumps({k: (v if k != "dev_cases" else {kk: vv for kk, vv in v.items() if kk != "rows"})
                      for k, v in out.items()}, indent=1, ensure_ascii=False))
    for r in out["dev_cases"]["rows"]:
        print(f"{r['id']:7} {r['variant']:24} {r['outcome']:17} {r['assessment']:28} {'; '.join(r.get('not_shown', []))}"
              + (f" | {r['contract_problems'][0][:90]}" if r.get("contract_problems") else ""))
    if args:
        Path(args[0]).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
