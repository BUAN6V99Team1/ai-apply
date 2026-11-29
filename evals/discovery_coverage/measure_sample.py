"""Development check on the frozen listing sample (no model, no network): rule pass rate and order by label.
Usage: python -m evals.discovery_coverage.measure_sample"""
import json
from pathlib import Path

from aiapply.candidates import get_candidate
from aiapply.sources.pool import RANKING_VERSION, ProfileSignals, score_listing

HERE = Path(__file__).parent


def measure() -> dict:
    s = json.loads((HERE / "listing_sample.json").read_text(encoding="utf-8"))
    c = get_candidate(s["profile"])
    sig = ProfileSignals.build(c.profile, c.role_focus)
    rows = [{**x, "score": score_listing(x["title"], "us", sig, x["location"])[0]} for x in s["listings"]]
    passed = sorted([r for r in rows if r["score"] > 0], key=lambda r: -r["score"])
    rank = {r["identity"]: i + 1 for i, r in enumerate(passed)}
    out = {"ranking_version": RANKING_VERSION}
    for lab in ("plausible", "uncertain", "not_plausible"):
        xs = [r for r in rows if r["label"] == lab]
        ps = [rank[r["identity"]] for r in xs if r["identity"] in rank]
        out[lab] = {"n": len(xs), "rule_passed": len(ps), "mean_rank_among_passed": round(sum(ps) / len(ps), 1) if ps else None}
    pu = out["plausible"]["rule_passed"] + out["uncertain"]["rule_passed"]
    out["sample_rule_pass"] = round(pu / (out["plausible"]["n"] + out["uncertain"]["n"]), 3)
    out["rows"] = [(r["label"], r["score"], r["title"]) for r in sorted(rows, key=lambda r: -r["score"])]
    return out


if __name__ == "__main__":
    m = measure()
    print(json.dumps({k: v for k, v in m.items() if k != "rows"}, indent=1))
    for r in m["rows"]:
        print(f"  {r[0]:14s} {r[1]:6.2f}  {r[2]}")
