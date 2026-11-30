"""One search action and the clearing controls (2026-11-30), offline through the account service.

SCRIPTED provider and fixture boards (tests/pool_fixture.py: three new recommendations per search). Mechanics only,
never model quality. No key, no network, no spending."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest import mock

from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
from aiapply.ledger import Ledger
from aiapply.live import is_active_match
from aiapply.memory import MemoryStore
from tests import pool_fixture
from tests.test_live_service import Base

DANA, PRIYA = "dana-whitcombe", "priya-raman"
ENV = {"AIAPPLY_PROVIDER_FACTORY": "tests.pool_fixture:provider", "AIAPPLY_SOURCES_FACTORY": "tests.pool_fixture:sources"}


class Clearing(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, ENV)
        p.start()
        self.addCleanup(p.stop)
        self.app.set_setting("search_target", 10)
        saved = dict(pool_fixture.PLAN)  # shared module state: restore it for the other test modules
        self.addCleanup(lambda: (pool_fixture.PLAN.clear(), pool_fixture.PLAN.update(saved)))
        pool_fixture.PLAN.clear()
        pool_fixture.PLAN.update(batches=1, recommend_every=1, read_per_batch=3, finish="other")
        self.n = 0

    def rid(self):
        self.n += 1
        return f"req-{self.n}"

    def active(self, p=DANA):
        return sorted(r["posting_id"] for r in self.w.rows(p)["rows"] if is_active_match(r))

    def reads(self, run_id):
        tl = json.loads((Path(self.w.run(run_id)[1]) / "trace.json").read_text(encoding="utf-8"))["timeline"]
        return [e["arguments"].get("posting_id") for e in tl if e.get("kind") == "tool_call" and e["tool"] == "read_posting"]

    def runs(self, p=DANA):
        return [r for r in self.w._space().runs(p) if r["kind"] in ("search", "continuation")]

    def memory_rows(self, p=DANA):
        return MemoryStore(self.w._space()).all(p)


class TestFindMore(Clearing):
    def test_targets_distinct_additions_list_full_and_duplicate_clicks(self):
        r0 = self.w.find_more(DANA, request_id="a")
        self.assertEqual((r0["target"], len(self.active())), (10, 3))
        first = set(self.active())
        r1 = self.w.find_more(DANA, request_id="b")  # 3 active -> seeks 7, in a new session
        self.assertEqual(r1["target"], 7)
        self.assertNotEqual(r1["journey_id"], r0["journey_id"])
        self.assertIsNotNone(Ledger(self.app).discovery_closure(r0["journey_id"]))  # closed, unused recorded
        self.assertFalse(set(self.reads(r1["run_id"])) & first)  # the three are not re-read
        self.assertEqual(len(self.active()), 6)
        self.assertTrue(first <= set(self.active()))
        rows = self.w.rows(DANA)["rows"]
        self.assertEqual(len(rows), len({r["posting_id"] for r in rows}))  # no duplicates
        again = self.w.find_more(DANA, request_id="b")  # the same click again: nothing new starts
        self.assertEqual(again["status"], "refused")
        self.assertEqual(len(self.runs()), 2)
        self.assertEqual(self.w.search_overview(DANA)["wanted"], 4)
        self.app.set_setting("search_target", 6)  # a full list refuses before anything is charged
        full = self.w.find_more(DANA, request_id="c")
        self.assertTrue(full.get("list_full"))
        self.assertIn("Your list is full. Prepare or dismiss a job to make room.", full["detail"])
        self.assertEqual(len(self.runs()), 2)


class TestClearingControls(Clearing):
    def populate(self):
        self.w.find_more(DANA, request_id=self.rid())
        self.w.find_more(DANA, request_id=self.rid())
        rows = self.w.rows(DANA)["rows"]
        self.assertEqual(len(self.active()), 6)
        self.w.dismiss(DANA, next(r for r in rows if is_active_match(r)))
        sp = self.w._space()
        mem = MemoryStore(sp)
        rec, _ = mem.record_question(DANA, rows[0]["posting_id"], requirement="Tableau certification",
                                     question="Do you hold the Tableau certification?", asked_by="scout", run_id=None,
                                     profile_version=sp.candidate(DANA).profile.version, title="t", employer="e")
        self.w.answer(DANA, rec["clar_id"], "No.")
        return rows

    def other(self):
        sp = self.w._space()
        sp.dismiss(PRIYA, "greenhouse:x:1", None, "Analyst", "X")
        return sp.dismissed(PRIYA)

    def clean(self, p=DANA):
        sp = self.w._space()
        self.assertEqual(self.w.rows(p)["rows"], [])
        self.assertEqual(sp.dismissed(p), [])
        self.assertEqual(self.memory_rows(p), [])
        self.assertEqual(self.w.prepared(p), [])
        self.assertEqual([r for r in sp.runs(p)], [])
        folder = sp.runs_root / p
        self.assertFalse(folder.exists() and any(folder.rglob("*.json")))

    def test_clear_all_jobs_keeps_history_and_memory_and_nothing_is_rediscovered(self):
        rows = self.populate()
        res = self.w.clear_all_jobs(DANA, request_id="clr")
        self.assertEqual(res["status"], "done")
        self.assertEqual(self.active(), [])
        self.assertEqual(len(self.w.trash(DANA)), len(rows))  # all restorable from Dismissed
        self.assertTrue(self.memory_rows())  # saved answers kept
        self.assertTrue(self.runs())  # history kept
        r = self.w.find_more(DANA, request_id="after-clear")  # cleared jobs are not searched again
        if r.get("run_id"):
            self.assertFalse(set(self.reads(r["run_id"])) & {x["posting_id"] for x in rows})

    def test_delete_all_history_keeps_memory_and_removes_exclusions(self):
        self.populate()
        res = self.w.delete_history(DANA, request_id="dh")
        self.assertEqual(res["status"], "done")
        sp = self.w._space()
        self.assertEqual((self.w.rows(DANA)["rows"], sp.dismissed(DANA), sp.runs(DANA)), ([], [], []))
        self.assertTrue(self.memory_rows())  # answers are Memory, not history
        self.assertTrue(res["closed_sessions"])  # the open session was closed (unused recorded, nothing charged)

    def test_delete_all_memory_keeps_jobs_and_history(self):
        self.populate()
        n_rows = len(self.w.rows(DANA)["rows"])
        self.assertEqual(self.w.delete_all_memory(DANA, request_id="dm")["status"], "done")
        self.assertEqual(self.memory_rows(), [])
        self.assertEqual(len(self.w.rows(DANA)["rows"]), n_rows)

    def test_full_cleanup_in_two_orders_then_a_fresh_search_and_another_profile_unchanged(self):
        for order in (("jobs", "history", "memory"), ("memory", "history", "jobs")):
            with self.subTest(order=order):
                theirs = self.other()
                self.populate()
                for step in order:
                    res = {"jobs": lambda: self.w.clear_all_jobs(DANA, request_id=self.rid()),
                           "history": lambda: self.w.delete_history(DANA, request_id=self.rid()),
                           "memory": lambda: self.w.delete_all_memory(DANA, request_id=self.rid())}[step]()
                    self.assertIn(res["status"], ("done",), res)
                self.clean()
                self.assertEqual(self.w._space().dismissed(PRIYA), theirs)  # another candidate untouched
                r = self.w.find_more(DANA, request_id=self.rid())  # starts fresh: the first search again
                self.assertEqual((r["target"], len(self.active())), (10, 3))
                self.w.reset_profile_activity(DANA, request_id=self.rid(), confirm_name="Dana Whitcombe")
                self.clean()

    def test_delete_one_search_run_with_its_application_warning(self):
        r0 = self.w.find_more(DANA, request_id=self.rid())
        plan = self.w.delete_history_preview(DANA, r0["run_id"])
        self.assertIn(r0["run_id"], plan["run_ids"])
        self.assertEqual(len(plan["postings"]), 3)
        res = self.w.delete_history(DANA, request_id=self.rid(), run_id=r0["run_id"])
        self.assertEqual(res["status"], "done")
        self.assertEqual(self.w.rows(DANA)["rows"], [])  # no current match presented as assessed without its record
        self.assertIsNone(self.w.run(r0["run_id"])[0])

    def test_refused_while_running_and_duplicate_safe(self):
        self.populate()
        sp = self.w._space()
        tok = acquire_discovery_lock(sp, DANA, "find")
        try:
            self.assertEqual(self.w.clear_all_jobs(DANA, request_id="busy")["status"], "refused")
            self.assertEqual(self.w.delete_history(DANA, request_id="busy2")["status"], "refused")
        finally:
            release_discovery_lock(sp, DANA, tok)
        self.assertEqual(self.w.delete_all_memory(DANA, request_id="m1")["status"], "done")
        self.assertEqual(self.w.delete_all_memory(DANA, request_id="m1")["status"], "already_done")

    def test_a_decision_that_relied_on_a_deleted_answer_shows_a_gap(self):
        from aiapply.live import _without_deleted_answers
        self.populate()
        sp = self.w._space()
        reqs = [{"requirement": "Tableau certification", "required": True, "status": "candidate_confirmed",
                 "evidence_refs": ["ae:mem-0123abcd@v1"]}]
        out = _without_deleted_answers(sp, DANA, reqs)
        self.assertEqual(out[0]["status"], "not_established")
        self.assertTrue(out[0]["answer_deleted"])
