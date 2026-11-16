"""Persistent job history (M3). Real SQLite files in a temp directory; a new HistoryStore
object stands in for a process restart. Scout/Preparer choices are SCRIPTED.
"""

import json
from contextlib import closing
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from aiapply import workflow as wf
from aiapply.history import HistoryStore
from aiapply.scout.agent import load_scenario, run_scout
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests.preparer_fixtures import load_script

POSTING = "jp-2026-0388"


def s(tool, **a):
    return {"agent": "scout", "call": tool, "arguments": {**a, "why": f"SCRIPTED: {tool}"}}


class StoreCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "history.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def store(self):  # a fresh object = a fresh process's view of the same file
        return HistoryStore(self.db)

    def workflow(self, script, scenario="strong-fit-0388", **kw):
        out = Path(self.tmp.name) / f"run-{len(list(Path(self.tmp.name).glob('run-*')))}"
        return wf.run_workflow(load_scenario(scenario), ScriptedProvider(script), Budget(0.15), out_dir=out,
                               store=self.store(), **kw)


class TestDiscoveryVsDisposition(StoreCase):
    def test_seen_is_not_a_disposition(self):
        st = self.store()
        st.upsert_seen("greenhouse:acme:1", {"title": "Ops Analyst"}, "r1")
        h = st.history("greenhouse:acme:1")
        self.assertEqual((h["state"], h["suppresses_new_package"]), ("discovered", False))

    def test_run_that_stops_before_assessment_does_not_hide_the_job(self):
        steps = [s("search_postings", employer="Brightwater Home Goods", keywords="")]
        run_scout(load_scenario("strong-fit-0388"), ScriptedProvider(steps), Budget(0.10), store=self.store(), max_steps=1)
        run2 = run_scout(load_scenario("strong-fit-0388"), ScriptedProvider(steps), Budget(0.10), store=self.store(), max_steps=1)
        row = run2.trace["steps"][0]["observation"]["results"][0]
        self.assertEqual((row["posting_id"], row["previously_reviewed"]), (POSTING, False))
        self.assertEqual(self.store().job(POSTING)["state"], "discovered")

    def test_rename_keeps_identity_and_is_recorded(self):
        st = self.store()
        st.upsert_seen("lever:acme:abc", {"title": "Ops Analyst"}, "r1")
        self.store().upsert_seen("lever:acme:abc", {"title": "Operations Analyst II"}, "r2")
        h = self.store().history("lever:acme:abc")
        self.assertEqual(h["events_newest_first"][0]["kind"], "renamed")
        self.assertEqual(self.store().job("lever:acme:abc")["title"], "Operations Analyst II")


class TestAcrossRuns(StoreCase):
    def test_rejection_suppresses_next_handoff_with_reason(self):
        read = [s("read_posting", posting_id=POSTING), s("get_candidate_evidence", evidence_ids=[])]
        run_scout(load_scenario("strong-fit-0388"), ScriptedProvider(read + [s(
            "record_rejection", posting_id=POSTING, requirements=[], reason="SCRIPTED: not a fit")]), Budget(0.10), store=self.store())
        handoff = load_script("strong_fit_e2e.json")[3]
        run2 = run_scout(load_scenario("strong-fit-0388"), ScriptedProvider(read + [handoff] * 3), Budget(0.10), store=self.store())
        refused = run2.trace["steps"][2]["observation"]
        self.assertIn("already rejected", json.dumps(refused))
        self.assertIn("SCRIPTED: not a fit", json.dumps(refused))

    def test_duplicate_after_restart_finds_existing_package(self):
        first = self.workflow(load_script("strong_fit_e2e.json"))
        self.assertEqual(first.status, "queued")
        # "Restart": new store object; same database file.
        second_script = [s("search_postings", employer="Brightwater Home Goods", keywords=""),
                         s("check_history", posting_id=POSTING), s("read_posting", posting_id=POSTING),
                         load_script("strong_fit_e2e.json")[3],
                         s("record_rejection", posting_id=POSTING, requirements=[], reason="SCRIPTED: already queued")]
        second = self.workflow(second_script)
        steps = {e["seq"]: e for e in second.trace["timeline"]}
        search = next(e for e in second.trace["timeline"] if e.get("tool") == "search_postings" and e["kind"] == "observation")
        self.assertEqual(search["result"]["results"][0]["last_disposition"], "awaiting_review")
        hist = next(e for e in second.trace["timeline"] if e.get("tool") == "check_history" and e["kind"] == "observation")
        q = hist["result"]["database"]["queue_entry"]
        self.assertTrue(q["package_usable"])
        self.assertEqual(q["run_id"], first.run_id)
        handoff = next(e for e in second.trace["timeline"] if e.get("tool") == "handoff_to_preparer" and e["kind"] == "observation")
        self.assertIn("already awaiting_review", json.dumps(handoff["result"]))
        self.assertEqual(second.handoffs, 0)
        # The agent's rejection could not overwrite the queued state.
        self.assertEqual(self.store().job(POSTING)["state"], "awaiting_review")
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM queue").fetchone()[0], 1)
        self.assertTrue(any(e["kind"] == "history_lookup" and e["actor"] == "database lookup" for e in steps.values()))

    def test_return_and_clarification_reasons_are_kept(self):
        st = self.store()
        st.set_state("jp-2026-0342", "returned_by_preparer", "SAS requirement not established", "r1", {"gap_requirement": "SAS"})
        st.set_state("jp-2026-0451", "clarification_requested", "Did you earn the Tableau certification?", "r2")
        h1, h2 = self.store().history("jp-2026-0342"), self.store().history("jp-2026-0451")
        self.assertEqual(h1["state_reason"], "SAS requirement not established")
        self.assertEqual(h1["events_newest_first"][0]["gap_requirement"], "SAS")
        self.assertEqual(h2["state_reason"], "Did you earn the Tableau certification?")
        self.assertFalse(h1["suppresses_new_package"] or h2["suppresses_new_package"])


class TestHumanStates(StoreCase):
    def test_approval_and_applied_are_human_only_and_distinct(self):
        st = self.store()
        with self.assertRaises(PermissionError):
            st.set_state("x", "approved", "agent tried", "r1")
        with self.assertRaises(PermissionError):
            st.set_state("x", "applied_confirmed", "agent tried", "r1")
        st.mark_approved("x", "candidate")
        self.assertEqual(st.job("x")["state"], "approved")
        st.mark_applied_confirmed("x", "candidate", "submitted on the employer site")
        self.assertEqual(st.job("x")["state"], "applied_confirmed")

    def test_reading_a_package_never_marks_applied(self):
        first = self.workflow(load_script("strong_fit_e2e.json"))
        entry = self.store().queue_entry(POSTING)
        pkg = Path(entry["package_dir"])
        pkg = pkg if pkg.is_absolute() else Path(wf.REPO_ROOT) / pkg
        for f in pkg.iterdir():  # "download" every file
            f.read_bytes()
        self.assertEqual(self.store().job(POSTING)["state"], "awaiting_review")
        self.assertEqual(first.result["documents"]["resume"]["version"], "resume-v1")


class TestQueueIntegrity(StoreCase):
    def _fake_package(self, name):
        d = Path(self.tmp.name) / name
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({"n": name}), encoding="utf-8")
        return d

    def test_overlapping_attempts_queue_exactly_once(self):
        a, b = self._fake_package("pkg-a"), self._fake_package("pkg-b")
        barrier, results = threading.Barrier(2), {}

        def attempt(name, pkg):
            st = HistoryStore(self.db)
            barrier.wait()
            results[name] = st.try_queue("greenhouse:acme:9", run_id=name, package_dir=pkg, resume_version="resume-v1",
                                         cover_letter_version="cover_letter-v1", availability=None)[0]

        threads = [threading.Thread(target=attempt, args=(n, p)) for n, p in (("run-a", a), ("run-b", b))]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(results.values()), ["duplicate", "queued"])
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM queue").fetchone()[0], 1)

    def test_missing_package_is_never_registered(self):
        with self.assertRaises(FileNotFoundError):
            self.store().try_queue("x", run_id="r", package_dir=Path(self.tmp.name) / "nope", resume_version="v",
                                   cover_letter_version="v", availability=None)
        self.assertIsNone(self.store().queue_entry("x"))

    def test_failed_db_write_sets_package_aside_and_job_is_not_prepared(self):
        with mock.patch.object(HistoryStore, "try_queue", side_effect=sqlite3.OperationalError("disk I/O error")):
            run = self.workflow(load_script("strong_fit_e2e.json") + [{"agent": "preparer", "raise": "script end"}])
        self.assertNotEqual(run.status, "queued")
        self.assertIsNone(self.store().queue_entry(POSTING))
        self.assertNotEqual(self.store().job(POSTING)["state"], "awaiting_review")
        prep_dir = run.out_dir / "preparer-1"
        self.assertFalse((prep_dir / "package").exists())
        aside = list(prep_dir.glob("package-NOT-QUEUED-*"))
        self.assertEqual(len(aside), 1)
        self.assertIn("NOT queued", (aside[0] / "NOT_QUEUED.txt").read_text(encoding="utf-8"))

    def test_interrupted_package_write_leaves_no_package_and_no_queue_row(self):
        from aiapply.preparer import tools as ptools
        real = ptools.shutil.copyfile
        calls = {"n": 0}

        def flaky(*a, **k):
            calls["n"] += 1
            if calls["n"] == 2:
                raise OSError("simulated crash while writing the package")
            return real(*a, **k)

        with mock.patch.object(ptools.shutil, "copyfile", side_effect=flaky):
            with self.assertRaises(OSError):
                self.workflow(load_script("strong_fit_e2e.json"))
        runs = sorted(Path(self.tmp.name).glob("run-*"))
        self.assertFalse((runs[-1] / "preparer-1" / "package").exists())
        self.assertIsNone(self.store().queue_entry(POSTING))
        self.assertNotEqual(self.store().job(POSTING)["state"], "awaiting_review")


if __name__ == "__main__":
    unittest.main()
