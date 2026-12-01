"""Evidence reaching the documents, date reasoning, invalid reviews, and resetting the demo candidates (INC-021).

Live 2026-12-01: (1) an uploaded-profile résumé used one role and one degree on half a page: the Preparer saw only the
lightweight Scout's four references and was never shown the other records; an education entry was refused for lacking
a bullet, so filler was written. (2) Priya Raman: the Judge and the comparison had no run date, so "June 2020 –
Present" did not establish six years; a rejected (invalid) review's findings reached the Preparer, which removed a
supported claim. All offline: fixture profiles, scripted model, no key.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiapply.dates import experience_facts, parse_range
from aiapply.evidence import load_profile, parse_profile
from aiapply.postings import load_posting
from aiapply.preparer.render import ReportLabRenderer, page_use
from aiapply.preparer.tools import PreparerWorld
from tests.preparer_fixtures import COMPACT_RESUME, ONE_PAGE_LETTER, PV, brief_for

PW = "correct horse battery staple 42"


def world(tmp, profile=None, as_of="2026-12-01"):
    return PreparerWorld(profile=profile or load_profile(), posting=load_posting("jp-2026-0388"), brief=brief_for(),
                         renderer=ReportLabRenderer(), out_dir=Path(tmp), as_of=as_of, run_label="SCRIPTED",
                         workflow_run_id="wf-t")


def call(w, name, **a):
    return w.execute(name, json.dumps({**a, "why": "SCRIPTED test"}))


class FakeRecord(SimpleNamespace):
    pass


class FakeProfile:
    """Just enough of a profile for the date facts: records with sections, titles and text."""

    def __init__(self, records):
        self.records = [FakeRecord(evidence_id=i, section=s, title=t, text=x) for i, s, t, x in records]

    def ref(self, rid):
        return f"pv-test:{rid}"


class TestDates(unittest.TestCase):
    PRIYA_LIKE = FakeProfile([
        ("job-01", "work", "Continuous Improvement Engineer", "- Dates: March 2022–Present; full-time."),
        ("job-02", "work", "Process Engineer", "- Dates: June 2020–February 2022; full-time."),
        ("edu-01", "education", "B.S. in Mechanical Engineering", "- University; completed May 2020."),
        ("proj-01", "project", "Capstone", "- 2019 – 2020 coursework project.")])

    def test_june_2020_to_december_2026_is_six_complete_years(self):
        f = experience_facts(self.PRIYA_LIKE, "2026-12-01")
        self.assertEqual((f["total_professional_months"], f["complete_years"]), (78, 6))
        self.assertIn("6 years 6 months", f["statement"])
        self.assertEqual(f["as_of"], "2026-12-01")

    def test_threshold_edges(self):
        self.assertEqual(experience_facts(self.PRIYA_LIKE, "2026-05-31")["complete_years"], 5)  # 71 months
        self.assertEqual(experience_facts(self.PRIYA_LIKE, "2026-06-01")["complete_years"], 6)  # 72 months

    def test_coursework_and_projects_are_not_professional_time_and_degrees_have_status(self):
        f = experience_facts(self.PRIYA_LIKE, "2026-12-01")
        self.assertEqual(len(f["roles"]), 2)
        prof = FakeProfile([("edu-01", "education", "M.S. Analytics", "- University | Expected 2026 Graduation"),
                            ("edu-02", "education", "M.S. Systems", "- University | 2018 |")])
        self.assertEqual([d["status"] for d in experience_facts(prof, "2026-12-01")["degrees"]], ["expected", "completed"])

    def test_precision_is_kept_and_overlaps_are_counted_once(self):
        r = parse_range("2016 - 2019", date(2026, 12, 1))
        self.assertEqual((r["start"], r["end"], r["approximate"]), ("2016-01", "2019-12", True))
        self.assertEqual(parse_range("June 1st 2015 – August 2022", date(2026, 12, 1))["start"], "2015-06")
        prof = FakeProfile([("job-01", "work", "A", "- Jan 2020 - Dec 2021"), ("job-02", "work", "B", "- Jan 2021 - Dec 2022")])
        f = experience_facts(prof, "2026-12-01")
        self.assertEqual((f["total_professional_months"], f["overlap_months"]), (36, 12))  # not 48


class TestReviewerInputs(unittest.TestCase):
    def test_judge_and_comparison_receive_the_same_date_context(self):
        from aiapply import comparison, judge
        prof, post = load_profile(), load_posting("jp-2026-0388")
        docs = {"resume": {"version": "resume-v1", "passages": judge.passages("resume", COMPACT_RESUME)},
                "cover_letter": {"version": "cover_letter-v1", "passages": judge.passages("cover_letter", ONE_PAGE_LETTER)}}
        jr = json.loads(judge.build_request("m", post, prof, docs, 1000, as_of="2026-12-01")["input"][0]["content"])
        pairs = {"A": {"resume": COMPACT_RESUME, "cover_letter": ONE_PAGE_LETTER},
                 "B": {"resume": COMPACT_RESUME, "cover_letter": ONE_PAGE_LETTER}}
        cr = json.loads(comparison.build_request("m", post, prof, None, pairs, as_of="2026-12-01")["input"][0]["content"])
        self.assertEqual(jr["date_context"], cr["date_context"])
        self.assertEqual(jr["date_context"]["as_of"], "2026-12-01")
        self.assertIn("Present", judge.JUDGE_INSTRUCTIONS)
        self.assertIn("shorter document is not better merely because it omits more", comparison.INSTRUCTIONS)

    def test_an_invalid_review_never_hands_its_findings_to_the_preparer(self):
        from aiapply.judge import Review
        rv = Review("r1", "invalid", {}, [{"document": "cover_letter", "issue_type": "unsupported_claim",
                                          "severity": "blocking", "explanation": "does not establish six years"}],
                    ["finding 1: excerpt 'six years' does not occur in resume-v1"], "summary")
        obs = json.dumps(rv.observation())
        self.assertNotIn("does not establish six years", obs)
        self.assertNotIn("unaccepted_output", obs)
        self.assertIn("do not change the documents because of it", obs)


class TestEvidenceToDocument(unittest.TestCase):
    def test_the_handoff_lists_the_whole_profile_beyond_the_scouts_references(self):
        from aiapply.preparer.agent import _opening_message
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            text = _opening_message(w, [])
        self.assertIn("PROFILE INDEX", text)
        for r in w.profile.records:
            self.assertIn(str(w.profile.ref(r.evidence_id)), text)
        self.assertIn("not a limit", text)
        self.assertIn("DATE FACTS", text)

    def test_education_entries_need_no_filler_bullet_but_work_entries_do(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            edu = next(r for r in w.profile.records if r.section == "education")
            res = deepcopy(COMPACT_RESUME)
            res["sections"].append({"heading": "Education", "entries": [
                {"heading": edu.title, "subheading": "", "source_ref": f"{PV}:{edu.evidence_id}", "bullets": []}]})
            self.assertTrue(call(w, "save_resume_draft", **res).ok)
            res["sections"][0]["entries"][0]["bullets"] = []
            out = call(w, "save_resume_draft", **res)
            self.assertFalse(out.ok)
            self.assertIn("needs at least one bullet", json.dumps(out.output))

    def plan(self, w, use_in_job02):
        items = [{"evidence_ref": f"{PV}:job-01", "decision": "include", "priority": 1, "reason": "core", "use_in": ["resume", "cover_letter"]},
                 {"evidence_ref": f"{PV}:job-02", "decision": "include", "priority": 2, "reason": "related", "use_in": use_in_job02}]
        return call(w, "record_evidence_plan", items=items)

    def test_planned_for_the_resume_but_absent_is_reported_and_letter_only_is_not(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            res = deepcopy(COMPACT_RESUME)
            res["summary"]["evidence_refs"] = [f"{PV}:job-01"]
            res["sections"] = [s for s in res["sections"]]
            for s in res["sections"]:
                s["entries"] = [e for e in s["entries"] if e["source_ref"].endswith("job-01")]
            res["sections"] = [s for s in res["sections"] if s["entries"]]
            for s in res["sections"]:
                for e in s["entries"]:
                    for b in e["bullets"]:
                        b["evidence_refs"] = [f"{PV}:job-01"]
            self.assertTrue(self.plan(w, ["resume"]).ok)
            self.assertTrue(call(w, "save_resume_draft", **res).ok)
            self.assertIn(f"{PV}:job-02", " ".join(w._planned_but_absent("resume-v1")))
            self.assertTrue(self.plan(w, ["cover_letter"]).ok)  # revised: used in the letter only
            self.assertEqual(w._planned_but_absent("resume-v1"), [])

    def test_an_include_item_must_say_where_it_is_used(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = self.plan(world(tmp), [])
            self.assertFalse(out.ok)
            self.assertIn("use_in", json.dumps(out.output))

    def test_a_sparse_one_page_resume_gets_feedback_listing_unused_records_without_asking_for_filler(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            res = deepcopy(COMPACT_RESUME)
            res["sections"] = res["sections"][:1]
            res["sections"][0]["entries"] = res["sections"][0]["entries"][:1]
            res["sections"][0]["entries"][0]["bullets"] = res["sections"][0]["entries"][0]["bullets"][:1]
            self.assertTrue(call(w, "save_resume_draft", **res).ok)
            out = call(w, "render_draft", version="resume-v1").output
            self.assertIn("page_use", out)
            self.assertIn("Do not add filler", out["page_use"])
            self.assertTrue(any("education" == k for k in out["not_in_resume"]))
            full = call(w, "save_resume_draft", **COMPACT_RESUME)
            self.assertTrue(full.ok)

    def test_rendered_pdf_preserves_every_draft_passage(self):
        import io
        import re
        from pypdf import PdfReader
        from aiapply.judge import passages
        with tempfile.TemporaryDirectory() as tmp:
            w = world(tmp)
            call(w, "save_resume_draft", **COMPACT_RESUME)
            call(w, "render_draft", version="resume-v1")
            pdf = w.renders["resume-v1"].pdf_path.read_bytes()
        text = re.sub(r"\s+", " ", " ".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)).lower()
        for p in passages("resume", COMPACT_RESUME):
            if p["location"].endswith("heading"):
                continue
            self.assertIn(re.sub(r"\s+", " ", p["text"]).lower()[:40], text)
        self.assertGreater(page_use(pdf), 0.3)


class TestDemoReset(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.light_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.light_fixture:sources", AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        from aiapply.accounts import AppStore
        from aiapply.ledger import Ledger
        from aiapply.live import Workspace
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-demos-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.add_account("bob", PW, "Bob")
        self.app.set_setting("paid_enabled", True)
        self.W = Workspace
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        self.ledger = Ledger(self.app)

    def test_reset_all_demos_restores_cleans_and_preserves_everything_else(self):
        from tests.test_profile_lifecycle import RESUME
        w = self.w
        chk = w.check_upload("r.txt", RESUME.encode("utf-8"))
        name = w._space().profile_row("samwise-gamgee")["name"]
        self.assertEqual(w.delete_candidate("samwise-gamgee", request_id="d1", confirm_name=name)["status"], "deleted")
        namesake = w.create_profile("Samwise Gamgee", chk.text, "r.txt", chk.original, chk.ingest)  # an uploaded namesake
        w.find_more(namesake, request_id="s-up")
        w.find_more("dana-whitcombe", request_id="s-dana")
        up_rows = len(w.rows(namesake)["rows"])
        self.assertGreater(len(w.rows("dana-whitcombe")["rows"]), 0)
        w.reset_spending_counter()
        key = f"spend_counter_baseline:{w._space().account.account_id}"
        base, ledger_before = self.app.setting(key, None), self.ledger.total()
        bob_before = [p["profile_id"] for p in self.W(self.app, self.app.sign_in("bob", PW)[0]).profiles()]
        out = w.reset_all_demos(request_id="all-1")
        self.assertEqual(out["status"], "reset", out)
        self.assertEqual(out["selected"], "samwise-gamgee")
        profiles = w.profiles()
        self.assertEqual(profiles[0]["profile_id"], "samwise-gamgee")  # the canonical demo first
        demo_ids = {"dana-whitcombe", "priya-raman", "marcus-oyelaran", "renata-okafor", "samwise-gamgee"}
        for pid in demo_ids & {p["profile_id"] for p in profiles}:
            self.assertEqual(w.rows(pid)["rows"], [], pid)
            self.assertEqual(w.memory(pid), [])
            self.assertEqual(w.history(pid), [])
        self.assertTrue(demo_ids <= {p["profile_id"] for p in profiles})
        self.assertEqual(len(w.rows(namesake)["rows"]), up_rows)  # the uploaded namesake is untouched
        self.assertEqual(next(p for p in profiles if p["profile_id"] == namesake)["name"], "Samwise Gamgee")
        self.assertEqual(self.ledger.total(), ledger_before)
        self.assertEqual(self.app.setting(key, None), base)
        self.assertEqual([p["profile_id"] for p in self.W(self.app, self.app.sign_in("bob", PW)[0]).profiles()], bob_before)
        again = w.reset_all_demos(request_id="all-1")  # a repeated click: nothing duplicated
        self.assertEqual(again["status"], "reset")
        self.assertEqual(sum(1 for p in w.profiles() if p["profile_id"] == "samwise-gamgee"), 1)

    def test_reset_all_demos_returns_edited_content_and_refuses_during_active_work(self):
        from aiapply import tasks
        from aiapply.candidates import get_candidate
        w = self.w
        original = get_candidate("renata-okafor").profile.version
        # built-in profiles are read-only in the app; simulate a stored version that drifted from the bundled file
        space = w._space()
        with space.conn() as c:
            c.execute("INSERT INTO profile_versions VALUES (?,?,?,?,?,?,?)",
                      ("renata-okafor", "pv-drifted", "sha-drifted", "drifted text", "old.md", "2026-01-01", "old"))
            c.execute("UPDATE profiles SET current_version='pv-drifted' WHERE profile_id='renata-okafor'")
        self.assertNotEqual(w._space().profile_row("renata-okafor")["current_version"], original)
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_STEP_DELAY": "0.2"}):
            w.find_more("dana-whitcombe", request_id="s2")
            job = next(r for r in w.rows("dana-whitcombe")["rows"] if r["current_disposition"] == "recommended")
            r = w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
            out = w.reset_all_demos(request_id="all-2")
            self.assertEqual(out["status"], "refused")
            self.assertIn("being prepared", out["detail"])
            self.assertTrue(tasks.wait(r["run_id"], 120))
        out = w.reset_all_demos(request_id="all-3")
        self.assertEqual(out["status"], "reset")
        self.assertEqual(w._space().profile_row("renata-okafor")["current_version"], original)


if __name__ == "__main__":
    unittest.main()
