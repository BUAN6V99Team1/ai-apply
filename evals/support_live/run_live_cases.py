"""Fixed-case live check of the required-item support format (support-2026-11-28). Operator-run only.

    python evals/support_live/run_live_cases.py --dry-run <out_dir>     # SCRIPTED provider, no key, no ledger
    python evals/support_live/run_live_cases.py --live <out_dir> <saved renata runs dir>   # authorized experiment

How it runs:
- **Production loop.** Each case uses the normal discovery entry point (``aiapply.workspace.run_discovery``), with
  the production instructions and tools (pool mode), the workspace hooks of an ISOLATED account (fresh temporary data
  root: no memory, history or prior assessments), Renata's built-in synthetic profile, and the discovery output cap.
- **Seeded start.** The session starts with a recorded seeded observation: the candidate's evidence
  (``get_candidate_evidence``) and the posting (``read_posting``) of one saved posting. The model then chooses every
  action.
- **One case, one posting.** The harness ends a case when its posting has a recorded disposition (a workflow event;
  a held recommendation also ends it). That saves a paid ``finish_search`` request. Each case is limited to 3 model
  requests (``max_steps=3``). There are no retries, reruns or extra cases.
- **Spending.** Every live request is reserved through the real ledger against one isolated experiment authorization
  (``Ledger.authorize_experiment``: $0.10 cap, gpt-5.4-mini only, short expiry). The app's paid switch stays OFF.
  Account and application allowances apply. The authorization is revoked in ``finally``.
- **Not done:** no board fetch (saved posting text only), no Preparer, no Judge, no documents, no live job record
  changed.
"""
import json
import shutil
import sqlite3
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")

HERE = Path(__file__).resolve().parent
PROFILE = "renata-okafor"
MAX_REQUESTS_PER_CASE = 3
CAP_USD = 0.10


def load_postings(cases, runs_dir: Path | None):
    from aiapply.postings import Posting, load_all_postings
    saved = {p.posting_id: p for p in load_all_postings()}
    snaps = {}
    if runs_dir is not None:
        for d in sorted(runs_dir.glob("LIVE-search-*")):
            snaps.update(json.loads((d / "scout_session.json").read_text(encoding="utf-8")).get("posting_snapshots") or {})
    out = {}
    for c in cases:
        pid = c["posting_id"]
        if pid in saved:
            out[pid] = saved[pid]
        elif pid in snaps:
            s = snaps[pid]
            out[pid] = Posting(pid, s["title"], s["employer"], s.get("location") or "", s.get("employment_type") or "",
                               s.get("posted_date") or "", "saved live snapshot", s["text"])
        else:
            raise SystemExit(f"no saved text for {pid}")
    return out


def run(mode: str, out: Path, runs_dir: Path | None) -> dict:
    from aiapply.accounts import AppStore
    from aiapply.live import DEFAULT_SEARCH_PREFERENCES, Workspace, preference_note
    from aiapply.scout import agent as scout_agent
    from aiapply.scout.agent import DEFAULT_MODEL, DECIDE_TOOLS
    from aiapply.scout.tools import ScoutWorld
    from aiapply.sources.pool import Candidate, CandidatePool, order_candidates
    from aiapply.workspace import run_discovery

    spec = json.loads((HERE / "cases_2026-11-28.json").read_text(encoding="utf-8"))
    cases = {c["id"]: c for c in spec["cases"]}
    postings = load_postings(spec["cases"], runs_dir)
    base_postings = scout_agent.load_all_postings
    iso_root = Path(tempfile.mkdtemp(prefix="aiapply-fixed-cases-"))
    iso = AppStore(iso_root)
    iso.add_account("caseuser", "fixed case isolated account 2026", "Isolated case user")
    w = Workspace(iso, iso.sign_in("caseuser", "fixed case isolated account 2026")[0])
    space = w._space()
    cand = space.candidate(PROFILE)

    orig_execute = ScoutWorld.execute

    def execute(self, name, arguments):  # the case ends once its posting has a recorded disposition
        r = orig_execute(self, name, arguments)
        if name in DECIDE_TOOLS and r.ok and not r.terminal:
            r.terminal = "case_decided"
        return r

    results: dict = {"mode": mode, "cases": [], "max_requests_per_case": MAX_REQUESTS_PER_CASE}
    live = ledger = acct = jid = None
    if mode == "live":
        from aiapply.envfile import load_local_env
        from aiapply.ledger import Ledger
        from aiapply.live import test_double_active
        live = AppStore()
        ledger = Ledger(live)
        assert not test_double_active(), "a test double is configured"
        assert not live.paid_enabled(), "the app's paid execution must stay OFF"
        assert not ledger.stale_reservations(), "an open reservation exists"
        acct = live.account_by_username("sathya")
        load_local_env()
        jid = ledger.authorize_experiment(acct.account_id, PROFILE, cap_usd=CAP_USD, models=[DEFAULT_MODEL],
                                          purpose="fixed-case live check of required-item support (6 cases, at most "
                                                  "3 requests each; docs in evals/support_live)",
                                          authorized_by="sathya", hours=1.0)
        results["experiment_journey"] = jid
    try:
        with mock.patch.object(scout_agent, "load_all_postings", lambda: list(base_postings()) + [
                p for pid, p in postings.items() if pid not in {x.posting_id for x in base_postings()}]), \
                mock.patch.object(ScoutWorld, "execute", execute):
            for cid in spec["order"]:
                c = cases[cid]
                p = postings[c["posting_id"]]
                run_id = f"case-{cid}-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}"
                if mode == "live":
                    from aiapply.ledger import make_budget
                    from aiapply.scout.provider import OpenAIResponsesProvider
                    budget = make_budget(ledger, account_id=acct.account_id, journey_id=jid, run_id=run_id,
                                         phase="discovery", phase_cap=None, mode="live", model=DEFAULT_MODEL)
                    if budget is None:
                        results["cases"].append({"id": cid, "status": "not run", "reason": "no experiment balance left"})
                        continue
                    provider = OpenAIResponsesProvider()
                else:
                    from aiapply.scout.budget import Budget
                    from aiapply.scout.provider import ScriptedProvider
                    budget = Budget(limit_usd=CAP_USD)
                    provider = ScriptedProvider([{"agent": "scout", "call": "finish_search", "arguments": {
                        "summary": "SCRIPTED dry run", "reason": "other", "why": "SCRIPTED dry run"}}])
                pool = CandidatePool(order_candidates([Candidate(p.posting_id, p.employer, p.title, p.location, "us",
                                                                 1.0, [], {})]), {})
                res = run_discovery(
                    cand, provider, store=space.store(PROFILE), sources=None, employers=[p.employer],
                    out_root=out / cid, max_results=1, max_steps=MAX_REQUESTS_PER_CASE, budget=budget,
                    hooks=w._hooks(space, cand, "scout", run_id), us_only=True, run_id=run_id, pool=pool,
                    board_status=[SimpleNamespace(employer=p.employer, ok=True, error=None)], pool_decided=set(),
                    scenario_extra={
                        "opening_note": ("FIXED-CASE CHECK (workflow event; you did not choose it): this session offers "
                                         "one saved posting, already read below together with the candidate's "
                                         "evidence. Assess it as you would in a search."),
                        "preference_note": preference_note(DEFAULT_SEARCH_PREFERENCES),  # the production wording
                        "seeded_observations": [
                            {"tool": "get_candidate_evidence", "arguments": {"evidence_ids": []}},
                            {"tool": "read_posting", "arguments": {"posting_id": p.posting_id}}]})
                tr = res.trace
                b = tr.get("budget") or {}
                results["cases"].append({"id": cid, "run_id": run_id, "status": res.status, "stop_reason": res.stop_reason,
                                         "detail": res.detail, "requests": b.get("requests_sent"),
                                         "known_usd": b.get("known_spend_usd"),
                                         "uncertain_usd": b.get("uncertain_spend_upper_bound_usd"),
                                         "out_dir": str(res.out_dir)})
                if mode == "dry-run":
                    reqs = provider.requests
                    results["cases"][-1]["first_request_input_chars"] = len(json.dumps(reqs[0]["input"])) if reqs else None
                    results["cases"][-1]["instructions_chars"] = len(reqs[0]["instructions"]) if reqs else None
                    results["cases"][-1]["tools_chars"] = len(json.dumps(reqs[0]["tools"])) if reqs else None
                    results["cases"][-1]["max_output_tokens"] = reqs[0]["max_output_tokens"] if reqs else None
                    from aiapply.scout.budget import estimate_request
                    results["cases"][-1]["first_request_reserved_upper_usd"] = (
                        round(estimate_request(reqs[0]).usd_upper, 6) if reqs else None)
                if res.stop_reason == "usage_unknown":
                    results["stopped_all"] = "usage unknown: stopped, uncertain spend preserved"
                    break
    finally:
        if mode == "live":
            try:
                results["revoked"] = ledger.revoke_experiment(jid, revoked_by="sathya", reason="fixed-case check finished")
            except Exception as exc:  # report; the authorization also expires on its own within an hour
                results["revoke_error"] = f"{type(exc).__name__}: {exc}"
            results["paid_enabled_after"] = live.paid_enabled()
            results["open_reservations_after"] = len(ledger.stale_reservations())
            results["journey_summary"] = ledger.journey_summary(jid)
        shutil.rmtree(iso_root, ignore_errors=True)
    return results


if __name__ == "__main__":
    mode = sys.argv[1].lstrip("-")
    out = Path(sys.argv[2]); out.mkdir(parents=True, exist_ok=True)
    runs = Path(sys.argv[3]) if len(sys.argv) > 3 else None
    r = run(mode, out, runs)
    (out / "result.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
