"""Ordinary résumé uploads, candidate deletion and demo-profile restoration (INC-020, 2026-12-01).

A real text-based résumé was rejected as a job posting: it used "requirements" three times in ordinary bullets and
wrote its dates as "Month 2nd YYYY", which the date rule did not recognise, so "3 posting words and 0 date ranges"
fired. The fixture below is a FICTIONAL résumé with the same structure (headings, date styles, a two-line skills
layout, a "Technologies:" project line, an expected degree); no real person's content is used. Offline only.
"""
from __future__ import annotations

import io
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.candidates import pdf_text
from aiapply.evidence import parse_profile
from aiapply.ingest import ingest
from aiapply.ledger import Ledger
from aiapply.live import Workspace
from tests import light_fixture

PW = "correct horse battery staple 42"

RESUME = """ALEX RIVERWOOD
Springfield, Ohio
Phone: (555) 010-2233
Email: alex.riverwood@example.com
PROFESSIONAL SUMMARY
Data analyst with manufacturing operations experience and graduate training in statistics and machine learning.
EDUCATION
Master of Science – Data Science and Analytics
Lakeview State University | Expected 2026 Graduation | GPA: 3.9
Coursework: Applied Statistics, Machine Learning, Database Design
Master of Science – Industrial Engineering
Lakeview State University | 2019 |
Bachelor of Science – Mechanical Engineering
Northfield College | 2016 |
TECHNICAL SKILLS
Programming & Analytics Tools
Python, Pandas, SQL, Excel, Git
Machine Learning
Classification, regression, model evaluation
Professional Skills
Technical documentation, cross-functional collaboration
PROFESSIONAL EXPERIENCE
Harbor Mills | Springfield, OH | Process Engineer & Systems Administrator | June 2nd 2016 – May 30th 2023
- Maintained production line equipment to meet regulatory requirements and safety standards.
- Gathered user requirements for a reporting dashboard used by shift supervisors.
- Documented system requirements and access procedures for the plant network.
- Built weekly downtime reports from machine logs using SQL and Excel.
STATISTICAL & ANALYTICAL PROJECT EXPERIENCE
Applied Machine Learning – Credit Risk Modeling
- Cleaned and validated a public loan dataset and trained classification models in Python.
Recipe Recommendation Chatbot
Technologies: Python, TF-IDF, Gradio
- Built a retrieval chatbot over a public recipe dataset.
Image Classification (CNN)
- Trained and evaluated a convolutional network in PyTorch.
"""

POSTING = """Senior Data Analyst
About the role
You will partner with operations leaders to build dashboards.
What you'll do
- Own weekly reporting.
Requirements
- 3+ years of SQL.
- Bachelor's degree in a quantitative field.
Benefits
Medical, dental and vision. We are an equal opportunity employer. Apply now.
"""


class TestClassificationAndParsing(unittest.TestCase):
    def test_the_false_job_posting_classification_is_fixed(self):
        r = ingest(RESUME)
        self.assertEqual(r.category, "suitable_for_search", r.message)

    def test_records_keep_roles_dates_degrees_skills_projects_and_contact_apart(self):
        prof = parse_profile(ingest(RESUME).canonical_text)
        edu = [r for r in prof.records if r.section == "education"]
        self.assertEqual(len(edu), 3)  # one entry per degree, each with its own school line
        self.assertIn("Expected 2026 Graduation", edu[0].text)  # the expected degree stays expected
        self.assertIn("Data Science", edu[0].title)
        self.assertIn("2019", edu[1].text)
        self.assertNotIn("Expected", edu[1].text + edu[2].text)
        job = next(r for r in prof.records if r.section == "work")
        self.assertIn("Process Engineer", job.title)
        self.assertIn("June 2nd 2016", job.title)  # dates stay with the role and employer
        self.assertIn("Harbor Mills", job.title)
        proj = [r for r in prof.records if r.section == "project"]
        self.assertEqual([p.title for p in proj], ["Applied Machine Learning – Credit Risk Modeling",
                                                   "Recipe Recommendation Chatbot", "Image Classification (CNN)"])
        self.assertIn("Technologies: Python, TF-IDF, Gradio", proj[1].text)  # a detail, not a separate project
        skills = [r.title for r in prof.records if r.section == "skill"]
        self.assertEqual(skills, ["Programming & Analytics Tools", "Machine Learning", "Professional Skills"])
        self.assertEqual(prof.contact.get("Location"), "Springfield, Ohio")
        evidence = " ".join(r.text for r in prof.records)
        for secret in ("555", "alex.riverwood@example.com", "Springfield, Ohio"):
            self.assertNotIn(secret, evidence)

    def test_similar_resume_layouts_are_accepted(self):
        variants = [
            RESUME.replace("PROFESSIONAL EXPERIENCE", "Work History").replace("June 2nd 2016 – May 30th 2023",
                                                                             "06/2016 – 05/2023"),
            RESUME.replace("STATISTICAL & ANALYTICAL PROJECT EXPERIENCE", "## Selected Projects"),
            RESUME.replace("June 2nd 2016 – May 30th 2023", "2016 - 2023"),
        ]
        for v in variants:
            self.assertEqual(ingest(v).category, "suitable_for_search")

    def test_a_clear_job_posting_is_still_refused(self):
        r = ingest(POSTING)
        self.assertEqual(r.category, "invalid")
        self.assertIn("looks like a job posting", r.message)

    def test_a_mixed_document_asks_for_confirmation_instead_of_rejecting(self):
        mixed = ("Jordan Vale\nEDUCATION\nB.S. Business, Lakeview State University, 2018\n"
                 "About the role\nYou will lead reporting. We are hiring. Apply now.\n"
                 "EXPERIENCE\nAnalyst | Northwind | 2018 - 2022\n- Built monthly reports in Excel.\n")
        r = ingest(mixed)
        self.assertEqual(r.category, "needs_confirmation")
        self.assertFalse(r.can_save)
        self.assertIsNotNone(r.canonical_text)  # a preview is available
        self.assertEqual(ingest(mixed, confirmed=True).category, "suitable_for_search")

    def test_a_bullet_continued_across_a_page_break_stays_one_bullet(self):
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=letter)
        page1 = ["ALEX RIVERWOOD", "EXPERIENCE", "Analyst | Harbor Mills | 2016 - 2023"] + \
                [f"• Built report number {i} for the operations team every week" for i in range(1, 6)] + \
                ["• Automated the plant downtime analysis so that supervisors could"]
        y = 740
        for line in page1:
            c.drawString(72, y, line)
            y -= 16
        c.drawString(300, 40, "Page 1 of 2")
        c.showPage()
        c.drawString(72, 740, "ALEX RIVERWOOD")  # repeated page header
        for i, line in enumerate(["see trends across all three shifts.", "• Trained new analysts in SQL."]):
            c.drawString(72, 720 - 16 * i, line)
        c.drawString(300, 40, "Page 2 of 2")
        c.save()
        text, problem = pdf_text(buf.getvalue())
        self.assertIsNone(problem)
        self.assertIn("so that supervisors could see trends across all three shifts.", text)
        self.assertNotIn("Page 1 of 2", text)
        self.assertEqual(text.count("ALEX RIVERWOOD"), 1)


class TestWrappedRoleLine(unittest.TestCase):
    def test_a_role_line_wrapped_after_its_start_date_keeps_its_end_date(self):
        """INC-021: "… | June 2nd 2016 –" wrapped before "May 30th 2023 | 40 Hours/Week"; the title lost its end date
        and every review then failed on quotes of the full range."""
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        buf = io.BytesIO()
        c = canvas.Canvas(buf, pagesize=letter)
        lines = ["ALEX RIVERWOOD", "PROFESSIONAL EXPERIENCE",
                 "Harbor Mills | Springfield, OH | Process Engineer & Systems Administrator | June 2nd 2016 –",
                 "May 30th 2023 | 40 Hours/Week",
                 "• Built weekly downtime reports from machine logs using SQL and Excel.",
                 "EDUCATION", "Bachelor of Science – Mechanical Engineering", "Northfield College | 2016 |"]
        for i, line in enumerate(lines):
            c.drawString(40, 740 - 16 * i, line)
        c.save()
        text, problem = pdf_text(buf.getvalue())
        self.assertIsNone(problem)
        prof = parse_profile(ingest(text).canonical_text)
        job = next(r for r in prof.records if r.section == "work")
        self.assertIn("June 2nd 2016 – May 30th 2023", job.title)
        self.assertEqual(len([r for r in prof.records if r.section == "education"]), 1)


class Lifecycle(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.light_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.light_fixture:sources", AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-life-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.add_account("bob", PW, "Bob")
        self.app.set_setting("paid_enabled", True)
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        self.bob = Workspace(self.app, self.app.sign_in("bob", PW)[0])
        self.ledger = Ledger(self.app)
        light_fixture.CALLS.clear()

    def upload(self, name="Alex Riverwood"):
        chk = self.w.check_upload("resume.txt", RESUME.encode("utf-8"))
        self.assertEqual(chk.status, "new", chk.errors)
        return self.w.create_profile(name, chk.text, "resume.txt", chk.original, chk.ingest)

    def table_rows(self, pid):
        import sqlite3
        c = sqlite3.connect(self.w._space().db_path)
        out = {}
        for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
            key = "profile_id" if "profile_id" in cols else "candidate" if "candidate" in cols else None
            if key and t not in ("profile_resets", "spend"):
                n = c.execute(f"SELECT COUNT(*) FROM {t} WHERE {key}=?", (pid,)).fetchone()[0]
                if n:
                    out[t] = n
        c.close()
        return out

    def test_delete_an_uploaded_candidate_then_reupload_the_same_file_cleanly(self):
        pid = self.upload()
        self.assertEqual(self.w.check_upload("resume.txt", RESUME.encode("utf-8")).status, "identical")  # no dup
        self.w.find_more(pid, request_id="s1")  # scripted activity: jobs, runs, files
        self.assertTrue(self.table_rows(pid))
        bob_before = [p["profile_id"] for p in self.bob.profiles()]
        others = {p["profile_id"]: self.table_rows(p["profile_id"]) for p in self.w.profiles() if p["profile_id"] != pid}
        ledger_before, acct_before = self.ledger.total(), self.w._space().account.allowance_usd
        counter_key = f"spend_counter_baseline:{self.w._space().account.account_id}"
        self.w.reset_spending_counter()
        base = self.app.setting(counter_key, None)
        self.assertEqual(self.w.delete_candidate(pid, request_id="d1", confirm_name="wrong")["status"], "refused")
        out = self.w.delete_candidate(pid, request_id="d1", confirm_name="Alex Riverwood")
        self.assertEqual(out["status"], "deleted")
        self.assertNotIn(pid, [p["profile_id"] for p in self.w.profiles()])
        self.assertEqual(self.table_rows(pid), {})  # nothing of the candidate remains
        self.assertFalse((self.w._space().runs_root / pid).exists())
        self.assertEqual(self.ledger.total(), ledger_before)  # spending records kept
        self.assertEqual(self.w._space().account.allowance_usd, acct_before)
        self.assertEqual(self.app.setting(counter_key, None), base)  # counter baseline untouched
        self.assertEqual({p["profile_id"]: self.table_rows(p["profile_id"]) for p in self.w.profiles()}, others)
        self.assertEqual([p["profile_id"] for p in self.bob.profiles()], bob_before)
        self.assertEqual(self.w.delete_candidate(pid, request_id="d1", confirm_name="Alex Riverwood")["status"],
                         "already_done")  # a repeated click
        w2 = Workspace(self.app, self.app.sign_in("alice", PW)[0])  # reload: stays deleted
        self.assertNotIn(pid, [p["profile_id"] for p in w2.profiles()])
        chk = w2.check_upload("resume.txt", RESUME.encode("utf-8"))
        self.assertEqual(chk.status, "new")  # the same file is a new, clean candidate
        pid2 = w2.create_profile("Alex Riverwood", chk.text, "resume.txt", chk.original, chk.ingest)
        self.assertNotEqual(pid2, pid)
        self.assertEqual(set(self.table_rows(pid2)), {"profiles", "profile_versions", "upload_sources"})
        self.assertEqual(w2.rows(pid2)["rows"], [])

    def test_deletion_is_refused_while_a_preparation_runs(self):
        from aiapply import tasks
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_STEP_DELAY": "0.2"}):
            self.w.find_more("dana-whitcombe", request_id="s2")
            job = next(r for r in self.w.rows("dana-whitcombe")["rows"] if r["current_disposition"] == "recommended")
            r = self.w.start_preparation("dana-whitcombe", job["search_dir"], job["posting_id"])
            name = self.w._space().profile_row("dana-whitcombe")["name"]
            out = self.w.delete_candidate("dana-whitcombe", request_id="d2", confirm_name=name)
            self.assertEqual(out["status"], "refused")
            self.assertIn("being prepared", out["detail"])
            self.assertTrue(tasks.wait(r["run_id"], 120))
        out = self.w.delete_candidate("dana-whitcombe", request_id="d3", confirm_name=name)
        self.assertEqual(out["status"], "deleted")

    def test_samwise_delete_stays_deleted_until_restored_once_without_touching_a_namesake(self):
        sid = "samwise-gamgee"
        name = self.w._space().profile_row(sid)["name"]
        self.w.find_more(sid, request_id="s3")
        self.assertEqual(self.w.delete_candidate(sid, request_id="d4", confirm_name=name)["status"], "deleted")
        w2 = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        self.assertNotIn(sid, [p["profile_id"] for p in w2.profiles()])  # not reseeded on reload
        self.assertIn(sid, [p["profile_id"] for p in self.bob.profiles()])  # another account is unchanged
        chk = w2.check_upload("sam.txt", RESUME.encode("utf-8"))
        namesake = w2.create_profile("Samwise Gamgee", chk.text, "sam.txt", chk.original, chk.ingest)
        out = w2.restore_demo_profile()
        self.assertEqual(out["status"], "restored")
        rows = {p["profile_id"]: p for p in w2.profiles()}
        self.assertEqual(rows[namesake]["name"], "Samwise Gamgee")  # the uploaded namesake is untouched
        self.assertEqual(rows[sid]["kind"], "synthetic")
        self.assertNotEqual(rows[sid]["name"], "Samwise Gamgee")  # the restored built-in gets a distinct name
        self.assertEqual(w2.rows(sid)["rows"], [])  # profile only: no jobs, answers or history
        self.assertEqual(w2.memory(sid), [])
        self.assertEqual(w2.restore_demo_profile()["status"], "already_available")  # no duplicate
        self.assertEqual(sum(1 for p in w2.profiles() if p["profile_id"] == sid), 1)

    def test_an_empty_account_can_restore_the_demo_profile(self):
        for p in self.w.profiles():
            self.assertEqual(self.w.delete_candidate(p["profile_id"], request_id="x-" + p["profile_id"],
                                                     confirm_name=p["name"])["status"], "deleted")
        self.assertEqual(Workspace(self.app, self.app.sign_in("alice", PW)[0]).profiles(), [])
        self.assertEqual(self.w.restore_demo_profile()["status"], "restored")
        self.assertEqual([p["profile_id"] for p in self.w.profiles()], ["samwise-gamgee"])


if __name__ == "__main__":
    unittest.main()
