"""The signed-in Streamlit app via streamlit.testing.v1.AppTest, with offline doubles (fixture boards, scripted model).

Each test gets its own data root and walks a user journey: sign in, find jobs, open a match, prepare, open the
application, inspect the agent pages, open history, answer a question. The provider double is labelled TEST
DOUBLE in the app. ``main_text`` is everything a user reads outside the Technical details expanders; the leak
checks run on it."""

from __future__ import annotations

import html
import json
import os
import re
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply import story as sy
from aiapply.accounts import AppStore
from aiapply.evidence import REPO_ROOT
from tests import live_fixture

PW = "correct horse battery"


def esc(s: str) -> str:
    return html.escape(s, quote=False)
PAGES = ["Jobs", "Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Architecture and Deployment"]
LEAKS = [re.compile(p) for p in (r"\bNone\b", r"\b(prep|search)-\d{8}T\d{6}Z-[0-9a-f]{6}\b", r"\b[0-9a-f]{16}\b",
                                 r"\bpv-[0-9a-f]{16}", r"returned_to_scout", r"\bqueued\b", r"\{'", r"deterministic",
                                 r"\b(resume|cover_letter)-v\d\b", r"needs_attention", r"\bacct-[0-9a-f]+",
                                 r"\b(" + "|".join(sy.ACTIONS) + r")\b")]


class AppBase(unittest.TestCase):
    doubles = True

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-app-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env["AIAPPLY_DATA_ROOT"] = str(self.root)
        env["AIAPPLY_NO_DOTENV"] = "1"  # a local .env key must never reach the offline tests
        if self.doubles:
            env.update(AIAPPLY_PROVIDER_FACTORY="tests.live_fixture:provider",
                       AIAPPLY_SOURCES_FACTORY="tests.live_fixture:sources")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        app = AppStore(self.root)
        app.set_setting("search_target", 30)  # the 23-match pagination fixture
        app.add_account("alice", PW, "Alice")
        app.add_account("bob", PW, "Bob")
        live_fixture.CALLS.clear()

    def at(self, candidate="dana-whitcombe"):
        # The scripted doubles are written for Dana, so these tests open her by the page address (as a refreshed page
        # would); test_default_candidate checks the default without it.
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(REPO_ROOT / "streamlit_app.py"), default_timeout=240)
        if candidate:
            at.query_params["candidate"] = candidate
        return at

    @staticmethod
    def errors(at):
        return [str(e.value)[:300] for e in at.exception]

    def sign_in(self, user="alice", pw=PW):
        at = self.at().run()
        at.text_input(key="si_user").input(user)
        at.text_input(key="si_pw").input(pw)
        next(b for b in at.button if b.label == "Sign in").click().run()
        return at

    @staticmethod
    def click_prepare(at):
        """Click Prepare: the preparation runs in the background (INC-019); wait for it, then load the page again as a
        user returning to it would (the progress banner announces the result)."""
        from aiapply import tasks
        at.button(key="prepare").click().run()
        for th in list(tasks._THREADS.values()):
            th.join(180)
        return at.run()

    @staticmethod
    def md(at) -> str:
        return "\n".join(m.value for m in at.markdown)

    @staticmethod
    def main_text(at) -> str:
        """What a user reads, outside Technical details (and without the page's own stylesheet)."""
        hidden = set()
        for ex in at.expander:
            if ex.label == "Technical details":
                hidden |= {m.value for m in ex.markdown} | {c.value for c in ex.caption}
        parts = [m.value for m in at.markdown if m.value not in hidden and not m.value.lstrip().startswith("<style>")]
        for kind in ("caption", "info", "success", "warning", "error"):
            parts += [x.value for x in getattr(at, kind) if x.value not in hidden]
        parts += [b.label for b in at.button]
        return "\n".join(parts)

    def assert_no_leaks(self, at, where):
        text = self.main_text(at)
        for rx in LEAKS:
            m = rx.search(text)
            self.assertIsNone(m, f"{where}: raw value {m.group(0) if m else ''!r} in the main presentation:\n"
                                 + (text[max(0, m.start() - 200):m.end() + 100] if m else ""))

    @staticmethod
    def nav(at, page):
        at.session_state["page"] = page
        return at.run()

    @staticmethod
    def jobs_tab(at, name):
        at.session_state["page"] = "Jobs"
        at.session_state["jobs_sub"] = name
        at.session_state["jobs_force"] = True
        return at.run()

    def find_jobs(self, at):
        # one confirmed action (2026-11-30): tick the spending confirmation, then "Find more jobs — up to $0.25"
        pid = at.session_state["profile_id"]
        at.checkbox(key=f"confirm-find-{pid}").check().run()
        at.button(key="find-more").click().run()
        return at

    @staticmethod
    def first_match(at) -> str:
        return next(b for b in at.button if b.key and b.key.startswith("pv-")).key[3:]

    def prepare_first(self, at, judge: str | None = None, prep: str | None = None) -> str:
        pid = self.first_match(at)
        at.button(key=f"pv-{pid}").click().run()
        env = {**({"AIAPPLY_FIXTURE_JUDGE": judge} if judge else {}), **({"AIAPPLY_FIXTURE_PREP": prep} if prep else {})}
        with mock.patch.dict(os.environ, env):
            self.click_prepare(at)
        self.assertEqual(self.errors(at), [])
        return pid

    def prep_trace(self) -> dict:
        path = next(p for p in self.root.rglob("trace.json") if "prep-" in p.parent.name)
        return json.loads(path.read_text(encoding="utf-8")), path.parent


class TestSignIn(AppBase):
    def test_unauthenticated_visitors_see_only_the_sign_in_screen(self):
        at = self.at().run()
        self.assertEqual(self.errors(at), [])
        self.assertTrue(any(b.label == "Sign in" for b in at.button))
        self.assertFalse(at.tabs)
        bad = self.sign_in("alice", "wrong password!")
        self.assertTrue(any("Sign-in failed" in e.value for e in bad.error))
        self.assertFalse(bad.tabs)

    def test_default_candidate_is_samwise_and_a_choice_survives_a_refresh(self):
        at = self.at(candidate=None).run()
        at.text_input(key="si_user").input("alice")
        at.text_input(key="si_pw").input(PW)
        next(b for b in at.button if b.label == "Sign in").click().run()
        self.assertEqual(self.errors(at), [])
        self.assertEqual(at.selectbox(key="profile_pick").options[0], "Samwise Gamgee")  # first in the list
        self.assertEqual(at.selectbox(key="profile_pick").value, "Samwise Gamgee")  # and the default
        self.assertEqual(at.query_params["candidate"], "samwise-gamgee")
        at.selectbox(key="profile_pick").select("Renata Okafor").run()
        self.assertEqual(at.query_params["candidate"], "renata-okafor")
        for page in ("Scout", "Jobs"):  # navigation keeps the choice
            self.nav(at, page)
            self.assertEqual(at.selectbox(key="profile_pick").value, "Renata Okafor")
        again = self.at(candidate="renata-okafor")  # a refreshed page keeps its address, then signs in again
        again.run()
        again.text_input(key="si_user").input("alice")
        again.text_input(key="si_pw").input(PW)
        next(b for b in again.button if b.label == "Sign in").click().run()
        self.assertEqual(again.selectbox(key="profile_pick").value, "Renata Okafor")
        gone = self.at(candidate="no-such-candidate")  # an unknown or deleted candidate falls back to the first listed
        gone.run()
        gone.text_input(key="si_user").input("alice")
        gone.text_input(key="si_pw").input(PW)
        next(b for b in gone.button if b.label == "Sign in").click().run()
        self.assertEqual(gone.selectbox(key="profile_pick").value, "Samwise Gamgee")

    def test_compact_header_navigation_tabs_profile_actions_and_sign_out(self):
        at = self.sign_in()
        self.assertEqual(self.errors(at), [])
        self.assertEqual(at.selectbox(key="profile_pick").value, "Dana Whitcombe")
        self.assertEqual([t.label for t in at.tabs if t.label in PAGES], PAGES)  # navigation tabs, not radio buttons
        self.assertFalse([r for r in at.radio if r.key == "page"])
        self.assertIn("TEST DOUBLE", self.md(at))
        self.assertEqual((at.button(key="btn-view").label, at.button(key="btn-upload").label),
                         ("View profile", "Upload profile"))  # visible on the Jobs page, not inside the account menu
        text = self.md(at)
        self.assertLess(text.index("**Find jobs**"), text.index('<div class="sec">Your jobs</div>'))
        self.assertIn("It can spend up to $0.25: a maximum, not a flat charge", text)  # beside the action
        self.assertTrue(at.button(key="find-more").disabled)  # until the spending confirmation is ticked
        at.button(key="btn-upload").click().run()
        self.assertTrue(any(f.label == "Profile file" for f in at.get("file_uploader")))
        at.button(key="signout").click().run()
        self.assertTrue(any(b.label == "Sign in" for b in at.button))
        self.assertFalse([s for s in at.selectbox if s.key == "profile_pick"])


class TestJourney(AppBase):
    def test_counts_paging_job_detail_prepare_and_the_prepared_tab(self):
        at = self.find_jobs(self.sign_in())
        self.assertEqual(self.errors(at), [])
        text = self.md(at)
        self.assertIn("23 matches ready to prepare · 1 waiting for your answer · 0 prepared applications · 3 assessed "
                      "jobs were not a match", text)
        self.assertIn("decided so far (each job counted once)", text)
        self.assertNotIn("jobs checked across", text)
        # internal search jargon ("candidates" in the pool) never shows; the requested button label is allowed
        self.assertNotIn("candidates", self.main_text(at).replace("Reset all demo candidates", ""))
        labels = [t.label for t in at.tabs]
        for lab in ("Matches (23)", "Needs your answer (1)", "Ready to recheck (0)", "Needs attention (0)", "Prepared (0)",
                    "Dismissed (0)"):
            self.assertIn(lab, labels)
        self.assertNotIn("Tableau Desktop Specialist", self.main_text(at))  # only the selected subtab is shown
        self.assertIn("Showing 1–10 of 23 matches, ordered by fit.", "\n".join(c.value for c in at.caption))
        self.assertEqual(len([b for b in at.button if b.key and b.key.startswith("pv-")]), 10)
        self.assertFalse([b for b in at.button if b.key == "prepare"])  # compact rows: nothing expanded by default
        self.assertFalse([e for e in at.expander if e.label.startswith("Requirements")])
        calls = len(live_fixture.CALLS)
        at.button(key="pg-next").click().run()
        at.button(key="pg-next").click().run()
        self.assertIn("Showing 21–23 of 23", "\n".join(c.value for c in at.caption))
        self.assertTrue(at.button(key="pg-next").disabled)
        at.button(key="pg-prev").click().run()
        pid = self.first_match(at)
        at.button(key=f"pv-{pid}").click().run()  # open a job on page 2
        self.assertEqual(at.button(key="prepare").label, "Prepare résumé & cover letter")
        self.assertFalse(at.button(key="prepare").disabled)
        self.assertEqual([b.key for b in at.button if b.type == "primary" or b.key == "prepare"].count("prepare"), 1)
        self.assertTrue(any(e.label == "Full job description" for e in at.expander))
        req = next(e for e in at.expander if e.label.startswith("Requirements and your experience"))
        body = "\n".join(m.value for m in req.markdown)
        self.assertIn("<caption>Required qualifications (3)</caption>", body)  # grouped as the posting lists them
        self.assertIn("<caption>Preferred qualifications (1)</caption>", body)
        self.assertIn('<table class="tbl stack">', body)  # wrapped; stacked on phones
        self.assertFalse(at.warning)  # this posting's types agree with the assessment
        at.button(key="back-matches").click().run()  # the phone's Back to matches keeps the page
        self.assertEqual(at.session_state["page_no"], 1)
        self.assertIn("Showing 11–20 of 23", "\n".join(c.value for c in at.caption))
        at.button(key="pg-prev").click().run()
        self.assertEqual(len(live_fixture.CALLS), calls)  # paging, opening, and going back made no model call
        self.assert_no_leaks(at, "Jobs / matches")
        pid = self.first_match(at)
        at.button(key=f"pv-{pid}").click().run()
        self.assert_no_leaks(at, "Jobs / job detail")
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_JUDGE": "revise"}):
            self.click_prepare(at)
        self.assertEqual(self.errors(at), [])
        self.assertEqual(at.session_state["jobs_sub"], "Prepared")  # the finished application opens by itself
        # INC-018: the Judge's review and the posting's availability are shown as separate facts
        self.assertIn("for these exact documents. Awaiting your approval; nothing has been submitted.", self.md(at))
        self.assertIn("Posting confirmed open", self.md(at))
        self.assertEqual(sorted(d.label for d in at.get("download_button")),
                         ["Download cover letter (1 page)", "Download résumé (2 pages)"])
        self.assertIn("22 matches ready to prepare · 1 waiting for your answer · 1 prepared application", self.md(at))
        self.assertIn("Prepared (1)", [t.label for t in at.tabs])
        self.assert_no_leaks(at, "Jobs / prepared")
        calls = len(live_fixture.CALLS)
        at.button(key=f"open-{pid}").click().run()  # closes the opened application; downloads stay visible
        self.assertEqual(len(at.get("download_button")), 2)
        at.button(key=f"open-{pid}").click().run()
        at.toggle(key=f"pvdoc-resume-{pid}").set_value(True).run()
        self.assertTrue(any(t.label == "Page 1" for t in at.text_area))
        self.assertEqual(len(live_fixture.CALLS), calls)  # reopening and reading made no model call

    def test_preparer_shows_result_feedback_loop_and_decisions_from_the_record(self):
        at = self.find_jobs(self.sign_in())
        self.prepare_first(at, judge="revise")
        calls = len(live_fixture.CALLS)
        trace, run_dir = self.prep_trace()
        ev = trace["timeline"]
        v1 = json.loads((run_dir / "preparer-1/drafts/resume-v1.json").read_text(encoding="utf-8"))["content"]["summary"]["text"]
        v2 = json.loads((run_dir / "preparer-1/drafts/resume-v2.json").read_text(encoding="utf-8"))["content"]["summary"]["text"]

        self.nav(at, "Preparer")
        self.assertEqual(self.errors(at), [])
        text = self.md(at)
        for heading in ("Application result", "Review and comparison", "Explore the decisions"):
            self.assertIn(f'<div class="sec">{heading}</div>', text)
        # main sections: result, evidence selection, a link to the review and comparison, decisions; drafts are
        # secondary. The review summary, final checks and comparison are on the Judge page only (2026-12-02).
        self.assertEqual(text.count('<div class="sec">'), 4)
        self.assertIn('<div class="sec">Included in your documents</div>', text)
        for moved in ("Feedback and revision", "Compared with the rule-based version", "Final checks"):
            self.assertNotIn(moved, text)
        self.assertNotIn('<div class="quote diff">', text)
        self.assertFalse([d for d in at.get("download_button") if d.label.startswith("Rule-based")])
        self.assertEqual(at.button(key=f"to-judge-{trace['workflow_run_id']}").label, "View review and comparison")
        self.assertTrue(any(e.label.startswith("Draft versions and page counts") for e in at.expander))
        self.assertIn("Passed automated review; awaiting your approval.", text)
        self.assertEqual(at.button(key="prep-open-app").label, "Open application")
        self.assertEqual(len(at.get("download_button")) >= 2, True)
        self.assertIn("Résumé v2 + cover letter v1", text)
        # The selected decision is the response to the Judge; its options are the recorded tool set, as actions.
        resp = next(e for e in ev if e.get("kind") == "tool_call" and e["tool"] == "save_resume_draft"
                    and e["seq"] > next(r["seq"] for r in ev if r.get("kind") == "review"))
        sets = json.loads((run_dir / "tool_sets.json").read_text(encoding="utf-8"))
        offered = [sy.option(t) for t in sets[resp["tool_set"]]["tool_names"]]
        chips = re.findall(r'<span class="chip (?:pick)?">([^<]+)</span>',
                           next(m.value for m in at.markdown if "Reopen a draft" in m.value and "chip" in m.value))
        self.assertEqual(chips, offered)
        self.assertIn('<span class="chip pick">Write or revise the résumé</span>', text)
        self.assertRegex(text, r"\*\*Decision \d+ of \d+\*\* · Wrote a résumé draft \(Résumé v2\)")
        self.assertTrue(any(b.label == "Previous decision" for b in at.button))
        self.assertNotIn(":material", "\n".join(m.value for m in at.markdown))  # no literal icon codes
        self.assertNotIn("Recommended a job", self.main_text(at))  # Preparer page: Preparer events only
        self.assert_no_leaks(at, "Preparer")
        step = next(b for b in at.button if b.key and b.key.startswith("tl-preparer-") and b.label.startswith("1 · "))
        step.click().run()
        self.assertIn("**Decision 1 of", self.md(at))

        at.button(key=f"to-judge-{trace['workflow_run_id']}").click().run()  # the link keeps this application's run
        self.assertEqual(at.session_state["page"], "Judge")
        self.assertEqual(at.session_state["view_run"], trace["workflow_run_id"])
        text = self.md(at)
        self.assertIn("#### Review 1", text)
        # The loop, once: the exact saved sentences with the changed words highlighted, then the recheck.
        a, rem, add, z = sy.word_diff(v1, v2)
        self.assertIn(f'<div class="quote diff">{esc(a)} <del>{esc(rem)}</del> '
                      f'<ins>{esc(add)}</ins> {esc(z)}</div>', text)
        self.assertEqual(text.count('<div class="quote diff">'), 1)
        self.assertIn("In this test run a script supplied the repair.", text)  # never "the model chose" for a script
        self.assertNotIn("wasn't predefined", text)
        self.assertIn('<div class="sec">Final checks</div>', text)
        self.assertEqual(text.count('<div class="sec">Compared with the rule-based version</div>'), 1)
        self.assertIn('<span class="chip bad">Needs revision</span>', text)
        self.assertIn('<span class="chip ok">Passed review</span>', text)
        self.assertIn("**The Judge's concern:**", text)  # Claim → evidence → feedback → response → recheck, stacked
        self.assertIn("**Recheck:**", text)
        self.assertNotIn("Found during later review", text)  # recorded in-app activity only
        self.assertNotIn("incident", "\n".join(c.value for c in at.caption).lower())
        self.assertIn("Compared with the rule-based version", text)
        self.assertIn("independent reviewer", text)
        self.assert_no_leaks(at, "Judge")

        self.nav(at, "Scout")
        text = self.md(at)
        self.assertIn("The Scout's part came earlier", text)
        self.assertIn("The Scout's original decision", text)
        self.assertIn("Whether you qualify now", text)
        self.assertIn("Posting availability check: open when checked", text)
        main = self.main_text(at)
        for prep_only in ("Wrote a résumé draft", "Asked the Judge for a review", "Saved the application for your review"):
            self.assertNotIn(prep_only, main)  # no Preparer event is presented as a Scout step
        self.assertIn("Recommended a job", main)
        self.assert_no_leaks(at, "Scout")
        for page in ("History & Memory", "Evaluation", "Architecture and Deployment"):
            self.nav(at, page)
            self.assertEqual(self.errors(at), [], page)
            self.assert_no_leaks(at, page)
        self.assertEqual(len(live_fixture.CALLS), calls)  # browsing every page made no model call

    def test_history_and_profile_switching_update_every_run_page(self):
        at = self.find_jobs(self.sign_in())
        self.prepare_first(at)
        self.nav(at, "History & Memory")
        search = next(b for b in at.button if b.key and b.key.startswith("h-open-search"))
        search.click().run()
        self.assertEqual(at.session_state["page"], "Scout")
        self.assertIn("**Job search**", self.md(at))
        self.assertNotIn("The Scout's part came earlier", self.md(at))
        self.nav(at, "Preparer")
        self.assertIn("Passed automated review; awaiting your approval", self.md(at))  # the preparation from that search
        self.nav(at, "History & Memory")
        app = next(b for b in at.button if b.key and b.key.startswith("h-app-"))
        app.click().run()
        self.assertEqual((at.session_state["page"], at.session_state["jobs_sub"]), ("Jobs", "Prepared"))
        self.assertEqual(len(at.get("download_button")), 2)
        at.selectbox(key="profile_pick").set_value("Priya Raman").run()
        self.assertIsNone(at.session_state["view_run"])
        self.assertIn("No search yet for Priya Raman", self.md(at))
        for page in ("Scout", "Preparer", "Judge"):
            self.nav(at, page)
            shown = self.md(at) + "\n".join(i.value for i in at.info)
            self.assertNotIn("Flexport", shown)
            self.assertNotIn("Fixture", shown.replace("TEST DOUBLE", ""))

    def test_question_rows_answer_persists_and_memory_editing(self):
        at = self.find_jobs(self.sign_in())
        self.jobs_tab(at, "Needs your answer")
        self.assertIn("about Tableau Desktop Specialist certification", self.md(at))  # topic before opening
        self.assertFalse([t for t in at.text_input if t.key and t.key.startswith("ans-")])  # one at a time, closed
        opener = next(b for b in at.button if b.key and b.key.startswith("ans-open-"))
        opener.click().run()
        self.assertIn("This job can't be prepared until it's settled.", self.md(at))
        ti = next(t for t in at.text_input if t.key and t.key.startswith("ans-"))
        cid = ti.key[4:]
        ti.input("Yes, certified in 2025.").run()
        self.nav(at, "Scout")  # navigating away and back keeps the unsent answer
        self.jobs_tab(at, "Needs your answer")
        if not [t for t in at.text_input if t.key == f"ans-{cid}"]:
            next(b for b in at.button if b.key and b.key.startswith("ans-open-")).click().run()
        self.assertEqual(at.text_input(key=f"ans-{cid}").value, "Yes, certified in 2025.")
        at.button(key=f"save-{cid}").click().run()
        self.jobs_tab(at, "Ready to recheck")  # answered: nothing more is asked; not a match before the recheck
        self.assertIn("Ready to recheck", self.md(at))
        if not any(b.key and b.key.startswith("resume-") for b in at.button):
            next(b for b in at.button if b.key and b.key.startswith("ans-open-")).click().run()
        self.assertIn("**Your answer:** Yes, certified in 2025.", self.md(at))
        recheck = next(b for b in at.button if b.key and b.key.startswith("resume-"))
        self.assertEqual(recheck.label, "Recheck this job")
        self.assertIn("A paid step from the current search's remaining budget", self.md(at))
        self.assertFalse([t for t in at.text_input if t.key == f"ans-{cid}"])  # no answer box: nothing to answer again
        self.nav(at, "History & Memory")
        at.session_state["hist_sub"] = "Memory"
        at.session_state["hist_force"] = True
        at.run()
        self.assertIn("#### Saved answers (1)", self.md(at))
        self.assertIn("'s saved answers**", self.md(at))
        self.assertIn("kept apart from the uploaded profile", "\n".join(c.value for c in at.caption))
        self.assertNotIn("Profiles in this account:", self.md(at))  # one person's answers only
        self.assert_no_leaks(at, "Memory")
        at.text_input(key=f"m-ans-{cid}").input("No, only the course.").run()
        at.button(key=f"m-save-{cid}").click().run()
        self.assertIn("“No, only the course.”", self.md(at))
        at.button(key=f"m-del-{cid}").click().run()
        self.assertNotIn("No, only the course.", self.md(at))

    def test_waiting_questions_in_memory_link_to_the_answer_form(self):
        at = self.find_jobs(self.sign_in())
        self.nav(at, "History & Memory")
        at.session_state["hist_sub"] = "Memory"
        at.session_state["hist_force"] = True
        at.run()
        go = next(b for b in at.button if b.key and b.key.startswith("m-go-"))
        self.assertEqual(go.label, "Answer on Jobs")
        go.click().run()
        self.assertEqual((at.session_state["page"], at.session_state["jobs_sub"]), ("Jobs", "Needs your answer"))
        self.assertTrue([t for t in at.text_input if t.key and t.key.startswith("ans-")])  # opened in place

    def test_dismiss_restore_and_delete_confirmation(self):
        at = self.find_jobs(self.sign_in())
        pid = self.first_match(at)
        at.button(key=f"dis-{pid}").click().run()
        self.assertIn("Dismissed (1)", [t.label for t in at.tabs])
        self.assertIn("22 matches ready to prepare", self.md(at))
        self.jobs_tab(at, "Dismissed")
        at.button(key=f"restore-{pid}").click().run()
        self.assertIn("23 matches ready to prepare", self.md(at))
        self.jobs_tab(at, "Matches")
        at.button(key=f"pv-{pid}").click().run()
        self.click_prepare(at)
        at.button(key=f"del-{pid}").click().run()
        text = self.md(at)
        self.assertIn("Delete Dana Whitcombe's application for", text)
        self.assertIn("It keeps: your spending record (no refund)", text)
        at.button(key=f"del-yes-{pid}").click().run()
        self.assertEqual(self.errors(at), [])
        self.assertIn("23 matches ready to prepare", self.md(at))  # it can be prepared again

    def test_a_returned_preparation_needs_another_look_with_its_reason(self):
        at = self.find_jobs(self.sign_in())
        pid = self.prepare_first(at, prep="return_after_drafts")
        self.assertEqual(at.session_state["jobs_sub"], "Needs attention")  # not a question: a job needing attention
        text = self.md(at)
        self.assertIn("**Needs another look.** The Preparer sent the job back without making an application: SCRIPTED return",
                      text)
        self.assertIn("Drafts kept (not an application): Cover letter v1, Résumé v1", "\n".join(c.value for c in at.caption))
        self.assertNotIn(f"open-{pid}", [b.key for b in at.button])  # not presented as a prepared application
        self.assert_no_leaks(at, "Needs another look")
        calls = len(live_fixture.CALLS)
        next(b for b in at.button if b.key and b.key.startswith("att-open-prep-")).click().run()
        self.assertEqual(at.session_state["page"], "Preparer")
        text = self.md(at)
        self.assertIn('<span class="chip warn">Needs another look</span>', text)
        self.assertIn("The Preparer sent the job back without making an application", text)
        self.assertIn("The Judge didn't review anything in this run.", text)  # no loop is implied
        self.assertNotIn('<div class="quote diff">', text)
        self.assertFalse([b for b in at.button if b.key == "prep-open-app"])
        self.assertIn("they aren't an application", "\n".join(c.value for c in at.caption))
        labels = [d.label for d in at.get("download_button")]
        self.assertEqual(sorted(labels), ["Draft Cover letter v1 (PDF)", "Draft Résumé v1 (PDF)"])
        self.assertNotIn("Next decision: Checked earlier decisions", self.md(at))  # a Scout step, not the Preparer's
        self.nav(at, "Judge")  # the comparison (on Judge) shows the run's latest drafts, labelled as never released
        labels = [d.label for d in at.get("download_button")]
        self.assertEqual(sorted(x for x in labels if x.startswith("Unreleased")),
                         ["Unreleased cover letter draft (v1)", "Unreleased résumé draft (v1)"])
        self.assertIn("Your application isn't ready yet.", self.md(at))  # nothing to compare against
        self.assertEqual(len(live_fixture.CALLS), calls)

    def test_an_invalid_review_is_not_a_finding_about_the_candidate(self):
        at = self.find_jobs(self.sign_in())
        self.prepare_first(at, judge="invalid")
        self.assertIn("**The review couldn't be used.**", self.md(at))
        self.assertIn("It isn't a finding about your qualifications.", self.md(at))
        next(b for b in at.button if b.key and b.key.startswith("att-open-prep-")).click().run()
        self.nav(at, "Judge")
        text = self.md(at)
        self.assertIn("#### Review 1", text)
        self.assertIn('<span class="chip warn">Review couldn\'t be used</span>', text)
        self.assertIn("It is not a finding about your qualifications.", text)
        self.assertNotIn("Must change", text)  # old wording
        self.assert_no_leaks(at, "Judge / invalid")

    def test_two_accounts_are_separate(self):
        self.find_jobs(self.sign_in("alice"))
        bob = self.sign_in("bob")
        self.assertIn("No search yet for Dana Whitcombe", self.md(bob))


class TestWithoutLiveConfiguration(AppBase):
    doubles = False

    def test_missing_key_is_shown_beside_the_disabled_action_and_nothing_is_substituted(self):
        at = self.sign_in()
        self.assertEqual(self.errors(at), [])
        self.assertFalse([b for b in at.button if b.key == "find-more"])  # no paid action offered
        shown = self.main_text(at)
        self.assertIn("Searching and preparing are switched off right now.", shown)
        self.assertNotIn("OPENAI_API_KEY", shown)  # ordinary users never see configuration names
        self.assertNotIn("A search reads", shown)  # the empty state does not invite a disabled search
        self.assertNotIn("TEST DOUBLE", self.md(at))
        self.nav(at, "Architecture and Deployment")
        self.assertNotIn("Model key on this server", self.md(at))
        AppStore(self.root).add_account("admin", PW, "Admin", role="admin")
        adm = self.sign_in("admin")
        details = "\n".join(m.value for m in adm.markdown)
        self.assertIn("OPENAI_API_KEY", details)  # in the administrator's account menu
        self.assertIn("switched off", details)
        self.assertEqual(live_fixture.CALLS, [])


if __name__ == "__main__":
    unittest.main()
