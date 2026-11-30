"""The UI refinement (2026-11-27): wording that matches what happened, requirements read against the posting's own
headings, and the qualification-type regression found in the Global Operations Specialist assessment.

All offline: the tracked LIVE M2 trace and small hand-written posting texts. No model call, no live data."""

from __future__ import annotations

import json
import unittest

from aiapply import replay as rp
from aiapply import story as sy
from aiapply.evidence import REPO_ROOT
from aiapply.scout.requirements import current_state, requirement_category, stated_hard_requirements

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


SHIPMENT = "Execute ocean and air shipment lifecycle operations with strong attention to detail"
COMMS = "Maintain communications with transportation and warehousing partners and work cross-functionally"


class TestDisplayAgreesWithPreparationGating(unittest.TestCase):
    """The UI's requirement groups must be the classification preparation gates on, never a heading guess."""

    @staticmethod
    def html(reqs, _titles, text):
        """The group captions and notes the page renders from ``story.group_requirements``."""
        groups = sy.group_requirements(reqs, text)
        return groups, [n for items in groups.values() for _q, n in items if n]

    def test_regression_a_required_item_under_a_duties_heading_stays_required_and_is_flagged(self):
        # Before the fix the display moved this row to "Job duties" while gating still counted it as a hard
        # requirement: shown as a duty, blocking as a qualification.
        reqs = [{"requirement": COMMS, "required": True, "status": "not_established", "evidence_refs": []}]
        groups, notes = self.html(reqs, {}, POSTING)
        self.assertEqual((len(groups["required"]), len(groups["duty"])), (1, 0))
        self.assertTrue(notes and "counts toward the fit assessment" in notes[0], notes)
        st = current_state("recommended", reqs, [], [])  # fit-2026-11-30: a stated requirement, disclosed as a gap
        self.assertEqual((st["current_disposition"], st["gaps"]), ("recommended", [COMMS]))

    def test_a_duty_correction_moves_the_row_and_the_gate_together(self):
        reqs = [{"requirement": COMMS, "required": True, "status": "met", "evidence_refs": ["pv-x:skill-05"]},
                {"requirement": "Fluency in English", "required": True, "status": "met", "evidence_refs": ["pv-x:job-01"]}]
        corr = [{"kind": "requirement", "requirement": COMMS, "required": 0, "category": "duty",
                 "status": "not_established", "evidence_refs": ["pv-x:skill-05"], "note": "a duty", "disposition": None}]
        st = current_state("recommended", reqs, [], corr)
        row = next(q for q in st["requirements"] if q["requirement"] == COMMS)
        self.assertEqual((requirement_category(row), row["required"]), ("duty", False))
        self.assertEqual((st["current_disposition"], st["unresolved"]), ("recommended", []))  # a duty never gates
        self.assertTrue(reqs[0]["required"] and reqs[0]["status"] == "met")  # the historical assessment is unchanged
        groups, notes = self.html(st["requirements"], {}, POSTING)
        self.assertEqual([q["requirement"] for q, _ in groups["duty"]], [COMMS])
        self.assertEqual([q["requirement"] for q, _ in groups["required"]], ["Fluency in English"])
        self.assertEqual(notes, [])

    def test_an_unmatched_required_item_is_still_required(self):
        reqs = [{"requirement": SHIPMENT, "required": True, "status": "met", "evidence_refs": []}]
        groups, _ = self.html(reqs, {}, "")  # no posting text: no headings at all
        self.assertEqual(len(groups["required"]), 1)

    def test_the_ui_and_the_gate_read_headings_the_same_way(self):
        text = """In this role, you will need:
- 3+ years of SQL experience

You will:
- Build weekly reports

What you'll do:
- Own the dock schedule

Preferred qualifications:
- Tableau certification
"""
        gate = set(stated_hard_requirements(text))
        ui = {line: k for k, _h, line in sy.posting_sections(text)}
        self.assertEqual(gate, {"3+ years of SQL experience"})
        self.assertEqual({l for l, k in ui.items() if k == "required"}, gate)  # previously "In this role" read as duties
        self.assertEqual(ui["Build weekly reports"], "duty")
        self.assertEqual(ui["Own the dock schedule"], "duty")
        self.assertEqual(ui["Tableau certification"], "preferred")

    def test_a_neutral_sub_heading_keeps_its_section_instead_of_borrowing_another_section(self):
        # Shape of a saved Flexport posting: "Hard Skills" under "You Should Have", and a duty line shares most of
        # the requirement's words. The requirement matches its own line, which keeps the required section's type.
        text = """You Will:
- Partner with Data Analytics on KPIs for Sales and Operations business leaders.

You Should Have:
Hard Skills
- 3-5 years of experience in FP&A, Business Operations, or Data Analytics. Logistics experience is a plus.
"""
        req = {"requirement": "3-5 years of experience in FP&A, Business Operations, or Data Analytics", "required": True}
        src = sy.requirement_source(req["requirement"], sy.posting_sections(text))
        self.assertEqual(src["heading"], "You Should Have > Hard Skills")
        self.assertIsNone(sy.requirement_review(req, src))  # the posting's line says "is a plus" only for logistics

    def test_category_falls_back_to_the_recorded_flag(self):
        self.assertEqual(requirement_category({"required": True}), "required")
        self.assertEqual(requirement_category({"required": False}), "preferred")
        self.assertEqual(requirement_category({"required": True, "category": "duty"}), "duty")


class TestDutyCorrectionStorage(unittest.TestCase):
    def test_an_older_database_gains_the_column_and_a_duty_correction_round_trips(self):
        import shutil, sqlite3, tempfile
        from pathlib import Path
        from aiapply.accounts import AppStore
        from aiapply.accountspace import AccountSpace
        root = Path(tempfile.mkdtemp(prefix="aiapply-duty-"))
        self.addCleanup(shutil.rmtree, root, True)
        app = AppStore(root)
        acct = app.add_account("alice", "correct horse battery 1", "Alice")
        space = AccountSpace(app, acct)
        c = sqlite3.connect(space.db_path)
        self.addCleanup(c.close)
        with c:  # recreate the table as it was before the category column
            c.execute("DROP TABLE assessment_corrections")
            c.execute("CREATE TABLE assessment_corrections (id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id TEXT NOT "
                      "NULL, posting_id TEXT NOT NULL, kind TEXT NOT NULL, requirement TEXT, required INTEGER, status "
                      "TEXT, evidence_refs TEXT, disposition TEXT, note TEXT NOT NULL, source TEXT NOT NULL, created_at "
                      "TEXT NOT NULL)")
            c.execute("INSERT INTO assessment_corrections(profile_id, posting_id, kind, requirement, required, status, "
                      "evidence_refs, note, source, created_at) VALUES ('dana-whitcombe','p1','requirement','Old',0,"
                      "'met','[]','older row','test','2026-11-26T00:00:00+00:00')")
        space = AccountSpace(app, acct)  # reopening migrates in place
        space.add_correction("dana-whitcombe", "p1", kind="requirement", requirement=COMMS, category="duty",
                             status="not_established", evidence_refs=[], note="a duty", source="test")
        rows = space.corrections("dana-whitcombe", "p1")
        self.assertEqual([(r["requirement"], r["category"], r["required"]) for r in rows],
                         [("Old", None, 0), (COMMS, "duty", 0)])
        with self.assertRaises(ValueError):
            space.add_correction("dana-whitcombe", "p1", kind="requirement", requirement="x", category="optional",
                                 note="n", source="t")


if __name__ == "__main__":
    unittest.main()
