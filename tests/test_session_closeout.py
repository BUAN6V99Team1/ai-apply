"""Ending a discovery session and starting a new one (offline; SCRIPTED providers, real ledger, files and memory).

The transition replaces the old "remaining balance below $0.01" gate. These tests check mechanics: what is recorded,
what is refused, and what is kept. Live charges are inserted directly into the isolated test ledger to reproduce the
exact Renata figures (discovery $0.219884, preparation $0.063937 on a $0.50 journey with a $0.25 discovery share).
"""

from __future__ import annotations

import os
import unittest
from unittest import mock

from aiapply import progress as prg
from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
from aiapply.live import Workspace
from aiapply.memory import MemoryStore
from tests import live_fixture, pool_fixture
from tests import test_discovery_progress as tdp
from tests import test_live_service as tls

DANA = "dana-whitcombe"


def ledger_rows(app):
    with app.conn() as c:
        return [tuple(r) for r in c.execute("SELECT * FROM spend_ledger ORDER BY id")]


def add_live(app, journey_id, phase, usd, status="known"):
    with app.conn() as c:  # isolated test database only
        acct = c.execute("SELECT account_id FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()[0]
        c.execute("INSERT INTO spend_ledger(account_id, journey_id, run_id, phase, mode, model, status, reserved_usd, "
                  "actual_usd, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (acct, journey_id, "t", phase, "live", "m", status, usd, usd if status == "known" else None,
                   "2026-11-28T05:40:00+00:00"))


class TestRenataCase(tls.Base):
    """A search with a queued package and the exact Renata balances."""

    def setUp(self):
        super().setUp()
        self.search()
        rec = self.w.recommendations(DANA)[0]
        self.prep = self.w.prepare(DANA, rec["search_dir"], rec["posting_id"])
        self.assertEqual(self.prep["status"], "queued")
        self.jid = self.prep["journey_id"]
        add_live(self.app, self.jid, "discovery", 0.219884)
        add_live(self.app, self.jid, "preparation", 0.063937)

    def test_exact_case_records_the_unused_allowance_and_charges_nothing(self):
        before_rows, before_acct = ledger_rows(self.app), self.w.spending(DANA)
        prep_before = self.w.ledger.available(self.w.account().account_id, self.jid, "preparation")
        sm = self.w.session_summary(DANA)
        self.assertEqual((sm["journey_id"], sm["unused_allowance_usd"], sm["charged_usd"]), (self.jid, 0.030116, 0.219884))
        self.assertTrue(sm["can_close"])
        r = self.w.close_discovery_session(DANA, request_id="c1", expected_journey_id=self.jid, reason="test")
        self.assertEqual(r["status"], "closed")
        cl = r["closure"]
        self.assertEqual((cl["unused_allowance_usd"], cl["discovery_known_usd"], cl["discovery_uncertain_usd"],
                          cl["discovery_cap_usd"], cl["reason"]), (0.030116, 0.219884, 0.0, 0.25, "test"))
        self.assertEqual(ledger_rows(self.app), before_rows)  # no spending row written or changed
        after = self.w.spending(DANA)
        self.assertEqual((after["account"], after["application"]), (before_acct["account"], before_acct["application"]))
        av = self.w.ledger.available(self.w.account().account_id, self.jid, "discovery", 0.25)
        self.assertEqual((av["available"], av.get("discovery_closed")), (0.0, True))
        row, why = self.w.ledger.reserve(self.w.account().account_id, self.jid, "x", "discovery", 0.001, phase_cap=0.25,
                                         model="m", mode="scripted")
        self.assertIsNone(row)
        self.assertIn("closed", why)
        # preparation activity in the same journey is not closed or changed
        self.assertEqual(self.w.ledger.available(self.w.account().account_id, self.jid, "preparation"), prep_before)

    def test_results_questions_snapshots_progress_and_the_package_survive(self):
        space = self.w._space()
        cand = space.candidate(DANA)
        rows0 = sorted((r["posting_id"], r["current_disposition"]) for r in self.w.rows(DANA)["rows"])
        mem0 = [(m["clar_id"], m["status"]) for m in MemoryStore(space).all(DANA)]
        p0 = prg.compute(space, DANA, cand.profile.version, memory=MemoryStore(space))
        pk0 = [(p["identity"], p["package_usable"]) for p in self.w.prepared(DANA)]
        self.w.close_discovery_session(DANA, request_id="c1", expected_journey_id=self.jid)
        w2 = tls.Workspace(tls.AppStore(self.root), tls.AppStore(self.root).sign_in("alice", tls.PW)[0])  # restart
        space2 = w2._space()
        self.assertEqual(sorted((r["posting_id"], r["current_disposition"]) for r in w2.rows(DANA)["rows"]), rows0)
        self.assertEqual([(m["clar_id"], m["status"]) for m in MemoryStore(space2).all(DANA)], mem0)
        p1 = prg.compute(space2, DANA, cand.profile.version, memory=MemoryStore(space2))
        self.assertEqual((p1.reusable, p1.read_undecided, p1.offered_before), (p0.reusable, p0.read_undecided,
                                                                               p0.offered_before))
        self.assertEqual([(p["identity"], p["package_usable"]) for p in w2.prepared(DANA)], pk0)
        n = len(live_fixture.CALLS)
        self.assertTrue(pk0 and pk0[0][1])
        row = next(r for r in w2.rows(DANA)["rows"] if r["posting_id"] == pk0[0][0])
        again = w2.prepare(DANA, row["search_dir"], pk0[0][0])
        self.assertEqual((again["status"], again["requests"]), ("existing_package", 0))  # still reusable, unchanged
        self.assertEqual(len(live_fixture.CALLS), n)
        self.assertIsNotNone(w2.ledger.discovery_closure(self.jid))  # the closed state survives a restart
        self.assertEqual(w2.continue_search(DANA)["status"], "refused")

    def test_open_reservation_or_running_search_refuses_and_records_nothing(self):
        add_live(self.app, self.jid, "discovery", 0.02, status="reserved")  # a request possibly in flight
        r = self.w.close_discovery_session(DANA, request_id="c1", expected_journey_id=self.jid)
        self.assertEqual(r["status"], "refused")
        self.assertIn("unresolved", r["detail"])
        self.assertIsNone(self.w.ledger.discovery_closure(self.jid))
        with self.app.conn() as c:
            c.execute("UPDATE spend_ledger SET status='known', actual_usd=reserved_usd WHERE status='reserved'")
        space = self.w._space()
        token = acquire_discovery_lock(space, DANA, "search")  # a search of this profile is running
        try:
            r = self.w.close_discovery_session(DANA, request_id="c2", expected_journey_id=self.jid)
            self.assertIn("running", r["detail"])
            r = self.w.start_new_session(DANA, request_id="n1", expected_journey_id=self.jid)
            self.assertEqual((r["status"], r["requests"]), ("refused", 0))
        finally:
            release_discovery_lock(space, DANA, token)
        self.assertIsNone(self.w.ledger.discovery_closure(self.jid))

    def test_a_stale_confirmation_or_a_repeated_request_id_closes_nothing(self):
        r = self.w.close_discovery_session(DANA, request_id="c1", expected_journey_id="jrn-other")
        self.assertIn("changed", r["detail"])
        self.assertIsNone(self.w.ledger.discovery_closure(self.jid))
        self.assertEqual(self.w.close_discovery_session(DANA, request_id="c1", expected_journey_id=self.jid)["status"],
                         "refused")  # the same request ID again


class TestNewSession(tdp.Base):
    def test_double_click_creates_one_session_and_restart_keeps_the_state(self):
        r1 = self.w.find_jobs(DANA)
        plain = self.w.find_jobs(DANA, request_id="p")  # the direct route cannot open a session around the controls
        self.assertEqual((plain["status"], plain["requests"]), ("refused", 0))
        calls = len(pool_fixture.CALLS)
        pool_fixture.PLAN.update(batches=1, recommend_every=1)
        a = self.w.start_new_session(DANA, request_id="click", expected_journey_id=r1["journey_id"], run_cap=0.15)
        b = self.w.start_new_session(DANA, request_id="click", expected_journey_id=r1["journey_id"])  # same press
        c = self.w.start_new_session(DANA, request_id="click-2", expected_journey_id=r1["journey_id"])  # second tab
        self.assertNotEqual(a["status"], "refused")
        self.assertEqual((b["status"], c["status"]), ("refused", "refused"))
        self.assertIn("changed", c["detail"])
        self.assertEqual(len(pool_fixture.CALLS), calls + 1)
        self.assertEqual(len(self.journeys()), 2)
        trace = self.trace(self.w, a["run_id"])
        self.assertEqual((trace["run_cap_usd"], trace["run_kind"]), (0.15, "search"))
        w2 = self.restart()
        sm = w2.session_summary(DANA)
        self.assertEqual(sm["journey_id"], a["journey_id"])  # the new session is current
        self.assertIsNone(sm["closed"])
        self.assertIsNotNone(w2.ledger.discovery_closure(r1["journey_id"]))
        self.assertEqual(w2.search_overview(DANA)["progress"]["sessions"], 2)

    def test_continue_is_offered_while_anything_is_left_and_a_new_session_is_always_explicit(self):
        r1 = self.w.find_jobs(DANA)
        with mock.patch("aiapply.live.runtime_problems", lambda app: []):
            add_live(self.app, r1["journey_id"], "discovery", 0.219884)
            ov = self.w.search_overview(DANA)
            self.assertEqual(ov["next_action"], "continue")  # $0.030116 left: no guessed "unusable" threshold
            sm = self.w.session_summary(DANA)
            self.assertTrue(sm["can_close"] and sm["can_start"])
            self.w.close_discovery_session(DANA, request_id="c", expected_journey_id=r1["journey_id"])
            ov = self.w.search_overview(DANA)
            self.assertEqual((ov["next_action"], ov["can_continue"]), ("new_session", False))
        self.assertEqual(self.w.continue_search(DANA)["status"], "refused")


if __name__ == "__main__":
    unittest.main()
