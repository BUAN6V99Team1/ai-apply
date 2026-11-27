"""The UI refinement (2026-11-27): wording that matches what happened, requirements read against the posting's own
headings, and the qualification-type regression found in the Global Operations Specialist assessment.

All offline: the tracked LIVE M2 trace and small hand-written posting texts. No model call, no live data."""

from __future__ import annotations

import json
import unittest

from aiapply import replay as rp
from aiapply import story as sy
from aiapply.evidence import REPO_ROOT
from aiapply.scout.requirements import current_state

M2 = REPO_ROOT / "evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c"

# The shape of the Flexport "Global Operations Specialist" posting (duties, then qualifications); wording shortened.
POSTING = """As a Global Operations Specialist, you are responsible for executing the shipment lifecycle for Ocean & Air
shipments, ensuring data integrity is maintained at the highest standard, and proactively minimizing delays.

You will:

- Maintain communications with transportation and warehousing partners to facilitate the progress of shipments.

- Use metrics to spot opportunities to improve and deliver great performance in your role.

You should have:

- Bachelor's/Associate's degree OR 1+ year of relevant experience preferred. New graduates are encouraged to apply!

- Strong written and verbal communication skills.

- 2+ years of experience in logistics or supply chain (ocean freight knowledge is a plus)

- Proficient in Google Suite/Microsoft Suite (Sheets/Excel).
"""
DEGREE = "Bachelor's/Associate's degree or 1+ year of relevant experience preferred"


class TestWordingMatchesWhatHappened(unittest.TestCase):
    def test_only_a_successful_release_says_saved(self):
        self.assertEqual(sy.did("queue_for_review", True), "Saved the application for your review")
        self.assertEqual(sy.did("queue_for_review", False), "Tried to save the application")
        self.assertEqual(sy.did("queue_for_review", None), "Tried to save the application")
        self.assertEqual(sy.did("recommend_posting", False), "Tried to recommend the job")
        self.assertEqual(sy.action("queue_for_review"), "Tried to save the application")

    def test_the_live_m2_timeline_marks_the_refused_save_as_an_attempt(self):
        t = json.loads((M2 / "trace.json").read_text(encoding="utf-8"))
        ds = [d for d in rp.decisions("m2-live") if d.agent == "preparer"]
        texts = [i["text"] for i in sy.timeline(t["timeline"], "preparer", ds) if i["kind"] == sy.CHOICE]
        saves = [x for x in texts if "save the application" in x.lower() or "saved the application" in x.lower()]
        self.assertTrue(saves[0].startswith("Tried to save the application"), saves)  # refused: posting not read
        self.assertTrue(saves[-1].startswith("Saved the application for your review"), saves)  # released

    def test_options_are_offered_actions_not_past_events(self):
        t = json.loads((M2 / "trace.json").read_text(encoding="utf-8"))
        sets = json.loads((M2 / "tool_sets.json").read_text(encoding="utf-8"))
        for d in [d for d in rp.decisions("m2-live") if d.agent == "preparer"]:
            v = sy.decision_view(d, t["timeline"])
            call = next(e for e in t["timeline"] if e.get("seq") == d.seq)
            self.assertEqual(v["options"], [sy.option(x) for x in sets[call["tool_set"]]["tool_names"]])
            self.assertIn(v["chosen_option"], v["options"])
            for o in v["options"]:
                self.assertNotRegex(o, r"^(Wrote|Saved|Read a|Asked|Rendered|Reviewed)\b")

    def test_a_handover_is_not_shown_as_the_agents_own_next_decision(self):
        t = json.loads((M2 / "trace.json").read_text(encoding="utf-8"))
        ds = [d for d in rp.decisions("m2-live") if d.agent == "preparer"]
        for d in ds:
            for line in sy.decision_view(d, t["timeline"])["next"]:
                self.assertNotIn("Recommended a job", line)

    def test_known_run_issue_is_added_beside_the_recorded_reason(self):
        issue = sy.run_issue("LIVE-search-20261126T200704Z-7d3c2e")
        self.assertEqual(issue["incident"], "INC-009")
        self.assertIn("premature stop", issue["text"])
        self.assertIsNone(sy.run_issue("search-20261126T233106Z-b9c700"))


class TestRepairExplanation(unittest.TestCase):
    def story(self):
        t = json.loads((M2 / "trace.json").read_text(encoding="utf-8"))

        def load(ref):
            p = M2 / ref
            return json.loads(p.read_text(encoding="utf-8")) if p.suffix == ".json" and p.exists() else None
        return sy.preparer_story(t["timeline"], t["outcome"]["status"], sy.draft_contents(t["timeline"], load))

    def test_live_repair_is_explained_from_recorded_facts(self):
        text = sy.repair_explanation(self.story(), live=True)
        self.assertTrue(text.startswith("The model chose the repair. After the Judge challenged “"))
        self.assertIn("and requested another review, which passed.", text)
        self.assertTrue(text.endswith("The replacement wasn't predefined."))

    def test_scripted_runs_never_claim_a_model_choice(self):
        text = sy.repair_explanation(self.story(), live=False)
        self.assertIn("a script supplied the repair", text)
        self.assertNotIn("wasn't predefined", text)
        self.assertNotIn("The model chose", text)

    def test_no_repair_no_explanation(self):
        s = self.story()
        s["revisions"] = []
        self.assertIsNone(sy.repair_explanation(s, live=True))


class TestRequirementsAgainstThePosting(unittest.TestCase):
    def setUp(self):
        self.sections = sy.posting_sections(POSTING)

    def test_headings_separate_duties_from_qualifications(self):
        kinds = {k for k, _h, _l in self.sections}
        self.assertEqual(kinds, {"duty", "required"})
        src = sy.requirement_source("Maintain communications with transportation and warehousing partners", self.sections)
        self.assertEqual((src["kind"], src["heading"]), ("duty", "You will"))

    def test_regression_preferred_wording_recorded_as_required_is_flagged(self):
        src = sy.requirement_source(DEGREE, self.sections)
        self.assertEqual(src["kind"], "preferred")
        self.assertEqual(sy.requirement_review({"requirement": DEGREE, "required": True}, src),
                         "The posting's wording says preferred; the assessment records it as required.")
        self.assertIsNone(sy.requirement_review({"requirement": DEGREE, "required": False}, src))

    def test_a_marker_on_part_of_an_item_does_not_make_it_preferred(self):
        src = sy.requirement_source("2+ years of experience in logistics or supply chain", self.sections)
        self.assertEqual(src["kind"], "required")
        self.assertFalse(src["wording_preferred"])
        self.assertIsNone(sy.requirement_review({"requirement": "2+ years of experience in logistics or supply chain",
                                                 "required": True}, src))

    def test_no_confident_match_means_no_claim(self):
        src = sy.requirement_source("Active Top Secret clearance", self.sections)
        self.assertIsNone(src["kind"])
        self.assertIsNone(sy.requirement_review({"requirement": "Active Top Secret clearance", "required": True}, src))

    def test_correcting_the_type_keeps_the_original_and_does_not_change_eligibility(self):
        reqs = [{"requirement": DEGREE, "required": True, "status": "met", "evidence_refs": ["pv-x:edu-01"]},
                {"requirement": "Fluency in English", "required": True, "status": "met", "evidence_refs": ["pv-x:job-01"]}]
        before = current_state("recommended", reqs, [], [])
        corr = [{"kind": "requirement", "requirement": DEGREE, "required": 0, "status": "met",
                 "evidence_refs": ["pv-x:edu-01"], "note": "posting says preferred", "disposition": None}]
        after = current_state("recommended", reqs, [], corr)
        self.assertEqual(before["current_disposition"], after["current_disposition"], "recommended")
        self.assertEqual(after["unresolved"], [])
        self.assertFalse(next(q for q in after["requirements"] if q["requirement"] == DEGREE)["required"])
        self.assertTrue(reqs[0]["required"])  # the historical assessment is not edited


if __name__ == "__main__":
    unittest.main()
