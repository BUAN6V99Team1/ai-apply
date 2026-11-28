"""Two authorized live Samwise preparations (fictional postings), or a SCRIPTED dry run. Operator-run only.

    python evals/samwise_live/run_live_preparations.py --dry-run <out_dir>
    python evals/samwise_live/run_live_preparations.py --live <out_dir>

- **Isolated data.** A fresh account data root inside ``out_dir`` (never the app's accounts). The Samwise source is
  uploaded there (recognised as the built-in profile). A SCRIPTED Scout (tests/samwise_fixture.py; no model, no
  network) creates the saved briefs for the two fictional postings.
- **One preparation per posting.** Through ``aiapply.workspace.prepare_selected``: the real Preparer, the factual
  Judge (existing review limit) and the renderer. The zero-model baseline is generated from the same evidence
  snapshot; the paid comparator is NOT run (``comparator=False``). Availability is checked against the fictional
  fixture board (no network).
- **Spending (live).** Every request is reserved in the REAL ledger against one isolated experiment authorization
  (``Ledger.authorize_experiment``: $0.25 combined and shared by both attempts, gpt-5.4-mini only, 1-hour expiry).
  There is no per-attempt split (the 2026-11-28 run's $0.125 split was not requested and caused both budget stops).
  The app's paid switch stays OFF and account/application allowances apply. The authorization is revoked in
  ``finally``. There are no retries and no restarts.
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
CAP_USD = 0.25  # one shared cap for both attempts (as authorized); no per-attempt split
PW = "isolated samwise experiment account 2026"


def run(mode: str, out: Path) -> dict:
    os.environ.update(AIAPPLY_SOURCES_FACTORY="tests.samwise_fixture:sources",
                      AIAPPLY_PROVIDER_FACTORY="tests.samwise_fixture:provider")  # the scripted Scout only
    from aiapply.accounts import AppStore
    from aiapply.live import MAX_REVIEWS, Workspace
    from aiapply.scout.agent import DEFAULT_MODEL
    from aiapply.workspace import prepare_selected
    from tests import samwise_fixture as fx

    frozen = json.loads((ROOT / "evals/samwise_live/frozen_2026-11-28.json").read_text(encoding="utf-8"))
    data = out / "data"
    iso = AppStore(data)
    iso.add_account("samwise-exp", PW, "Isolated experiment")
    w = Workspace(iso, iso.sign_in("samwise-exp", PW)[0])
    src = ROOT / "data/candidate/profiles/samwise_gamgee_resume_profile.md"
    chk = w.check_upload(src.name, src.read_bytes())
    assert (chk.status, chk.profile_id) == ("identical", "samwise-gamgee"), (chk.status, chk.profile_id)
    space = w._space()
    cand = space.candidate("samwise-gamgee")
    assert cand.profile.version == frozen["candidate"]["profile_version"], cand.profile.version
    w.find_jobs("samwise-gamgee")  # SCRIPTED Scout: saved briefs for the two fictional postings (no model)
    rows = {r["posting_id"]: r for r in w.recommendations("samwise-gamgee")}
    results: dict = {"mode": mode, "profile_version": cand.profile.version, "attempts": []}
    live = ledger = acct = jid = None
    if mode == "live":
        from aiapply.envfile import load_local_env
        from aiapply.ledger import Ledger
        live = AppStore()
        ledger = Ledger(live)
        assert not live.paid_enabled(), "the app's paid execution must stay OFF"
        assert not ledger.stale_reservations(), "an open reservation exists"
        acct = live.account_by_username("sathya")
        load_local_env()
        os.environ.pop("AIAPPLY_PROVIDER_FACTORY")  # from here on only the real provider is built (below)
        jid = ledger.authorize_experiment(acct.account_id, "samwise-gamgee", cap_usd=CAP_USD, models=[DEFAULT_MODEL],
                                          purpose="two live Samwise preparations on fictional postings (docs in "
                                                  "evals/samwise_live)", authorized_by="sathya", hours=1.0)
        results["experiment_journey"] = jid
    try:
        for pid in (fx.ANALYTICS, fx.PRODUCTION):
            row = rows[pid]
            run_id = f"prep-samwise-{pid.rsplit(':', 1)[1]}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
            if mode == "live":
                from aiapply.ledger import make_budget
                from aiapply.scout.provider import OpenAIResponsesProvider
                budget = make_budget(ledger, account_id=acct.account_id, journey_id=jid, run_id=run_id,
                                     phase="preparation", phase_cap=None, mode="live", model=DEFAULT_MODEL)
                if budget is None:
                    results["attempts"].append({"posting_id": pid, "status": "not run",
                                                "detail": "no experiment balance left"})
                    continue
                provider = OpenAIResponsesProvider()
            else:
                from aiapply.scout.budget import Budget
                from aiapply.scout.provider import ScriptedProvider
                budget = Budget(limit_usd=CAP_USD)
                provider = ScriptedProvider([s for s in fx.preparation_script(pid, cand.profile.version)
                                             if s.get("agent") != "comparison"])
            _reg, client = fx.sources([fx.BOARD["employer"]])
            res = prepare_selected(Path(row["search_dir"]), pid, cand, provider, store=space.store("samwise-gamgee"),
                                   budget=budget, preserve_search_files=True,
                                   hooks=w._hooks(space, cand, "preparer", run_id), max_reviews=MAX_REVIEWS,
                                   availability_client=client, run_id=run_id,
                                   context={"experiment_journey": jid, "provider_mode": provider.mode},
                                   compare=True, comparator=False, baseline_cache=space.root / "baselines")
            if res.out_dir is not None:
                space.record_run(run_id, "samwise-gamgee", "preparation", status=res.status, dir=res.out_dir,
                                 posting_id=pid, title=row.get("title"), employer=row.get("employer"),
                                 detail=res.detail, search_run_id=w.rows("samwise-gamgee")["search"]["run_id"],
                                 journey_id=jid, mode=provider.mode, profile_version=cand.profile.version)
            b = res.trace.get("budget") if res.trace else {}
            results["attempts"].append({"posting_id": pid, "run_id": run_id, "status": res.status, "detail": res.detail,
                                        "out_dir": str(res.out_dir) if res.out_dir else None,
                                        "requests": (b or {}).get("requests_sent"),
                                        "known_usd": (b or {}).get("known_spend_usd"),
                                        "uncertain_usd": (b or {}).get("uncertain_spend_upper_bound_usd"),
                                        "outcome": res.trace.get("outcome") if res.trace else None})
            if (res.trace or {}).get("outcome", {}).get("stop_reason") == "usage_unknown":
                results["stopped_all"] = "usage unknown: stopped; uncertain spend preserved"
                break
    finally:
        if mode == "live":
            try:
                results["revoked"] = ledger.revoke_experiment(jid, revoked_by="sathya",
                                                              reason="two Samwise preparations finished")
            except Exception as exc:
                results["revoke_error"] = f"{type(exc).__name__}: {exc}"
            results["paid_enabled_after"] = live.paid_enabled()
            results["open_reservations_after"] = len(ledger.stale_reservations())
            results["journey_summary"] = ledger.journey_summary(jid)
    return results


if __name__ == "__main__":
    mode = sys.argv[1].lstrip("-")
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=False)
    r = run(mode, out)
    (out / "result.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in r.items() if k != "attempts"} | {"attempts": [
        {k: a.get(k) for k in ("posting_id", "status", "detail", "requests", "known_usd", "uncertain_usd")}
        for a in r["attempts"]]}, indent=1, ensure_ascii=False, default=str))
