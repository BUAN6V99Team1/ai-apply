"""M4 workspace: explicit discovery and selected-job preparation (offline; SCRIPTED provider doubles).

The model's choices here are written by aiapply/samples.py; the tools, job history, reservations, renderer,
judge validation, and release checks are the real code. No test calls a model or needs an API key.
"""

import dataclasses
import json
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path

from aiapply import workspace as ws
from aiapply.candidates import Candidate, get_candidate, list_candidates, validate_upload
from aiapply.evidence import REPO_ROOT, parse_profile
from aiapply.history import HistoryStore
from aiapply.samples import discovery_script, preparation_script
from aiapply.scout.provider import ScriptedProvider

DANA, PRIYA, MARCUS = (get_candidate(c) for c in ("dana-whitcombe", "priya-raman", "marcus-oyelaran"))


class LiveBilledDouble(ScriptedProvider):
    """TEST DOUBLE: scripted responses whose placeholder usage is charged as if live, to test the shared allowance."""
    mode = "live"
    legacy_judge_fixture = True  # its scripted judge outputs predate the coverage contract


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.db = self.root / "history.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def store(self, candidate="dana-whitcombe"):
        return HistoryStore(self.db, candidate=candidate)

    def search(self, cand, provider=None, **kw):
        return ws.run_discovery(cand, provider or ScriptedProvider(discovery_script(cand)), store=self.store(cand.candidate_id),
                                out_root=self.root, as_of="2026-11-16", **kw)

    def prepare(self, search, cand, pid, provider=None, **kw):
        return ws.prepare_selected(search.out_dir if hasattr(search, "out_dir") else search, pid, cand,
                                   provider if provider is not None else ScriptedProvider(preparation_script(cand, pid)),
                                   store=self.store(cand.candidate_id), as_of="2026-11-16", **kw)


class TestDiscoveryOnly(Base):
    def test_find_jobs_makes_no_preparer_or_judge_request_and_writes_no_documents(self):
        p = ScriptedProvider(discovery_script(DANA))
        s = self.search(DANA, p)
        self.assertEqual(s.status, "search_finished")
        self.assertTrue(p.requests and all("Opportunity Scout" in r["instructions"][:80] for r in p.requests))
        self.assertEqual((s.trace["outcome"]["preparer_requests"], s.trace["outcome"]["judge_requests"]), (0, 0))
        self.assertFalse(list(s.out_dir.rglob("*.pdf")))
        self.assertFalse(list(s.out_dir.glob("prep-*")))
        st = self.store()
        self.assertTrue(all(st.reservation(r["posting_id"]) is None for r in s.results))
        recs = [r for r in s.results if r["disposition"] == "recommended"]
        self.assertEqual([r["posting_id"] for r in recs], ["jp-2026-0388", "jp-2026-0463"])
        for r in recs:  # each recommendation is a selectable saved brief
            brief = json.loads((s.out_dir / r["brief_file"]).read_text(encoding="utf-8"))["brief"]
            self.assertEqual((brief["posting_id"], brief["profile_version"]), (r["posting_id"], DANA.profile.version))
            self.assertTrue(r["fit_reason"])
        self.assertEqual(len(s.searched), 5)

    def test_fewer_than_ten_and_none(self):
        self.assertEqual(sum(r["disposition"] == "recommended" for r in self.search(PRIYA).results), 1)
        steps = [x for x in discovery_script(PRIYA) if x["call"] != "recommend_posting"]
        idx = next(i for i, x in enumerate(steps) if x["call"] == "read_posting"
                   and x["arguments"]["posting_id"] == "jp-2026-0317")
        steps.insert(idx + 1, {"agent": "scout", "call": "skip_posting", "arguments": {
            "posting_id": "jp-2026-0317", "requirements": [], "reason": "SCRIPTED: no match", "why": "SCRIPTED"}})
        s = ws.run_discovery(PRIYA, ScriptedProvider(steps), store=self.store("priya-raman").for_candidate("priya-x"),
                             out_root=self.root)
        self.assertEqual((s.status, sum(r["disposition"] == "recommended" for r in s.results)), ("search_finished", 0))
        self.assertEqual(len(s.searched), 5)  # what was searched stays inspectable

    def test_result_limit_is_enforced_in_code(self):
        s = self.search(DANA, max_results=1)
        self.assertEqual((s.status, [r["disposition"] for r in s.results]), ("search_complete", ["recommended"]))

    def test_question_is_inline_and_blocks_only_that_job(self):
        s = self.search(DANA)
        row = next(r for r in s.results if r["posting_id"] == "jp-2026-0451")
        self.assertEqual(row["disposition"], "needs_answer")
        self.assertIn("Tableau", row["question"])
        p = ScriptedProvider([])
        r = self.prepare(s, DANA, "jp-2026-0451", p)
        self.assertEqual((r.status, len(p.requests)), ("needs_answer", 0))
        st = self.store()
        self.assertTrue(st.record_answer("jp-2026-0451", "No, I have not taken the exam."))
        self.assertEqual(st.clarification("jp-2026-0451")["answer"], "No, I have not taken the exam.")
        self.assertIsNone(self.store("priya-raman").clarification("jp-2026-0451"))
        again = self.search(DANA)  # a second question about the same posting is refused for this candidate
        refused = [e for e in again.trace["timeline"] if e.get("kind") == "observation" and e.get("tool") == "ask_candidate"]
        self.assertFalse(refused[0]["ok"])
        self.assertIn("No, I have not taken the exam.", json.dumps(refused[0]["result"]))

    def test_shared_allowance_is_not_reset_between_buttons_and_stops_gracefully(self):
        s = self.search(DANA, LiveBilledDouble(discovery_script(DANA)))
        spent = s.allowance.phases[0]["known_usd"]
        self.assertGreater(spent, 0)
        self.assertLessEqual(s.trace["budget"]["limit_usd"], ws.DISCOVERY_SHARE_USD)
        r = self.prepare(s, DANA, "jp-2026-0388", LiveBilledDouble(preparation_script(DANA, "jp-2026-0388")))
        self.assertEqual(r.status, "queued")
        self.assertAlmostEqual(r.trace["budget"]["limit_usd"], round(ws.JOURNEY_LIMIT_USD - spent, 6), places=6)
        saved = json.loads((s.out_dir / "allowance.json").read_text(encoding="utf-8"))
        self.assertEqual([p["phase"] for p in saved["phases"]], ["discovery", "preparation"])
        tiny = ws.run_discovery(DANA, LiveBilledDouble(discovery_script(DANA)), store=self.store().for_candidate("d2"),
                                out_root=self.root, allowance=ws.Allowance(limit_usd=0.01))
        self.assertEqual((tiny.status, tiny.stop_reason), ("stopped", "budget_exhausted"))
        self.assertTrue((tiny.out_dir / "results.json").exists())


class TestIsolationAndDuplicates(Base):
    def test_one_candidates_decisions_do_not_affect_another(self):
        self.search(DANA)  # Dana's search skips (rejects) jp-2026-0317
        self.assertEqual(self.store().job("jp-2026-0317")["state"], "rejected")
        s = self.search(PRIYA)
        self.assertEqual(next(r for r in s.results if r["posting_id"] == "jp-2026-0317")["disposition"], "recommended")
        self.assertEqual(self.prepare(s, PRIYA, "jp-2026-0317").status, "queued")
        self.assertIsNone(self.store().queue_entry("jp-2026-0317"))
        self.assertEqual([q["identity"] for q in self.store("priya-raman").queued_packages()], ["jp-2026-0317"])
        self.assertEqual(self.store("marcus-oyelaran").queued_packages(), [])

    def test_search_of_another_candidate_cannot_be_prepared(self):
        s = self.search(DANA)
        r = ws.prepare_selected(s.out_dir, "jp-2026-0388", PRIYA, ScriptedProvider([]), store=self.store("priya-raman"))
        self.assertEqual(r.status, "refused")

    def test_double_click_starts_one_run(self):
        s = self.search(DANA)
        gate, release = threading.Event(), threading.Event()

        class Slow(ScriptedProvider):
            def create(self, request):
                gate.set()
                release.wait(30)
                return super().create(request)

        first = Slow(preparation_script(DANA, "jp-2026-0388"))
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("a", self.prepare(s, DANA, "jp-2026-0388", first)))
        t.start()
        gate.wait(30)
        second = ScriptedProvider(preparation_script(DANA, "jp-2026-0388"))
        b = self.prepare(s, DANA, "jp-2026-0388", second)
        release.set()
        t.join(60)
        self.assertEqual((b.status, len(second.requests)), ("in_progress", 0))
        self.assertEqual(out["a"].status, "queued")
        # a second process (separate lock) is stopped by the database reservation instead
        st = self.store()
        status, res = st.reserve("jp-2026-0463", "other-process")
        third = ScriptedProvider(preparation_script(DANA, "jp-2026-0388"))
        self.assertEqual(self.prepare(s, DANA, "jp-2026-0463", third).status, "in_progress")
        self.assertEqual(len(third.requests), 0)


class TestReuseAndPurge(Base):
    def test_generate_reopen_purge_regenerate(self):
        s = self.search(DANA)
        first = self.prepare(s, DANA, "jp-2026-0388")
        self.assertEqual(first.status, "queued")
        # "restart": a new store object and a refreshed search; nothing is regenerated
        fresh = HistoryStore(self.db, candidate="dana-whitcombe")
        s2 = ws.run_discovery(DANA, ScriptedProvider(discovery_script(DANA)), store=fresh, out_root=self.root)
        row = next(r for r in s2.results if r["posting_id"] == "jp-2026-0388")
        self.assertEqual(row["already_prepared"]["run_id"], first.trace["workflow_run_id"])
        p = ScriptedProvider([])
        reopened = ws.prepare_selected(s2.out_dir, "jp-2026-0388", DANA, p, store=fresh)
        self.assertEqual((reopened.status, len(p.requests)), ("existing_package", 0))
        self.assertEqual(reopened.package_dir, first.package_dir)
        spend_before = fresh.spend_summary()
        allowance_before = (s.out_dir / "allowance.json").read_text(encoding="utf-8")
        plan = ws.purge_plan(fresh, "jp-2026-0388")
        self.assertEqual((plan["candidate"], plan["title"]), ("dana-whitcombe", "Operations Analyst II"))
        stale = ws.purge_run(fresh, "jp-2026-0388", "some-older-run", plan["manifest_sha256"], self.root)
        self.assertEqual(stale.status, "stale")
        purged = ws.purge_run(fresh, "jp-2026-0388", plan["run_id"], plan["manifest_sha256"], self.root)
        self.assertEqual(purged.status, "purged")
        self.assertFalse(Path(plan["run_dir"]).exists())
        self.assertTrue((s.out_dir / "results.json").exists())  # the search itself is kept
        self.assertEqual(fresh.spend_summary(), spend_before)  # no refund
        self.assertEqual((s.out_dir / "allowance.json").read_text(encoding="utf-8"), allowance_before)
        self.assertIsNone(fresh.queue_entry("jp-2026-0388"))
        again = ScriptedProvider(preparation_script(DANA, "jp-2026-0388"))
        regen = ws.prepare_selected(s2.out_dir, "jp-2026-0388", DANA, again, store=fresh)
        self.assertEqual(regen.status, "queued")
        self.assertNotEqual(regen.trace["workflow_run_id"], first.trace["workflow_run_id"])
        self.assertEqual(len(list(s2.out_dir.glob("prep-*"))), 1)  # exactly one new run

    def test_purge_is_scoped_and_keeps_human_history(self):
        sd, sp = self.search(DANA), self.search(PRIYA)
        self.prepare(sd, DANA, "jp-2026-0388")
        priya_pkg = self.prepare(sp, PRIYA, "jp-2026-0317").package_dir
        st = self.store()
        st.mark_applied_confirmed("jp-2026-0388", "candidate", "applied on the employer site")
        plan = ws.purge_plan(st, "jp-2026-0388")
        self.assertEqual(ws.purge_run(st, "jp-2026-0388", plan["run_id"], plan["manifest_sha256"], self.root).status, "purged")
        self.assertEqual(st.job("jp-2026-0388")["state"], "applied_confirmed")
        self.assertTrue(priya_pkg.exists())
        evidence_pkg = REPO_ROOT / "evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/preparer-1/package"
        self.assertTrue((evidence_pkg / "resume.pdf").exists())

    def test_purge_refuses_active_runs_and_paths_outside_the_workspace(self):
        s = self.search(DANA)
        self.prepare(s, DANA, "jp-2026-0388")
        st = self.store()
        plan = ws.purge_plan(st, "jp-2026-0388")
        other_root = self.root / "somewhere-else"
        self.assertEqual(ws.purge_run(st, "jp-2026-0388", plan["run_id"], plan["manifest_sha256"], other_root).status,
                         "refused")
        with closing(sqlite3.connect(self.db)) as c:  # an active reservation (a run in progress)
            c.execute("INSERT INTO reservations VALUES ('dana-whitcombe','jp-2026-0388','r','t',?,?)",
                      (time.time(), time.time() + 3600))
            c.commit()
        self.assertEqual(ws.purge_run(st, "jp-2026-0388", plan["run_id"], plan["manifest_sha256"], self.root).status,
                         "active")
        self.assertTrue(Path(plan["run_dir"]).exists())

    def test_changed_evidence_keeps_the_older_package(self):
        s = self.search(DANA)
        old = self.prepare(s, DANA, "jp-2026-0388")
        text = (REPO_ROOT / "data/candidate/synthetic_candidate.md").read_text(encoding="utf-8")
        edited = text.replace("Answered ad hoc data requests", "Answered ad hoc SQL data requests")
        dana2 = dataclasses.replace(DANA, profile=parse_profile(edited))
        self.assertNotEqual(dana2.profile.version, DANA.profile.version)
        s2 = ws.run_discovery(dana2, ScriptedProvider(discovery_script(dana2)), store=self.store(), out_root=self.root)
        r = ws.prepare_selected(s2.out_dir, "jp-2026-0388", dana2, ScriptedProvider([]), store=self.store())
        self.assertEqual(r.status, "changed")
        self.assertIn("evidence changed", r.detail)
        r2 = ws.prepare_selected(s2.out_dir, "jp-2026-0388", dana2, ScriptedProvider(preparation_script(dana2, "jp-2026-0388")),
                                 store=self.store(), new_version=True)
        self.assertEqual(r2.status, "queued")
        self.assertTrue(old.package_dir.exists())
        self.assertEqual(self.store().superseded("jp-2026-0388")[0]["run_id"], old.trace["workflow_run_id"])
        # a search made with the old profile can no longer be prepared
        stale = ws.prepare_selected(s.out_dir, "jp-2026-0463", dana2, ScriptedProvider([]), store=self.store())
        self.assertEqual(stale.status, "refused")
        self.assertIn("profile changed", stale.detail)


class TestHandoffAndReturn(Base):
    def test_preparer_receives_the_saved_brief_and_a_return_resumes_the_scout(self):
        s = self.search(DANA)
        prep = [{"agent": "preparer", "call": "read_posting", "arguments": {"posting_id": "jp-2026-0463", "why": "SCRIPTED"}},
                {"agent": "preparer", "call": "return_to_scout", "arguments": {
                    "reason": "SCRIPTED: planted gap check", "gap_requirement": "2+ years", "evidence_refs": [], "why": "S"}},
                {"agent": "scout", "call": "skip_posting", "arguments": {
                    "posting_id": "jp-2026-0463", "requirements": [], "reason": "SCRIPTED: returned by the Preparer",
                    "why": "SCRIPTED"}},
                {"agent": "scout", "call": "finish_search", "arguments": {"summary": "SCRIPTED", "why": "S"}}]
        p = ScriptedProvider(prep)
        r = self.prepare(s, DANA, "jp-2026-0463", p)
        self.assertEqual(r.status, "returned_to_scout")
        events = r.trace["timeline"]
        self.assertEqual(events[0]["seq"], r.trace["first_event"])  # numbering continues from the search
        handoff = next(e for e in events if e["kind"] == "handoff")
        self.assertEqual((handoff["selected_by"], handoff["brief"]["posting_id"]), ("candidate", "jp-2026-0463"))
        self.assertIn('"posting_id": "jp-2026-0463"', p.requests[0]["input"][0]["content"])
        self.assertEqual(r.trace["outcome"]["scout_after_return"]["new_disposition"], "skipped")
        results = json.loads((s.out_dir / "results.json").read_text(encoding="utf-8"))["results"]
        self.assertEqual(next(x for x in results if x["posting_id"] == "jp-2026-0463")["disposition"], "skipped")
        self.assertIsNone(self.store().reservation("jp-2026-0463"))


class TestCandidates(unittest.TestCase):
    def test_three_distinct_synthetic_profiles(self):
        cs = list_candidates()
        self.assertGreaterEqual(len(cs), 3)
        self.assertEqual(cs[0].profile.version, "pv-5f521747eb3980cd")
        self.assertEqual(len({c.profile.version for c in cs}), len(cs))
        for c in cs:
            self.assertNotIn(c.profile.contact["Name"], json.dumps(c.profile.evidence_for_model()))

    def test_upload_validation_is_actionable(self):
        ok = validate_upload("me.md", (REPO_ROOT / "data/candidate/profiles/priya_raman.md").read_bytes())
        self.assertTrue(ok.ok and ok.candidate.uploaded and ok.candidate.candidate_id.startswith("upload-"))
        self.assertNotIn("Priya Raman", json.dumps(ok.candidate.profile.evidence_for_model()))
        # Ordinary files are read without AI Apply's headings (aiapply/ingest.py); a file with nothing to search on
        # is refused with a plain next step, never a request to learn the internal schema.
        entry = "job, project, or education entry"
        cases = {"x.pdf": (b"## Skills\n", "This PDF could not be read"),  # PDFs are read since 2026-11-30
                 "x.docx": (b"PK", "not a .md, .txt or .pdf"),
                 "a.md": (b"## Hobbies\n\n- chess\n", entry),
                 "b.md": (b"# My resume\n\n## Skills\n- **A:** b\n", entry),
                 "c.md": (b"## Contact\n\n- Name: A B\n\n## Skills\n\n- **A:** b\n", entry),
                 "e.md": (b"\xff\xfe\x00", "UTF-8")}
        for name, (data, hint) in cases.items():
            r = validate_upload(name, data)
            self.assertFalse(r.ok, name)
            self.assertIn(hint, " ".join(r.errors), name)
        minimal = validate_upload("d.txt", "## Contact\n\n- Name: Jo Q\n\n## Work experience\n\nLed things\n".encode())
        self.assertTrue(minimal.ok)  # one job entry without our '### ' heading is still a profile
        self.assertEqual([r.title for r in minimal.candidate.profile.records], ["Led things"])


class TestLegacyHistory(unittest.TestCase):
    def test_pre_candidate_rows_are_assigned_to_dana(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "h.sqlite3"
            with closing(sqlite3.connect(db)) as c:
                c.executescript("""
                    CREATE TABLE jobs (identity TEXT PRIMARY KEY, provider TEXT, board TEXT, source_posting_id TEXT,
                      employer TEXT, title TEXT, location TEXT, posting_url TEXT, application_url TEXT, first_seen_at TEXT,
                      last_seen_at TEXT, state TEXT NOT NULL DEFAULT 'discovered', state_reason TEXT, state_at TEXT,
                      state_run_id TEXT);
                    CREATE TABLE job_events (id INTEGER PRIMARY KEY AUTOINCREMENT, identity TEXT NOT NULL, at TEXT NOT NULL,
                      run_id TEXT, kind TEXT NOT NULL, detail TEXT);
                    INSERT INTO jobs(identity, state, state_reason) VALUES ('jp-2026-0317', 'rejected', 'old');
                    INSERT INTO job_events(identity, at, kind) VALUES ('jp-2026-0317', 'then', 'rejected');""")
                c.commit()
            dana = HistoryStore(db)
            self.assertEqual(dana.job("jp-2026-0317")["state"], "rejected")
            self.assertEqual(len(dana.history("jp-2026-0317")["events_newest_first"]), 1)
            self.assertIsNone(dana.for_candidate("priya-raman").job("jp-2026-0317"))
            with closing(sqlite3.connect(db)) as c:
                self.assertIn("dana-whitcombe", c.execute("SELECT value FROM meta").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
