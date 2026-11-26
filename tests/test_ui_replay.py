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


if __name__ == "__main__":
    unittest.main()
