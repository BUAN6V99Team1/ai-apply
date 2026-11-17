"""Replay adapter (M4a) and the workspace app (M4 redesign) via streamlit.testing.v1.AppTest."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

from aiapply import replay as rp
from aiapply.evidence import REPO_ROOT

M2 = "LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c"


class TestDecisionsMatchSourceEvents(unittest.TestCase):
    def test_every_catalog_run_loads(self):
        for c in rp.CATALOG:
            ds = rp.decisions(c["key"])
            self.assertTrue(ds, c["key"])
            for seq in c["key_events"]:
                self.assertIsNotNone(rp.decision_by_seq(c["key"], seq), (c["key"], seq))

    def test_demo_a_queue_refusal_and_recovery(self):
        k = "m1b-live"
        q1, rd, q2 = (rp.decision_by_seq(k, s) for s in (25, 27, 29))
        self.assertEqual((q1.tool, q1.selected_by, q1.result["ok"], q1.result["seq"]), ("queue_for_review", "LIVE", False, 26))
        self.assertEqual((rd.tool, rd.preceding["seq"], rd.preceding["origin"]), ("read_posting", 26, "enforced code check"))
        self.assertTrue(rd.preceding["derived"])  # v1 trace: link derived from event order
        self.assertEqual((q2.result["ok"], q2.result["seq"]), (True, 30))
        for f in ("resume_version", "cover_letter_version"):
            self.assertEqual(q1.arguments[f], q2.arguments[f])
        handoff = rp.decision_by_seq(k, 9)
        self.assertEqual((handoff.agent, handoff.tool, handoff.preceding["seq"]), ("scout", "handoff_to_preparer", 8))
        render = rp.decision_by_seq(k, 21)
        self.assertIn("2 page(s)", render.result["summary"])

    def test_demo_b_judge_cycle(self):
        k = "m2-live"
        rq, sv, rq2 = (rp.decision_by_seq(k, s) for s in (9, 12, 18))
        self.assertEqual([s["seq"] for s in rq.side_events], [10])
        self.assertEqual(rq.side_events[0]["origin"], "independent judge")
        self.assertEqual((sv.preceding["seq"], sv.preceding["origin"], sv.preceding["derived"]),
                         (11, "independent judge (validated by code)", False))
        self.assertIn("save_resume_draft", sv.offered)
        self.assertEqual(sv.artifacts, ["preparer-1/drafts/resume-v2.json"])
        self.assertIn("CLEAR", rq2.side_events[0]["summary"])
        self.assertTrue(rp.draft_passage(k, "resume-v1", "sections[1].entries[0].bullets[0]").startswith("Led a five-person"))
        self.assertTrue(rp.draft_passage(k, "resume-v2", "sections[1].entries[0].bullets[0]").startswith("Wrote the SQL extract"))

    def test_scripted_choices_are_labelled_scripted(self):
        for k in ("scripted-overlong", "scripted-return"):
            self.assertTrue(all(d.selected_by == "SCRIPTED" for d in rp.decisions(k)), k)
        self.assertIn("3 page(s)", rp.decision_by_seq("scripted-overlong", 4).result["summary"])

    def test_old_traces_degrade_gracefully(self):
        for k in ("m1b-live", "scripted-overlong", "m1a-live"):
            d = rp.decisions(k)[0]
            self.assertIsNone(d.offered)
            self.assertEqual(d.offered_source, rp.NOT_RECORDED)
        first = rp.decisions("m1a-live")[0]
        self.assertEqual((first.seq, first.step, first.preceding["origin"]), (None, 1, "scenario setup (seeded)"))


class TestArtifactResolution(unittest.TestCase):
    def test_portable_old_and_windows_refs_resolve_inside_bundle(self):
        want = (REPO_ROOT / "evidence/workflow" / M2 / "preparer-1/package/resume.pdf").resolve()
        for ref in ("preparer-1/package/resume.pdf",
                    f"runs/workflow/live/{M2}/preparer-1/package/resume.pdf",
                    "preparer-1" + chr(92) + "package" + chr(92) + "resume.pdf"):
            self.assertEqual(rp.resolve_artifact("m2-live", ref), want, ref)

    def test_unsafe_or_unknown_refs_are_rejected(self):
        for ref in ("../../../README.md", "preparer-1/../../../../aiapply/replay.py", str(REPO_ROOT / "README.md"),
                    "runs/history.sqlite3", "preparer-1/package/missing.pdf", "", None):
            self.assertIsNone(rp.resolve_artifact("m2-live", ref), ref)

    def test_live_packages_have_working_documents_and_distinct_statuses(self):
        items = {i.key: i for i in rp.queue_items()}
        for k in ("m1b-live", "m2-live"):
            for f in ("resume.pdf", "cover_letter.pdf", "evidence_brief.md"):
                self.assertTrue(items[k].files[f].is_file(), (k, f))
            self.assertEqual(items[k].mode, "LIVE")
        self.assertTrue(items["m1b-live"].judge.startswith("Not reviewed by the judge"))
        self.assertIn("CLEAR", items["m2-live"].judge)
        self.assertIn("resume-v2 + cover_letter-v1", items["m2-live"].judge)
        self.assertEqual(items["m3-closed"].status, "Held: not queued")
        self.assertIn("no longer lists", items["m3-closed"].held_reason)
        self.assertEqual(items["m1b-live"].source_kind, "Fictional saved posting (synthetic fixture)")

    def test_availability_example_is_from_saved_evidence(self):
        ex = rp.availability_example()
        self.assertEqual(ex["capture"]["employer_page"]["status"], 200)
        self.assertEqual(ex["capture"]["official_posting_endpoint"]["status"], 404)
        self.assertEqual(ex["check"]["result"], "closed")


class TestStreamlitApp(unittest.TestCase):
    """The workspace app in Streamlit's test harness (sample mode: SCRIPTED choices, real tools, a temp sandbox)."""

    def app(self):
        from streamlit.testing.v1 import AppTest
        return AppTest.from_file(str(REPO_ROOT / "streamlit_app.py"), default_timeout=180)

    @staticmethod
    def no_errors(at):
        return [str(e.value)[:300] for e in at.exception]

    def journey(self, at):
        at.button(key="find-jobs").click().run()
        radio = next(r for r in at.radio if r.label == "Select one job to prepare")
        radio.set_value("Operations Analyst II · Brightwater Home Goods").run()
        at.button(key="generate").click().run()
        return at

    def test_candidate_journey_without_api_key(self):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "AIAPPLY_LOCAL_WORKSPACE")}
        with mock.patch.dict(os.environ, env, clear=True):
            at = self.app().run()
            self.assertEqual(self.no_errors(at), [])
            self.assertEqual(at.radio(key="tab").value, "Workspace")
            self.assertFalse(at.button(key="find-jobs").disabled)
            self.journey(at)
            self.assertEqual(self.no_errors(at), [])
            self.assertTrue(any("Ready for your review" in s.value for s in at.success))
            self.assertFalse(any("submitted to" in m.value.lower() for m in at.markdown))
            at.toggle(key="pv-resume").set_value(True).run()
            at.toggle(key="pv-cover_letter").set_value(True).run()
            self.assertGreaterEqual(sum(t.label == "Page 1" for t in at.text_area), 2)
            self.assertTrue(any("#" in e.label and "Scout searched" in e.label for e in at.expander))  # activity panel
            for tab in ("Scout", "Preparer", "Judge", "Evaluation"):
                at.radio(key="tab").set_value(tab).run()
                self.assertEqual(self.no_errors(at), [], tab)
                self.assertTrue(any("Operations Analyst II at Brightwater Home Goods" in m.value for m in at.markdown), tab)
            at.radio(key="tab").set_value("Workspace").run()
            at.button(key="generate").click().run() if not at.button(key="generate").disabled else None
            self.assertTrue(at.button(key="generate").disabled)  # a prepared job cannot be started twice

    def test_switching_profile_clears_the_previous_candidates_results(self):
        at = self.journey(self.app().run())
        labels = at.selectbox(key="cand_pick").options
        at.selectbox(key="cand_pick").set_value(next(l for l in labels if l.startswith("Priya Raman"))).run()
        self.assertEqual(self.no_errors(at), [])
        self.assertFalse([r for r in at.radio if r.label == "Select one job to prepare"])
        self.assertFalse(any("Brightwater" in m.value for m in at.markdown))
        at.radio(key="tab").set_value("Scout").run()
        self.assertTrue(any("Nothing to explain yet" in i.value for i in at.info))
        at.radio(key="tab").set_value("Workspace").run()
        at.button(key="find-jobs").click().run()
        radio = next(r for r in at.radio if r.label == "Select one job to prepare")
        self.assertEqual(radio.options, ["Continuous Improvement Analyst · Keystone Ridge Foods"])  # fewer than ten

    def test_reuse_then_purge_then_generate_again(self):
        at = self.journey(self.app().run())
        at.button(key="find-jobs").click().run()  # refresh: the prepared job is marked, nothing is regenerated
        self.assertTrue(any("Application already prepared" in m.value for m in at.markdown))
        at.button(key="reuse-jp-2026-0388").click().run()
        self.assertTrue(any("Opened saved application · $0 spent" in s.value for s in at.success))
        steps = [e.label for e in at.expander if " · " in e.label and e.label.startswith("#")]
        self.assertEqual(sum("Scout finished the search" in x for x in steps), 1)  # one search + its own preparation
        self.assertEqual(sum("Reserved this job" in x for x in steps), 1)
        at.button(key="purge-open").click().run()
        self.assertTrue(any("does not refund" in m.value for m in at.markdown))
        at.button(key="purge-confirm").click().run()
        self.assertTrue(any("Purged" in i.value and "No model was called" in i.value for i in at.info))
        self.assertEqual(at.button(key="generate").label, "Generate again")
        at.button(key="generate").click().run()
        self.assertTrue(any("Ready for your review" in s.value for s in at.success))

    def test_deep_links_are_validated_and_old_links_still_open(self):
        at = self.app()
        at.query_params["page"] = "activity"
        at.query_params["run"] = "../../etc"
        at.run()
        self.assertEqual(self.no_errors(at), [])
        at = self.app()
        at.query_params["page"] = "activity"
        at.query_params["run"] = "m2-live"
        at.query_params["seq"] = "12"
        at.run()
        self.assertEqual(self.no_errors(at), [])
        self.assertEqual(at.radio(key="tab").value, "Preparer")
        self.assertTrue(any("#12 · Preparer · save_resume_draft" in m.value for m in at.markdown))
        at.radio(key="tab").set_value("Judge").run()
        self.assertTrue(any("Led a five-person" in i.value for i in at.info))
        self.assertTrue(any("Wrote the SQL extract" in s.value for s in at.success))

    def test_browsing_never_builds_a_paid_client_and_writes_nothing_shared(self):
        code = r'''
import os, sys, json
from pathlib import Path
os.environ.pop("OPENAI_API_KEY", None); os.environ.pop("AIAPPLY_LOCAL_WORKSPACE", None)
root = Path.cwd()
import openai
def refuse(*a, **k):
    raise AssertionError("a paid OpenAI client was constructed")
openai.OpenAI.__init__ = refuse
def snap():
    return {str(p): p.stat().st_mtime_ns for p in (root / "evidence").rglob("*") if p.is_file()}
before, ws_before = snap(), (root / "runs" / "workspace").exists()
from streamlit.testing.v1 import AppTest
at = AppTest.from_file(str(root / "streamlit_app.py"), default_timeout=180).run()
at.button(key="find-jobs").click().run()
r = next(x for x in at.radio if x.label == "Select one job to prepare")
r.set_value("Operations Analyst II · Brightwater Home Goods").run()
at.button(key="generate").click().run()
for t in ("Scout", "Preparer", "Judge", "Evaluation"):
    at.radio(key="tab").set_value(t).run()
print(json.dumps({"exceptions": [str(e.value)[:200] for e in at.exception],
                  "evidence_unchanged": snap() == before,
                  "repo_workspace_created": (not ws_before) and (root / "runs" / "workspace").exists(),
                  "sandbox_in_temp": not str(at.session_state["sandbox"]).startswith(str(root))}))
'''
        out = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, timeout=600)
        result = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(result, {"exceptions": [], "evidence_unchanged": True, "repo_workspace_created": False,
                                  "sandbox_in_temp": True})


if __name__ == "__main__":
    unittest.main()
