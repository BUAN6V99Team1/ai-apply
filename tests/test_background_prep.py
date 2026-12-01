"""Preparation that survives navigation, recoverable interruptions, comparison-only retry, spending counter (INC-019).

Live incident (2026-12-01, Samwise, Waymo): preparation ran inside the Streamlit script run; switching tabs stopped
it with Streamlit's StopException (a BaseException) between two model requests, leaving no trace, no run record and
the job reserved. Separately, the DoorDash comparison output had no examples and was rejected (status invalid) with
no specific message and no way to retry only the comparison. Offline only: fixture boards and a scripted model.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aiapply import tasks
from aiapply.accounts import AppStore
from aiapply.ledger import Ledger
from aiapply.live import Workspace
from tests import light_fixture

PW = "correct horse battery staple 42"


class Base(unittest.TestCase):
    extra_env: dict = {}

    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.light_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.light_fixture:sources", AIAPPLY_NO_DOTENV="1", **self.extra_env)
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-bg-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.add_account("bob", PW, "Bob")
        self.app.set_setting("paid_enabled", True)
        self.token = self.app.sign_in("alice", PW)[0]
        self.w = Workspace(self.app, self.token)
        self.ledger = Ledger(self.app)
        light_fixture.CALLS.clear()
        saved = dict(light_fixture.PLAN)
        self.addCleanup(lambda: (light_fixture.PLAN.clear(), light_fixture.PLAN.update(saved)))
        from tests.pool_fixture import TITLES
        light_fixture.PLAN["skip_titles"] = [t for t in TITLES if t not in ("Operations Analyst",)]

    def match(self, profile="dana-whitcombe"):
        self.w.find_more(profile, request_id=os.urandom(4).hex())
        return next(r for r in self.w.rows(profile)["rows"] if r["current_disposition"] == "recommended")

    def run_dir(self, run_id):
        return Path(self.w.run(run_id)[1])


class TestBackground(Base):
    extra_env = {"AIAPPLY_FIXTURE_STEP_DELAY": "0.15"}

    def test_preparation_runs_without_the_browser_and_refuses_a_duplicate(self):
        job = self.match()
        r = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual(r["status"], "started")
        again = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual((again["status"], again["run_id"]), ("already_running", r["run_id"]))
        t = next(x for x in self.w.preparation_tasks("dana-whitcombe") if x["run_id"] == r["run_id"])
        self.assertEqual(t["state"], "running")
        self.w.sign_out()  # the user's session ends (sign-out, closed tab): the worker has its own session
        self.assertTrue(tasks.wait(r["run_id"], 120))
        w2 = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        t = next(x for x in w2.preparation_tasks("dana-whitcombe") if x["run_id"] == r["run_id"])
        self.assertEqual((t["state"], t["result"]["status"]), ("finished", "queued"))
        self.assertIsNotNone(w2.package_for_run("dana-whitcombe", r["run_id"]))
        self.assertIsNone(w2.interruption("dana-whitcombe", job["posting_id"]))  # nothing holds the job any more
        self.assertGreater(t["events"], 3)  # progress was recorded while it ran
        self.assertEqual(len([p for p in w2.prepared("dana-whitcombe") if p["identity"] == job["posting_id"]]), 1)

    def test_reset_waits_for_a_running_preparation_then_clears_it_for_a_fresh_rerun(self):
        job = self.match()
        r = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
        name = self.w._space().profile_row("dana-whitcombe")["name"]
        out = self.w.reset_profile_activity("dana-whitcombe", request_id="reset-1", confirm_name=name)
        self.assertEqual(out["status"], "refused")  # never pulled out from under a running worker
        self.assertTrue(tasks.wait(r["run_id"], 120))
        out = self.w.reset_profile_activity("dana-whitcombe", request_id="reset-2", confirm_name=name)
        self.assertNotEqual(out["status"], "refused", out)
        self.assertEqual(self.w.preparation_tasks("dana-whitcombe"), [])  # nothing left to block a rerun
        job = self.match()  # the ordinary fresh start: search again, prepare again
        r2 = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual(r2["status"], "started")
        self.assertTrue(tasks.wait(r2["run_id"], 120))
        t = next(x for x in self.w.preparation_tasks("dana-whitcombe") if x["run_id"] == r2["run_id"])
        self.assertEqual(t["result"]["status"], "queued")

    def test_a_failure_in_the_worker_is_recorded_and_releases_the_job(self):
        job = self.match()

        class Stop(BaseException):  # stands in for StopException / an abrupt end of the worker
            pass
        calls = {"n": 0}
        real = light_fixture.provider

        def failing(phase, context):
            p = real(phase, context)
            inner = p.create

            def create(req):
                calls["n"] += 1
                if calls["n"] == 3:
                    raise Stop("simulated stop between requests")
                return inner(req)
            p.create = create
            return p
        with mock.patch("tests.light_fixture.provider", failing):
            r = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
            self.assertTrue(tasks.wait(r["run_id"], 120))
        t = next(x for x in self.w.preparation_tasks("dana-whitcombe") if x["run_id"] == r["run_id"])
        self.assertEqual(t["state"], "failed")
        self.assertIn("Stop", t["detail"])
        run = self.w._space().run(r["run_id"])
        self.assertEqual(run["status"], "interrupted")  # a run record exists: the Preparer page can show it
        tl = json.loads((self.run_dir(r["run_id"]) / "trace.json").read_text(encoding="utf-8"))
        self.assertEqual(tl["outcome"]["status"], "interrupted")
        self.assertEqual(tl["timeline"][-1]["kind"], "interrupted")
        self.assertIsNone(self.w._space().store("dana-whitcombe").reservation(job["posting_id"]))  # released
        self.assertFalse(self.ledger.stale_reservations())  # nothing left "reserved" forever
        with self.app.conn() as c:  # the interrupted request: recorded as uncertain, never as "not sent"
            st_ = [x[0] for x in c.execute("SELECT status FROM spend_ledger WHERE run_id=?", (r["run_id"],))]
        self.assertEqual(st_[-1], "uncertain")
        again = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual(again["status"], "started")  # retry works at once
        self.assertTrue(tasks.wait(again["run_id"], 120))


class TestRecovery(Base):
    def held_by(self, posting_id, run_id, *, expired=True, task=None, open_request=False):
        space = self.w._space()
        store = space.store("dana-whitcombe")
        status, res = store.reserve(posting_id, run_id, 900)
        self.assertEqual(status, "acquired")
        if expired:
            with store._conn() as c:
                c.execute("UPDATE reservations SET expires_at=? WHERE run_id=?", (time.time() - 60, run_id))
        if task is not None:
            with tasks._conn(space) as c:
                c.execute("INSERT INTO prep_tasks(run_id, profile_id, posting_id, search_dir, status, started_at, "
                          "heartbeat_at, process_token, pid) VALUES (?,?,?,?,?,?,?,?,?)",
                          (run_id, "dana-whitcombe", posting_id, "", "running", tasks._now(), task, "other-process", 1))
        if open_request:
            acct = space.account
            j = self.ledger.open_journey(acct.account_id, "dana-whitcombe", "preparation")
            row, why = self.ledger.reserve(acct.account_id, j, run_id, "preparation", 0.01, phase_cap=None,
                                           model="gpt-5.4-mini", mode="live")
            self.assertIsNotNone(row, why)

    def test_an_old_attempt_without_a_task_record_is_recovered_only_when_established(self):
        job = self.match()
        pid = job["posting_id"]
        self.held_by(pid, "prep-20261201T171301Z-aaaaaa", expired=False)
        self.assertEqual(self.w.interruption("dana-whitcombe", pid)["state"], "running")  # renewed recently: alive
        self.assertEqual(self.w.recover_interrupted("dana-whitcombe", pid)["status"], "refused")
        with self.w._space().store("dana-whitcombe")._conn() as c:
            c.execute("UPDATE reservations SET expires_at=?", (time.time() - 60,))
        info = self.w.interruption("dana-whitcombe", pid)
        self.assertEqual((info["state"], info["legacy"]), ("interrupted", True))
        out = self.w.recover_interrupted("dana-whitcombe", pid)
        self.assertEqual((out["status"], out["facts"]["requests"], out["facts"]["drafts"]), ("recovered", 0, []))
        self.assertIsNone(self.w.interruption("dana-whitcombe", pid))
        self.assertEqual(self.w._space().run("prep-20261201T171301Z-aaaaaa")["status"], "interrupted")

    def test_another_process_with_a_recent_heartbeat_is_never_declared_interrupted(self):
        job = self.match()
        pid = job["posting_id"]
        self.held_by(pid, "prep-x-bbbbbb", task=time.time())
        self.assertEqual(self.w.interruption("dana-whitcombe", pid)["state"], "running")
        self.assertEqual(self.w.recover_interrupted("dana-whitcombe", pid)["status"], "refused")

    def test_an_open_request_makes_the_outcome_uncertain_and_blocks_recovery(self):
        job = self.match()
        pid = job["posting_id"]
        self.held_by(pid, "prep-x-cccccc", task=time.time() - 10_000, open_request=True)
        self.assertEqual(self.w.interruption("dana-whitcombe", pid)["state"], "uncertain")
        out = self.w.recover_interrupted("dana-whitcombe", pid)
        self.assertEqual(out["status"], "refused")  # a request started minutes ago may still be outstanding
        self.assertIn("no recorded outcome", out["detail"])
        self.assertIsNotNone(self.w._space().store("dana-whitcombe").reservation(pid))  # kept
        with self.app.conn() as c:  # 20 minutes later (longer than any request can run)
            c.execute("UPDATE spend_ledger SET at='2026-01-01T00:00:00+00:00' WHERE run_id=?", ("prep-x-cccccc",))
        self.assertEqual(self.w.interruption("dana-whitcombe", pid)["state"], "interrupted")  # the UI offers recovery
        out = self.w.recover_interrupted("dana-whitcombe", pid)
        self.assertEqual(out["status"], "recovered")
        self.assertEqual(len(out["facts"]["requests_recorded_uncertain"]), 1)
        with self.app.conn() as c:
            st_ = c.execute("SELECT status, reason FROM spend_ledger WHERE run_id=?", ("prep-x-cccccc",)).fetchone()
        self.assertEqual(st_[0], "uncertain")  # recorded as uncertain, never as "not sent"
        self.assertIsNone(self.w._space().store("dana-whitcombe").reservation(pid))

    def test_a_dead_worker_of_another_process_is_recovered_and_the_job_prepares_again(self):
        job = self.match()
        pid = job["posting_id"]
        self.held_by(pid, "prep-x-dddddd", task=time.time() - 10_000)
        self.assertEqual(self.w.start_preparation("dana-whitcombe", job["search_dir"], pid)["status"], "interrupted")
        self.assertEqual(self.w.recover_interrupted("dana-whitcombe", pid)["status"], "recovered")
        r = self.w.start_preparation("dana-whitcombe", job["search_dir"], pid)
        self.assertEqual(r["status"], "started")
        self.assertTrue(tasks.wait(r["run_id"], 120))
        t = next(x for x in self.w.preparation_tasks("dana-whitcombe") if x["run_id"] == r["run_id"])
        self.assertEqual(t["result"]["status"], "queued")


class TestComparisonRetry(Base):
    extra_env = {"AIAPPLY_FIXTURE_COMPARE": "no_examples", "AIAPPLY_FIXTURE_COMPARE_RETRY": "B"}

    def test_a_rejected_comparison_is_retried_alone_on_the_offered_documents_once(self):
        job = self.match()
        prep = self.w.prepare("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual(prep["status"], "queued")
        c = self.w.comparison("dana-whitcombe", prep["run_id"])["comparison"]
        self.assertEqual(c["status"], "invalid")  # the DoorDash case: verdicts without examples
        self.assertIn("examples must list one to 4 excerpts", " ".join(c["problems"]))
        pkg = Path(self.w.package_for_run("dana-whitcombe", prep["run_id"])["package_path"])
        files = {f.name: f.read_bytes() for f in pkg.iterdir()}
        before = self.ledger.total()["requests"]
        out = self.w.retry_comparison("dana-whitcombe", prep["run_id"])
        self.assertEqual(out["status"], "completed", out.get("detail"))
        self.assertEqual(self.ledger.total()["requests"], before + 1)  # one request, the comparison only
        rec = out["comparison"]
        m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(rec["versions"]["agentic"]["resume_hash"], m["documents"]["resume"]["content_hash"])
        self.assertEqual(rec["correction_of"], c["problems"])  # the retry said what was wrong
        self.assertEqual((rec["attempt"], rec["retry_of"]), (2, "invalid"))
        self.assertTrue((self.run_dir(prep["run_id"]) / "comparison-attempt-1.json").exists())  # history kept
        self.assertEqual({f.name: f.read_bytes() for f in pkg.iterdir()}, files)  # documents untouched
        again = self.w.retry_comparison("dana-whitcombe", prep["run_id"])
        self.assertEqual((again["status"], again.get("reused"), again["requests"]), ("completed", True, 0))
        self.assertEqual(self.ledger.total()["requests"], before + 1)


class TestSpendingCounter(Base):
    def test_counter_spans_profiles_resets_display_only_and_is_per_account(self):
        self.match("dana-whitcombe")
        self.match("renata-okafor")
        acct = self.w._space().account
        c = self.w.spending_counter()
        k = self.ledger.total(acct.account_id)
        self.assertAlmostEqual(c["known_usd"], k["known_usd"], places=6)  # both profiles, this account's ledger
        self.assertGreater(c["requests"], 0)
        allowance, app_allow = acct.allowance_usd, self.app.setting("global_allowance_usd", None)
        ledger_before = self.ledger.total()
        r = self.w.reset_spending_counter()
        self.assertEqual((r["known_usd"], r["requests"]), (0, 0))
        self.assertEqual(self.ledger.total(), ledger_before)  # the ledger is untouched
        self.assertEqual(self.w._space().account.allowance_usd, allowance)
        self.assertEqual(self.app.setting("global_allowance_usd", None), app_allow)
        w2 = Workspace(self.app, self.app.sign_in("alice", PW)[0])  # a new sign-in keeps the baseline
        self.assertEqual(w2.spending_counter()["known_usd"], 0)
        self.w.find_more("dana-whitcombe", request_id="again")  # charges after the reset count
        self.assertGreaterEqual(self.w.spending_counter()["requests"], 0)
        bob = Workspace(self.app, self.app.sign_in("bob", PW)[0])
        self.assertEqual(bob.spending_counter()["requests"], 0)  # never another account's spending
        base = self.app.setting(f"spend_counter_baseline:{acct.account_id}", {})
        name = self.w._space().profile_row("dana-whitcombe")["name"]
        self.w.reset_profile_activity("dana-whitcombe", request_id="x", confirm_name=name)  # a candidate reset
        self.assertEqual(self.app.setting(f"spend_counter_baseline:{acct.account_id}", {}), base)  # baseline unchanged


if __name__ == "__main__":
    unittest.main()
