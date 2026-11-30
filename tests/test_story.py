"""aiapply.story: plain-language stories built only from recorded events.

Uses the tracked LIVE M2 trace (evidence/workflow/LIVE-m2-planted-claim-…): a real Judge block on a planted
leadership claim, a model-chosen revision, a clear recheck, and a refused queue followed by read_posting."""

from __future__ import annotations

import json
import unittest

from aiapply import replay as rp
from aiapply import story as sy
from aiapply.evidence import REPO_ROOT

M2 = REPO_ROOT / "evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c"


def m2():
    t = json.loads((M2 / "trace.json").read_text(encoding="utf-8"))
    ds = [d for d in rp.decisions("m2-live") if d.agent == "preparer"]

    def load(ref):
        p = M2 / ref
        return json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" and p.exists() else None
    return t, t["timeline"], ds, sy.draft_contents(t["timeline"], load)


class TestRevisionFromTheLiveTrace(unittest.TestCase):
    def test_the_exact_original_and_revised_sentences(self):
        t, ev, ds, drafts = m2()
        self.assertEqual(sorted(drafts), ["cover_letter-v1", "resume-v1", "resume-v2"])  # seeded v1 from its file
        revs = sy.revisions(ev, drafts)
        self.assertEqual(len(revs), 1)
        v = revs[0]
        self.assertIn("Led a five-person cross-functional team", v["original"]["text"])
        self.assertNotIn("Led a five-person", v["revised"]["text"])
        self.assertEqual(v["revised"]["text"],
                         drafts["resume-v2"]["sections"][1]["entries"][0]["bullets"][0]["text"])
        self.assertEqual((v["revised_version"], v["recheck"]["status"]), ("resume-v2", "clear"))
        a, rem, add, z = sy.word_diff(v["original"]["text"], v["revised"]["text"])
        self.assertEqual(" ".join(x for x in (a, add, z) if x), v["revised"]["text"])
        self.assertEqual(" ".join(x for x in (a, rem, z) if x), v["original"]["text"])

    def test_story_milestones_and_loops_reflect_what_happened(self):
        t, ev, ds, drafts = m2()
        s = sy.preparer_story(ev, t["outcome"]["status"], drafts)
        self.assertEqual(s["milestones"], ["Started from supplied drafts", "Received feedback", "Revised résumé", "Passed review",
                                           "Saved application"])
        self.assertEqual([lp["name"] for lp in s["loops"]],
                         ["Judge feedback → revision → new review", "Software check refused → model chose a fix"])
        self.assertNotIn("Page length", " ".join(lp["name"] for lp in s["loops"]))  # not exercised, not shown
        self.assertIn("The replacement wasn't predefined.", sy.repair_explanation(s, live=True))

    def test_a_run_without_feedback_does_not_claim_a_revision(self):
        t, ev, ds, drafts = m2()
        first = [e for e in ev if e.get("seq", 0) < 9]  # before the first review
        s = sy.preparer_story(first, "running", drafts)
        self.assertEqual(s["revisions"], [])
        self.assertNotIn("Revised", " ".join(s["milestones"]))
        self.assertNotIn("passed review", s["headline"])


class TestDecisionsAndTimeline(unittest.TestCase):
    def test_options_are_the_recorded_tool_set_of_that_turn(self):
        t, ev, ds, _ = m2()
        sets = json.loads((M2 / "tool_sets.json").read_text(encoding="utf-8"))
        for d in ds:
            call = next(e for e in ev if e.get("seq") == d.seq)
            v = sy.decision_view(d, ev)
            self.assertEqual(v["options"], [sy.option(x) for x in sets[call["tool_set"]]["tool_names"]])

    def test_timeline_has_only_the_agents_own_events_in_order(self):
        t, ev, ds, _ = m2()
        items = sy.timeline(ev, "preparer", ds)
        seqs = [i["seq"] for i in items]
        self.assertEqual(seqs, sorted(seqs))
        self.assertEqual(sum(1 for i in items if i["kind"] == sy.CHOICE), len(ds))
        self.assertTrue(any(i["kind"] == sy.RULE and "The posting must be read first" in i["text"] for i in items))
        self.assertTrue(any(i["kind"] == sy.INFO and i["text"].startswith("Judge: Needs revision") for i in items))
        self.assertEqual(sy.timeline(ev, "scout", []), [])  # no Preparer event is attributed to the Scout

    def test_older_traces_without_tool_sets_say_so(self):
        d = rp.decisions("m1a-live")[0]
        self.assertIsNone(sy.decision_view(d, rp.load_trace("m1a-live").get("timeline") or [])["options"])


class TestWording(unittest.TestCase):
    def test_humanize_hides_internal_names(self):
        s = sy.humanize("read the posting with read_posting before queuing resume-v2 (run prep-20261127T010203Z-d6de3b, "
                        "pv-5f521747eb3980cd:job-01)")
        for raw in ("read_posting", "resume-v2", "prep-2026", "pv-5f52"):
            self.assertNotIn(raw, s)
        self.assertIn("résumé v2", s)
        self.assertIn("job-01", s)

    def test_statuses_and_labels(self):
        self.assertEqual(sy.run_outcome({"status": "queued"}), "Ready for your review")
        self.assertEqual(sy.run_outcome({"status": "returned_to_scout"}), "Needs another look")
        self.assertEqual(sy.REVIEW["invalid"], "Review couldn't be used")
        self.assertEqual(sy.doc_version("cover_letter-v3"), "Cover letter v3")
        self.assertEqual(sy.when("2026-11-27T01:02:44+00:00"), "Nov 27, 2026, 01:02 UTC")
        self.assertEqual(sy.result_text("queue_for_review", {}, ok=False,
                                        names={}).startswith("A software check refused it"), True)

    def test_no_explanation_uses_the_word_deterministic(self):
        src = (REPO_ROOT / "aiapply/story.py").read_text(encoding="utf-8") + \
            (REPO_ROOT / "streamlit_app.py").read_text(encoding="utf-8")
        self.assertNotIn("deterministic", src.casefold())


if __name__ == "__main__":
    unittest.main()
