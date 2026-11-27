"""The signed-in Streamlit app via streamlit.testing.v1.AppTest, with offline doubles (fixture boards, scripted model).

Each test gets its own data root and walks a user journey: sign in, find jobs, open a match, prepare, open the
application, inspect the agent pages, open history, answer a question. The provider double is labelled TEST
DOUBLE in the app. ``main_text`` is everything a user reads outside the Technical details expanders; the leak
checks run on it."""

from __future__ import annotations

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
PAGES = ["Jobs", "Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Deployment"]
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

    def at(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(REPO_ROOT / "streamlit_app.py"), default_timeout=240)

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
        at.button(key="find-jobs").click().run()
        return at

    @staticmethod
    def first_match(at) -> str:
        return next(b for b in at.button if b.key and b.key.startswith("pv-")).key[3:]

    def prepare_first(self, at, judge: str | None = None, prep: str | None = None) -> str:
        pid = self.first_match(at)
        at.button(key=f"pv-{pid}").click().run()
        env = {**({"AIAPPLY_FIXTURE_JUDGE": judge} if judge else {}), **({"AIAPPLY_FIXTURE_PREP": prep} if prep else {})}
        with mock.patch.dict(os.environ, env):
            at.button(key="prepare").click().run()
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

    def test_header_navigation_tabs_and_sign_out(self):
        at = self.sign_in()
        self.assertEqual(self.errors(at), [])
        self.assertEqual(at.selectbox(key="profile_pick").value, "Dana Whitcombe")
        self.assertEqual([t.label for t in at.tabs if t.label in PAGES], PAGES)  # navigation tabs, not radio buttons
        self.assertFalse([r for r in at.radio if r.key == "page"])
        self.assertIn("TEST DOUBLE", self.md(at))
        for eyebrow in ("Your profile", "Find jobs", "Your jobs"):  # stable section order
            self.assertIn(f'<div class="eyebrow">{eyebrow}</div>', self.md(at))
        text = self.md(at)
        self.assertLess(text.index(">Your profile<"), text.index(">Find jobs<"))
        self.assertLess(text.index(">Find jobs<"), text.index(">Your jobs<"))
        at.button(key="signout").click().run()
        self.assertTrue(any(b.label == "Sign in" for b in at.button))
        self.assertFalse([s for s in at.selectbox if s.key == "profile_pick"])


class TestJourney(AppBase):
    def test_counts_paging_details_prepare_and_the_prepared_tab(self):
        at = self.find_jobs(self.sign_in())
        self.assertEqual(self.errors(at), [])
        text = self.md(at)
        self.assertIn("23 available matches · 1 waiting for your answer or another look · 0 prepared applications", text)
        self.assertIn("3 assessed jobs were not a match", text)
        labels = [t.label for t in at.tabs]
        for lab in ("Matches (23)", "Needs your answer (1)", "Prepared (0)", "Dismissed (0)"):
            self.assertIn(lab, labels)
        self.assertIn("Showing 1–10 of 23 matches", "\n".join(c.value for c in at.caption))
        self.assertEqual(len([b for b in at.button if b.key and b.key.startswith("pv-")]), 10)
        calls = len(live_fixture.CALLS)
        at.button(key="pg-next").click().run()
        at.button(key="pg-next").click().run()
        self.assertIn("Showing 21–23 of 23", "\n".join(c.value for c in at.caption))
        self.assertTrue(at.button(key="pg-next").disabled)
        at.button(key="pg-prev").click().run()
        at.button(key="pg-prev").click().run()
        pid = self.first_match(at)
        self.assertFalse([b for b in at.button if b.key == "prepare"])  # one primary action, only in the open job
        at.button(key=f"pv-{pid}").click().run()
        self.assertEqual(at.button(key="prepare").label, "Prepare résumé & cover letter")
        self.assertFalse(at.button(key="prepare").disabled)
        self.assertTrue(any(e.label == "Full job description" for e in at.expander))
        self.assertIn("Requirements:", "\n".join(m.value for e in at.expander if e.label == "Full job description"
                                                 for m in e.markdown))
        self.assertEqual(len(live_fixture.CALLS), calls)  # paging and opening made no model call
        self.assert_no_leaks(at, "Jobs / match details")
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_JUDGE": "revise"}):
            at.button(key="prepare").click().run()
        self.assertEqual(self.errors(at), [])
        self.assertEqual(at.session_state["jobs_sub"], "Prepared")  # the finished application opens by itself
        self.assertTrue(any("Ready for your review. Nothing has been submitted." in s.value for s in at.success))
        self.assertEqual(sorted(d.label for d in at.get("download_button")),
                         ["Download cover letter (PDF)", "Download résumé (PDF)"])
        self.assertIn("22 available matches · 1 waiting for your answer or another look · 1 prepared application", self.md(at))
        self.assertIn("Prepared (1)", [t.label for t in at.tabs])
        self.assert_no_leaks(at, "Jobs / prepared")
        at.button(key=f"open-{pid}").click().run()  # closes
        self.assertEqual(len(at.get("download_button")), 0)
        at.button(key=f"open-{pid}").click().run()
        at.toggle(key=f"pvdoc-resume-{pid}").set_value(True).run()
        self.assertTrue(any(t.label == "Page 1" for t in at.text_area))

    def test_agent_pages_tell_the_recorded_story_of_the_selected_run(self):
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
        self.assertIn("Created your résumé and cover letter. Revised 1 claim after the Judge's feedback. The revised "
                      "documents passed review.", text)
        for m in ("Drafted documents", "Received feedback", "Revised résumé", "Passed review", "Saved application"):
            self.assertIn(m, text)
        a, rem, add, z = sy.word_diff(v1, v2)
        self.assertIn(f'<div class="quote">{a} <span class="del">{rem}</span> {z}</div>', text)  # the exact sentences
        self.assertIn(f'<div class="quote">{a} <span class="ins">{add}</span> {z}</div>', text)
        self.assertIn("Next review:** Passed review for Résumé v2 + cover letter v1.", text)
        self.assertNotIn("characters", self.main_text(at))  # character counts are technical details only
        # The first selected decision is the response to the Judge's feedback; its options are the recorded tool set.
        resp = next(e for e in ev if e.get("kind") == "tool_call" and e["tool"] == "save_resume_draft"
                    and e["seq"] > next(r["seq"] for r in ev if r.get("kind") == "review"))
        sets = json.loads((run_dir / "tool_sets.json").read_text(encoding="utf-8"))
        offered = [sy.action(t) for t in sets[resp["tool_set"]]["tool_names"]]
        chips = re.findall(r'<span class="chip (?:pick)?">([^<]+)</span>',
                           next(m.value for m in at.markdown if "Reopened a draft" in m.value and "chip" in m.value))
        self.assertEqual(chips, offered)
        self.assertRegex(text, r"\*\*Decision \d+ of \d+\*\* · Wrote a résumé draft \(Résumé v2\)")
        self.assertNotIn("Recommended a job", self.main_text(at))  # Preparer page: Preparer events only
        self.assert_no_leaks(at, "Preparer")

        self.nav(at, "Judge")
        text = self.md(at)
        self.assertIn("#### Review 1 — Changes needed", text)
        self.assertIn("#### Review 2 — Passed review", text)
        self.assertIn("Checks document claims against the candidate's evidence.", text)
        self.assertIn("**Preparer's response**", text)
        self.assertIn("Known limitations", text)
        self.assertNotIn("tool-selecting agent", text.replace("not a tool-selecting agent", ""))
        self.assert_no_leaks(at, "Judge")

        self.nav(at, "Scout")
        text = self.md(at)
        self.assertIn("You selected a preparation run", text)
        self.assertIn("Original Scout assessment", text)
        self.assertIn("Posting availability check: open when checked", text)
        main = self.main_text(at)
        for prep_only in ("Wrote a résumé draft", "Asked the Judge for a review", "Saved the application for your review"):
            self.assertNotIn(prep_only, main)  # no Preparer event is presented as a Scout step
        self.assertIn("Recommended a job", main)
        self.assert_no_leaks(at, "Scout")
        for page in ("History & Memory", "Evaluation", "Deployment"):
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
        self.assertNotIn("You selected a preparation run", self.md(at))
        self.nav(at, "Preparer")
        self.assertIn("Created your résumé and cover letter.", self.md(at))  # the preparation from that search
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

    def test_question_answer_persists_and_memory_editing(self):
        at = self.find_jobs(self.sign_in())
        self.jobs_tab(at, "Needs your answer")
        opener = next(b for b in at.button if b.key and b.key.startswith("ans-open-"))
        opener.click().run()
        self.assertIn("Why it matters:", self.md(at))
        ti = next(t for t in at.text_input if t.key and t.key.startswith("ans-"))
        cid = ti.key[4:]
        ti.input("Yes, certified in 2025.").run()
        self.nav(at, "Scout")  # navigating away and back keeps the unsent answer
        self.jobs_tab(at, "Needs your answer")
        next(b for b in at.button if b.key and b.key.startswith("ans-open-")).click().run() \
            if not [t for t in at.text_input if t.key == f"ans-{cid}"] else None
        self.assertEqual(at.text_input(key=f"ans-{cid}").value, "Yes, certified in 2025.")
        at.button(key=f"save-{cid}").click().run()
        self.assertIn("**Your answer:** “Yes, certified in 2025.”", self.md(at))
        self.assertTrue(any(b.key and b.key.startswith("resume-") for b in at.button))
        self.nav(at, "History & Memory")
        at.session_state["hist_sub"] = "Memory"
        at.session_state["hist_force"] = True
        at.run()
        self.assertIn("#### Saved answers (1)", self.md(at))
        self.assertIn("An answer is your own statement, not evidence", "\n".join(c.value for c in at.caption))
        self.assert_no_leaks(at, "Memory")
        at.text_input(key=f"m-ans-{cid}").input("No, only the course.").run()
        at.button(key=f"m-save-{cid}").click().run()
        self.assertIn("“No, only the course.”", self.md(at))
        at.button(key=f"m-del-{cid}").click().run()
        self.assertNotIn("No, only the course.", self.md(at))

    def test_dismiss_restore_and_delete_confirmation(self):
        at = self.find_jobs(self.sign_in())
        pid = self.first_match(at)
        at.button(key=f"dis-{pid}").click().run()
        self.assertIn("Dismissed (1)", [t.label for t in at.tabs])
        self.assertIn("22 available matches", self.md(at))
        self.jobs_tab(at, "Dismissed")
        at.button(key=f"restore-{pid}").click().run()
        self.assertIn("23 available matches", self.md(at))
        self.jobs_tab(at, "Matches")
        at.button(key=f"pv-{pid}").click().run()
        at.button(key="prepare").click().run()
        at.button(key=f"del-{pid}").click().run()
        text = self.md(at)
        self.assertIn("Delete Dana Whitcombe's application for", text)
        self.assertIn("It keeps: your spending record (no refund)", text)
        at.button(key=f"del-yes-{pid}").click().run()
        self.assertEqual(self.errors(at), [])
        self.assertIn("23 available matches", self.md(at))  # it can be prepared again

    def test_a_returned_preparation_needs_another_look_with_its_reason(self):
        at = self.find_jobs(self.sign_in())
        pid = self.prepare_first(at, prep="return_after_drafts")
        self.assertEqual(at.session_state["jobs_sub"], "Needs your answer")
        text = self.md(at)
        self.assertIn("**Needs another look.** The Preparer sent the job back without making an application: SCRIPTED return",
                      text)
        self.assertIn("Unreleased drafts kept: Cover letter v1, Résumé v1", "\n".join(c.value for c in at.caption))
        self.assertNotIn(f"open-{pid}", [b.key for b in at.button])  # not presented as a prepared application
        self.assert_no_leaks(at, "Needs another look")
        calls = len(live_fixture.CALLS)
        next(b for b in at.button if b.key and b.key.startswith("att-open-prep-")).click().run()
        self.assertEqual(at.session_state["page"], "Preparer")
        self.assertIn("Needs another look", self.md(at))
        self.assertIn("not an application package", "\n".join(c.value for c in at.caption))
        self.assertEqual(sorted(d.label for d in at.get("download_button")),
                         ["Draft Cover letter v1 (PDF)", "Draft Résumé v1 (PDF)"])
        self.assertEqual(len(live_fixture.CALLS), calls)

    def test_an_invalid_review_is_not_a_finding_about_the_candidate(self):
        at = self.find_jobs(self.sign_in())
        self.prepare_first(at, judge="invalid")
        self.assertIn("**Review could not be validated.**", self.md(at))
        self.assertIn("This is not a finding about your qualifications.", self.md(at))
        next(b for b in at.button if b.key and b.key.startswith("att-open-prep-")).click().run()
        self.nav(at, "Judge")
        text = self.md(at)
        self.assertIn("#### Review 1 — Review could not be validated", text)
        self.assertIn("This is not a finding about the candidate's qualifications.", text)
        self.assertNotIn("Must change", text)
        self.assert_no_leaks(at, "Judge / invalid")

    def test_two_accounts_are_separate(self):
        self.find_jobs(self.sign_in("alice"))
        bob = self.sign_in("bob")
        self.assertIn("No search yet for Dana Whitcombe", self.md(bob))


class TestWithoutLiveConfiguration(AppBase):
    doubles = False

    def test_missing_key_is_shown_and_nothing_is_substituted(self):
        at = self.sign_in()
        self.assertEqual(self.errors(at), [])
        self.assertTrue(at.button(key="find-jobs").disabled)
        shown = self.main_text(at)
        self.assertIn("Searching is not available right now", shown)
        self.assertNotIn("OPENAI_API_KEY", shown)  # ordinary users never see configuration names
        self.assertNotIn("A search reads the configured", shown)  # the empty state does not invite a disabled search
        self.assertNotIn("TEST DOUBLE", self.md(at))
        self.nav(at, "Deployment")
        self.assertNotIn("Model key on this server", str([d.value for d in at.dataframe]))
        AppStore(self.root).add_account("admin", PW, "Admin", role="admin")
        adm = self.sign_in("admin")
        details = "\n".join(m.value for m in adm.markdown)
        self.assertIn("OPENAI_API_KEY", details)  # in the administrator's expandable section
        self.assertIn("switched off", details)
        self.assertEqual(live_fixture.CALLS, [])


if __name__ == "__main__":
    unittest.main()
