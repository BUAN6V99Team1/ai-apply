"""The single bounded paid smoke test: one real discovery and one preparation, synthetic profile, $0.15 in total.

    python -m aiapply.smoke --user USERNAME [--profile dana-whitcombe]

Run it on the server, with ``OPENAI_API_KEY`` set in that process's environment only and paid execution
switched on (``python -m aiapply.admin paid on``). It signs in as USERNAME (password read with getpass),
opens one journey capped at $0.15 (discovery at most $0.08), searches the configured live Greenhouse and
Lever boards for U.S. roles, and prepares the Scout's top recommendation if there is one. It never forces a
recommendation and never substitutes fixtures: if nothing qualifies, or the money runs out, that outcome is
the result. Nothing is submitted to any employer.

Output: counts, statuses, request numbers, and the ledger's known and uncertain spend. The run is saved in
the account's workspace (History & Memory in the app). Do not rerun it to get a preferred outcome.
"""

from __future__ import annotations

import argparse
import getpass
import json

from aiapply.accounts import AppStore
from aiapply.live import Workspace, test_double_active

SMOKE_CAP_USD = 0.15
SMOKE_DISCOVERY_CAP_USD = 0.08


def main(argv: list[str] | None = None) -> int:
    from aiapply.envfile import load_local_env
    load_local_env()  # <repo>/.env; variables already in the environment take precedence
    ap = argparse.ArgumentParser(prog="python -m aiapply.smoke", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--user", required=True)
    ap.add_argument("--profile", default="dana-whitcombe", help="a synthetic profile ID (default dana-whitcombe)")
    args = ap.parse_args(argv)
    if test_double_active():
        raise SystemExit("A test-double factory is configured (AIAPPLY_PROVIDER_FACTORY / AIAPPLY_SOURCES_FACTORY); "
                         "unset it for the real smoke test.")
    if args.profile not in ("dana-whitcombe", "priya-raman", "marcus-oyelaran"):
        raise SystemExit("Use one of the synthetic profiles for the smoke test.")
    app = AppStore()
    token, msg = app.sign_in(args.user, getpass.getpass(f"Password for {args.user}: "))
    if not token:
        raise SystemExit(msg)
    w = Workspace(app, token)
    out: dict = {"cap_usd": SMOKE_CAP_USD}
    try:
        s = w.find_jobs(args.profile, journey_cap=SMOKE_CAP_USD, discovery_cap=SMOKE_DISCOVERY_CAP_USD,
                        max_recommendations=5)
        out["search"] = {k: s[k] for k in ("run_id", "status", "stop_reason", "detail", "counts")}
        recs = w.recommendations(args.profile, s["run_id"])
        out["recommendations"] = [{"title": r["title"], "employer": r["employer"], "location": r["location"],
                                   "us_location_eligibility": r.get("us_location_eligibility"),
                                   "fit_strength": r.get("fit_strength"), "fit_reason": r["fit_reason"]} for r in recs]
        if recs:
            p = w.prepare(args.profile, recs[0]["search_dir"], recs[0]["posting_id"])
            o = p.get("outcome") or {}
            out["preparation"] = {"posting": f"{recs[0]['title']} at {recs[0]['employer']}", "status": p["status"],
                                  "detail": p["detail"], "run_id": p.get("run_id"), "requests": p.get("requests"),
                                  "judge_reviews": o.get("reviews"), "unresolved_claims": o.get("unresolved_claims"),
                                  "held_reason": o.get("held_reason")}
        else:
            out["preparation"] = "not attempted: the Scout recommended no posting (recorded as the actual outcome)"
        out["journey_spend"] = w.ledger.journey_summary(s["journey_id"])
    finally:
        out["account_ledger"] = w.spending()["account"]
        w.sign_out()
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
