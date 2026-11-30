"""Opening a session is separate from the work run in it (offline; SCRIPTED fixtures; no key, no network).

open_session closes the current discovery session (its unused allowance recorded, nothing spent or moved) and opens a
normal one without any model or board request. A targeted recheck then runs in it; "start a new search" is the same
two steps followed by a search."""

import json
import os
from unittest import mock

from aiapply import live as live_mod
from aiapply.ledger import Ledger

from tests import recheck_fixture as fx
from tests.test_live_service import Base

SAM = "samwise-gamgee"
ENV = {"AIAPPLY_PROVIDER_FACTORY": "tests.recheck_fixture:provider",
       "AIAPPLY_SOURCES_FACTORY": "tests.recheck_fixture:sources"}


class Sessions(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, ENV)
        p.start()
        self.addCleanup(p.stop)
        fx.CALLS.clear()
        self.w.find_jobs(SAM)
        mem = {m["posting_id"]: m for m in self.w.memory(SAM)}
        self.w.answer(SAM, mem[fx.ident("3001")]["clar_id"], "No. My production years were in packaging, not assemblies.")
        self.w.answer(SAM, mem[fx.ident("3003")]["clar_id"], "Yes. I used Python at work and in school to analyze data.")
        self.ledger = Ledger(self.app)
        self.old = self.w.session_summary(SAM)["journey_id"]

    def ledger_rows(self):
        with self.app.conn() as c:
            return [tuple(r) for r in c.execute("SELECT * FROM spend_ledger ORDER BY id")]


class TestOpenSession(Sessions):
    def test_opening_makes_no_model_or_board_request_and_keeps_everything(self):
        rows, memory, ledger = self.w.rows(SAM)["rows"], self.w.memory(SAM), self.ledger_rows()
        calls = len(fx.CALLS)
        with mock.patch.object(live_mod, "make_sources", side_effect=AssertionError("no board access")), \
                mock.patch.object(live_mod, "make_provider", side_effect=AssertionError("no model")):
            res = self.w.open_session(SAM, request_id="o1", expected_journey_id=self.old)
        self.assertEqual(res["status"], "opened")
        self.assertEqual(len(fx.CALLS), calls)
        self.assertEqual(self.ledger_rows(), ledger)  # nothing spent; the old charges untouched
        self.assertEqual(res["closed_session"]["journey_id"], self.old)  # closed, its unused allowance recorded
        self.assertIsNotNone(self.ledger.discovery_closure(self.old))
        self.assertEqual((self.w.rows(SAM)["rows"], self.w.memory(SAM)), (rows, memory))
        sm = self.w.session_summary(SAM)
        self.assertEqual((sm["journey_id"], sm["closed"]), (res["journey_id"], None))
        self.assertEqual(self.w.search_overview(SAM)["next_action"], "search_in_session")

    def test_duplicate_clicks_open_one_session(self):
        a = self.w.open_session(SAM, request_id="o2", expected_journey_id=self.old)
        self.assertEqual(self.w.open_session(SAM, request_id="o2", expected_journey_id=self.old)["status"], "refused")
        b = self.w.open_session(SAM, request_id="o3", expected_journey_id=a["journey_id"])
        self.assertEqual((b["status"], b["journey_id"]), ("already_open", a["journey_id"]))  # unused: not replaced
        with self.app.conn() as c:
            n = c.execute("SELECT COUNT(*) FROM journeys WHERE profile_id=? AND kind='search'", (SAM,)).fetchone()[0]
        self.assertEqual(n, 2)  # the original session and one new one

    def test_a_recheck_after_a_closed_session_opens_a_new_normal_session(self):
        # 2026-11-30: one confirmed recheck click opens a normal session (its own $0.25) instead of refusing
        self.w.close_discovery_session(SAM, request_id="c1", expected_journey_id=self.old)
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "shortest_skip"})}):
            r = self.w.resume_job(SAM, fx.ident("3001"))
        self.assertEqual(r["stop_category"], "reassessed")
        self.assertNotEqual(r["journey_id"], self.old)  # charged to a new session, never the closed one
        self.assertEqual(next(x for x in self.w.rows(SAM)["rows"] if x["posting_id"] == fx.ident("3001"))
                         ["current_disposition"], "skipped")

    def test_a_recheck_in_a_nearly_used_session_opens_a_new_one(self):
        # closeout 2026-11-30 (live): a recheck started with $0.03 of the session's share left spent it without a
        # decision. Below RECHECK_MIN_USD the session is closed (unused part recorded) and a new one is opened.
        real = Ledger.available

        def low(ledger, account_id, journey_id, phase="preparation", phase_cap=None):
            out = real(ledger, account_id, journey_id, phase, phase_cap)
            return {**out, "available": 0.02} if journey_id == self.old and phase == "discovery" else out
        with mock.patch.object(Ledger, "available", low),                 mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "shortest_skip"})}):
            r = self.w.resume_job(SAM, fx.ident("3001"))
        self.assertEqual(r["stop_category"], "reassessed")
        self.assertNotEqual(r["journey_id"], self.old)
        closure = self.ledger.discovery_closure(self.old)
        self.assertIsNotNone(closure)
        self.assertIn("too little for a recheck", json.dumps(closure))

    def test_a_recheck_in_the_new_session_uses_the_exact_saved_posting(self):
        new = self.w.open_session(SAM, request_id="o5", expected_journey_id=self.old)
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "wrong_posting_then_right"})}):
            r = self.w.resume_job(SAM, fx.ident("3001"))
        tl = json.loads((self.w.run(r["run_id"])[1] / "trace.json").read_text(encoding="utf-8"))["timeline"]
        opening = next(e for e in tl if e.get("kind") == "model_input")["content"]
        self.assertIn(fx.ident("3001"), opening)
        self.assertIn("SAVED POSTING TEXT", opening)
        self.assertIn(fx.R_ASSEMBLY, opening)
        with self.app.conn() as c:
            journeys = {r[0] for r in c.execute("SELECT journey_id FROM spend_ledger WHERE run_id=?", (r["run_id"],))}
        self.assertEqual(journeys, {new["journey_id"]})

    def test_searching_in_an_opened_session_and_start_new_session_still_work(self):
        new = self.w.open_session(SAM, request_id="o6", expected_journey_id=self.old)
        r = self.w.find_jobs(SAM, request_id="f1")  # runs in the open session; no extra session
        self.assertNotEqual(r.get("status"), "refused")
        self.assertEqual(r["journey_id"], new["journey_id"])
        self.assertEqual(self.ledger.journey(new["journey_id"])["search_run_id"], r["run_id"])
        r2 = self.w.start_new_session(SAM, request_id="n1", expected_journey_id=new["journey_id"])
        self.assertNotEqual(r2.get("status"), "refused")
        self.assertNotEqual(r2["journey_id"], new["journey_id"])
        self.assertIsNotNone(self.ledger.discovery_closure(new["journey_id"]))

    def test_caps_are_checked_before_any_request(self):
        """Live-mode budgets for the new session honour every balance before a request (scripted runs use only the
        session cap by design, so this checks the live budget the service would build)."""
        from aiapply.ledger import make_budget
        new = self.w.open_session(SAM, request_id="o7", expected_journey_id=self.old)
        acct = self.app.authorize(self.w.token).account_id
        b = make_budget(self.ledger, account_id=acct, journey_id=new["journey_id"], run_id="r", phase="discovery",
                        phase_cap=0.25, mode="live", model="gpt-5.4-mini")
        self.assertAlmostEqual(b.limit_usd, 0.25)  # the session's search share
        spent = self.ledger.total(acct)["charged_usd"]
        self.app.update_account("alice", allowance_usd=round(spent + 0.03, 6))  # the account is the tighter limit
        b = make_budget(self.ledger, account_id=acct, journey_id=new["journey_id"], run_id="r", phase="discovery",
                        phase_cap=0.25, mode="live", model="gpt-5.4-mini")
        self.assertEqual((round(b.limit_usd, 6), b.limit_source), (0.03, "account"))
        self.app.update_account("alice", allowance_usd=round(spent, 6))
        self.assertIsNone(make_budget(self.ledger, account_id=acct, journey_id=new["journey_id"], run_id="r",
                                      phase="discovery", phase_cap=0.25, mode="live", model="gpt-5.4-mini"))
        self.assertIsNone(make_budget(self.ledger, account_id=acct, journey_id=self.old, run_id="r",  # closed session
                                      phase="discovery", phase_cap=0.25, mode="live", model="gpt-5.4-mini"))
