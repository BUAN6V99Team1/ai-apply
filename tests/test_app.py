"""The signed-in Streamlit app via streamlit.testing.v1.AppTest, with offline doubles (fixture boards, scripted model).

Each test gets its own data root. The provider double is labelled TEST DOUBLE in the app."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.evidence import REPO_ROOT
from tests import live_fixture

PW = "correct horse battery"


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

    def find_jobs(self, at):
        at.button(key="find-jobs").click().run()
        return at


class TestSignIn(AppBase):
    def test_unauthenticated_visitors_see_only_the_sign_in_screen(self):
        at = self.at().run()
        self.assertEqual(self.errors(at), [])
        self.assertTrue(any(b.label == "Sign in" for b in at.button))
        self.assertFalse([r for r in at.radio if r.key == "page"])
        bad = self.sign_in("alice", "wrong password!")
        self.assertTrue(any("Sign-in failed" in e.value for e in bad.error))
        self.assertFalse([r for r in bad.radio if r.key == "page"])

    def test_sign_in_shows_the_profile_context_and_sign_out_clears_it(self):
        at = self.sign_in()
        self.assertEqual(self.errors(at), [])
        self.assertEqual(at.selectbox(key="profile_pick").value, "Dana Whitcombe")
        self.assertNotIn("Profile: Dana Whitcombe", self.md(at))  # the name is shown once, in the selector
        self.assertEqual(at.radio(key="page").options,
                         ["Jobs", "Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Deployment"])
        self.assertIn("TEST DOUBLE", self.md(at))
        at.button(key="signout").click().run()
        self.assertTrue(any(b.label == "Sign in" for b in at.button))
        self.assertFalse([s for s in at.selectbox if s.key == "profile_pick"])


class TestJourney(AppBase):
    def test_find_page_preview_select_prepare_and_documents(self):
        at = self.find_jobs(self.sign_in())
        self.assertEqual(self.errors(at), [])
        text = self.md(at)
        self.assertIn("showing 1–10 of 23 assessed matches", text)
        self.assertIn("23 matches found across 2 employers.", text)  # concise outcome on Jobs
        self.assertNotIn("postings fetched", text)  # detailed counts live in the Scout tab
        self.assertIn("Page 1 of 3", text)
        at.button(key="pg-next").click().run()
        self.assertIn("showing 11–20 of 23", self.md(at))
        at.button(key="pg-next").click().run()
        self.assertIn("showing 21–23 of 23", self.md(at))
        self.assertTrue(at.button(key="pg-next").disabled)
        at.button(key="pg-prev").click().run()
        at.button(key="pg-prev").click().run()
        calls = len(live_fixture.CALLS)
        first = next(b for b in at.button if b.key and b.key.startswith("pv-") and b.key != "pv-close")
        pid = first.key[3:]
        first.click().run()
        self.assertIn("Requirements:", self.md(at))  # the full posting text, inside the app
        self.assertTrue(at.button(key="prepare").disabled)  # previewing is not selecting
        at.button(key=f"sel-{pid}").click().run()
        self.assertFalse(at.button(key="prepare").disabled)
        self.assertEqual(len(live_fixture.CALLS), calls)  # paging, previewing, and selecting made no model call
        at.button(key="prepare").click().run()
        self.assertEqual(self.errors(at), [])
        self.assertTrue(any("Prepared: the résumé and cover letter are ready" in s.value for s in at.success))
        self.assertIn("showing 1–10 of 22", self.md(at))  # the prepared job left the list; the slot was refilled
        self.assertEqual(len(at.get("download_button")), 2)  # documents open after preparing: résumé + letter
        at.button(key=f"open-{pid}").click().run()  # toggles closed
        self.assertEqual(len(at.get("download_button")), 0)
        at.button(key=f"open-{pid}").click().run()
        self.assertEqual(len(at.get("download_button")), 2)
        at.toggle(key=f"pvdoc-resume-{pid}").set_value(True).run()
        self.assertTrue(any(t.label == "Page 1" for t in at.text_area))
        for page in ("Scout", "Preparer", "Judge", "History & Memory", "Evaluation", "Deployment"):
            at.radio(key="page").set_value(page).run()
            self.assertEqual(self.errors(at), [], page)
        at.radio(key="page").set_value("Judge").run()
        self.assertIn("Decision · Input · Comparison", self.md(at))
        at.radio(key="page").set_value("History & Memory").run()
        opener = next(b for b in at.button if b.key and b.key.startswith("h-open-search"))
        opener.click().run()  # the search run: the Scout tab opens with its coverage expanded
        text = self.md(at)
        self.assertIn("Fetched listings: **30**", text)
        self.assertIn("assessed by the Scout: **27**", text)
        self.assertGreaterEqual(len(at.table), 1)  # the per-employer coverage table

    def test_dismiss_restore_delete_confirmation_and_saved_run_view(self):
        at = self.find_jobs(self.sign_in())
        dismiss = next(b for b in at.button if b.key and b.key.startswith("dis-"))
        pid = dismiss.key[4:]
        dismiss.click().run()
        self.assertIn("of 22 assessed matches", self.md(at))
        at.button(key=f"restore-{pid}").click().run()
        self.assertIn("of 23 assessed matches", self.md(at))
        at.button(key=f"sel-{pid}").click().run()
        at.button(key="prepare").click().run()
        at.button(key=f"del-{pid}").click().run()
        text = self.md(at)
        self.assertIn("Delete Dana Whitcombe's application for", text)
        self.assertIn("It keeps: your spending record (no refund)", text)
        at.button(key=f"del-yes-{pid}").click().run()
        self.assertEqual(self.errors(at), [])
        self.assertIn("of 23 assessed matches", self.md(at))  # it can be prepared again
        at.radio(key="page").set_value("History & Memory").run()
        opener = next(b for b in at.button if b.key and b.key.startswith("h-open-search"))
        opener.click().run()
        self.assertEqual(at.radio(key="page").value, "Scout")
        self.assertIn("Viewing saved run", self.md(at))

    def test_question_answer_and_memory_editing(self):
        at = self.find_jobs(self.sign_in())
        self.assertIn("Needs your answer", self.md(at))
        ti = next(t for t in at.text_input if t.key and t.key.startswith("ans-"))
        cid = ti.key[4:]
        ti.input("Yes, certified in 2025.").run()
        at.button(key=f"save-{cid}").click().run()
        self.assertIn("“Yes, certified in 2025.”", self.md(at))
        self.assertTrue(any(b.key and b.key.startswith("resume-") for b in at.button))
        at.radio(key="page").set_value("History & Memory").run()
        self.assertIn("candidate-provided assertions", "\n".join(c.value for c in at.caption))
        at.text_input(key=f"m-ans-{cid}").input("No, only the course.").run()
        at.button(key=f"m-save-{cid}").click().run()
        self.assertIn("answer: “No, only the course.”", self.md(at))
        at.button(key=f"m-del-{cid}").click().run()
        self.assertNotIn("No, only the course.", self.md(at))

    def test_a_returned_preparation_shows_its_run_and_reason(self):
        at = self.find_jobs(self.sign_in())
        pid = next(b for b in at.button if b.key and b.key.startswith("sel-")).key[4:]
        at.button(key=f"sel-{pid}").click().run()
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_PREP": "return"}):
            at.button(key="prepare").click().run()
        self.assertEqual(self.errors(at), [])
        text = self.md(at)
        self.assertIn("Returned by the Preparer, no package was made. Reason: SCRIPTED return", text)
        self.assertNotIn(f"open-{pid}", [b.key for b in at.button])  # not presented as a prepared application
        att = next(b for b in at.button if b.key and b.key.startswith("att-open-prep-"))
        run_id = att.key[len("att-open-"):]
        att.click().run()
        self.assertEqual(at.radio(key="page").value, "Preparer")
        self.assertIn(run_id, self.md(at))  # the agent tab shows this exact run

    def test_a_return_after_drafts_keeps_them_reachable_as_unreleased(self):
        at = self.find_jobs(self.sign_in())
        pid = next(b for b in at.button if b.key and b.key.startswith("sel-")).key[4:]
        at.button(key=f"sel-{pid}").click().run()
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_PREP": "return_after_drafts"}):
            at.button(key="prepare").click().run()
        self.assertEqual(self.errors(at), [])
        caps = "\n".join(c.value for c in at.caption)
        self.assertIn("Unreleased drafts kept: cover_letter-v1, resume-v1", caps)
        self.assertNotIn("No drafts were saved", caps)
        calls = len(live_fixture.CALLS)
        next(b for b in at.button if b.key and b.key.startswith("att-open-prep-")).click().run()
        self.assertEqual(self.errors(at), [])
        self.assertIn("not an application package", "\n".join(c.value for c in at.caption))
        labels = sorted(d.label for d in at.get("download_button"))
        self.assertEqual(labels, ["Draft cover_letter-v1 (PDF)", "Draft resume-v1 (PDF)"])
        self.assertEqual(len(live_fixture.CALLS), calls)  # opening the run made no model call

    def test_two_accounts_are_separate(self):
        self.find_jobs(self.sign_in("alice"))
        bob = self.sign_in("bob")
        self.assertIn("No search yet for Dana Whitcombe", "\n".join(i.value for i in bob.info))


class TestWithoutLiveConfiguration(AppBase):
    doubles = False

    def test_missing_key_is_shown_and_nothing_is_substituted(self):
        at = self.sign_in()
        self.assertEqual(self.errors(at), [])
        self.assertTrue(at.button(key="find-jobs").disabled)
        shown = "\n".join([w.value for w in at.warning] + [m.value for m in at.markdown] + [i.value for i in at.info])
        self.assertIn("Searching is not available right now", shown)
        self.assertNotIn("OPENAI_API_KEY", shown)  # ordinary users never see configuration names
        self.assertNotIn("Find jobs searches", shown)  # the empty state does not invite a disabled search
        self.assertNotIn("TEST DOUBLE", self.md(at))
        AppStore(self.root).add_account("admin", PW, "Admin", role="admin")
        adm = self.sign_in("admin")
        details = "\n".join(m.value for m in adm.markdown)
        self.assertIn("OPENAI_API_KEY", details)  # in the administrator's expandable section
        self.assertIn("switched off", details)
        self.assertEqual(live_fixture.CALLS, [])


if __name__ == "__main__":
    unittest.main()
