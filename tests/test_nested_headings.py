"""Nested headings in a posting: one interpretation for the preparation gate and the display (offline, no model).

A neutral sub-heading ("Hard Skills", "Soft Skills") keeps its section's type; an explicit heading ("Preferred
qualifications", "Responsibilities") changes it; an unclear heading after a required section is kept for review
instead of silently dropping its bullets.
"""

import unittest

from aiapply import story as sy
from aiapply.scout.requirements import (current_state, heading_kind, item_preferred, material_hard_requirements,
                                        posting_items, review_lines, stated_hard_requirements,
                                        unassessed_hard_requirements)

# Shape of the saved Flexport Senior Financial Analyst posting.
REQ_HARD_SOFT = """About the role
- A short company line that is not a qualification.

You Should Have:
Hard Skills
- Education: Bachelor's degree in Finance, Economics, Accounting, or a related field. (required)
- Financial Modeling: Strong financial modeling and Excel skills.
- Technical Skillset: Demonstrated competency with relational databases (Snowflake, SQL).
Soft Skills
- Self-Starter: A growth mindset and high emotional intelligence.
- Time Management: Excellent time management and the flexibility to move between strategic and tactical work.

Benefits
- Medical, dental, and vision coverage; finance team stipend.
"""

PREF_HARD = """Requirements
- Proficiency in SQL for data analysis.

Preferred qualifications
Hard Skills
- Tableau certification.
- Experience with Python programming.
"""

REQ_TO_DUTIES = """Requirements
Hard Skills
- Proficiency in Excel for reporting.

Responsibilities
- Execute ocean and air shipment lifecycle operations.
Hard Skills
- Use Python programming to automate weekly reports.
"""

AMBIGUOUS = """Minimum qualifications
- 2+ years of experience in supply chain analytics.

An ideal candidate also has
- Experience with ERP systems such as NetSuite and SQL.
- A positive attitude.

Benefits
- Commuter and travel stipend.
"""

STATUS_MET = "met"


def req(text, status=STATUS_MET, required=True):
    return {"requirement": text, "required": required, "status": status, "evidence_refs": ["job-01"]}


class TestRequirementsThenHardSkills(unittest.TestCase):
    def test_the_bullets_keep_the_required_type_and_are_checked(self):
        kinds = {item[:20]: (kind, heading) for kind, heading, item in posting_items(REQ_HARD_SOFT)}
        self.assertEqual(kinds["Financial Modeling: "], ("required", "You Should Have > Hard Skills"))
        self.assertEqual(heading_kind("Hard Skills"), "neutral")  # no type of its own
        hard = material_hard_requirements(REQ_HARD_SOFT)
        self.assertEqual(len(hard), 3)
        self.assertTrue(all(h.startswith(("Education", "Financial", "Technical")) for h in hard))

    def test_an_omitted_hard_skill_holds_the_job_and_an_assessed_one_does_not(self):
        reqs = [req("Bachelor's degree in Finance, Economics, or Accounting"),
                req("Strong financial modeling and Excel skills")]
        missing = unassessed_hard_requirements(REQ_HARD_SOFT, reqs)
        self.assertEqual([m[:20] for m in missing], ["Technical Skillset: "])
        st = current_state("recommended", reqs, [], [], REQ_HARD_SOFT)
        self.assertEqual(st["current_disposition"], "held")
        self.assertEqual(st["unresolved"], ["not yet assessed: " + missing[0]])
        reqs.append(req("Competency with relational databases (Snowflake, SQL)"))
        self.assertEqual(current_state("recommended", reqs, [], [], REQ_HARD_SOFT)["current_disposition"], "recommended")

    def test_recorded_unassessed_items_are_never_dropped_by_a_reread(self):
        st = current_state("recommended", [req("Financial modeling and Excel")], ["Ability to travel 25%"], [],
                           REQ_HARD_SOFT)
        self.assertIn("not yet assessed: Ability to travel 25%", st["unresolved"])


class TestRequirementsThenSoftSkills(unittest.TestCase):
    def test_trait_bullets_stay_required_in_the_posting_but_are_not_hard_requirements(self):
        soft = [i for k, h, i in posting_items(REQ_HARD_SOFT) if h.endswith("Soft Skills")]
        self.assertEqual(len(soft), 2)
        self.assertTrue(all(i in stated_hard_requirements(REQ_HARD_SOFT) for i in soft))  # the posting lists them
        self.assertFalse(set(soft) & set(material_hard_requirements(REQ_HARD_SOFT)))  # existing trait policy
        reqs = [req("Bachelor's degree in Finance, Economics, or Accounting"), req("Financial modeling and Excel"),
                req("Relational databases (Snowflake, SQL)")]
        st = current_state("recommended", reqs, [], [], REQ_HARD_SOFT)
        self.assertEqual((st["current_disposition"], st["unresolved"], st["review"]), ("recommended", [], []))


class TestPreferredThenHardSkills(unittest.TestCase):
    def test_hard_skills_under_preferred_stay_preferred(self):
        kinds = {i: (k, h) for k, h, i in posting_items(PREF_HARD)}
        self.assertEqual(kinds["Tableau certification."], ("preferred", "Preferred qualifications > Hard Skills"))
        self.assertEqual(stated_hard_requirements(PREF_HARD), ["Proficiency in SQL for data analysis."])
        st = current_state("recommended", [req("Proficiency in SQL")], [], [], PREF_HARD)
        self.assertEqual(st["current_disposition"], "recommended")
        src = sy.requirement_source("Tableau certification", sy.posting_sections(PREF_HARD))
        self.assertEqual(src["kind"], "preferred")


class TestRequirementsThenDuties(unittest.TestCase):
    def test_a_duties_heading_ends_the_required_section_even_through_later_sub_headings(self):
        kinds = {i[:20]: k for k, _, i in posting_items(REQ_TO_DUTIES)}
        self.assertEqual(kinds["Proficiency in Excel"], "required")
        self.assertEqual(kinds["Execute ocean and ai"], "duty")
        self.assertEqual(kinds["Use Python programmi"], "duty")  # "Hard Skills" under the duties keeps duty
        self.assertEqual(stated_hard_requirements(REQ_TO_DUTIES), ["Proficiency in Excel for reporting."])
        self.assertEqual(heading_kind("Core Responsibilities"), "duty")

    def test_a_stated_required_heading_seen_in_saved_postings_is_recognised(self):
        self.assertEqual(heading_kind("What We Require"), "required")


class TestAmbiguousHeadings(unittest.TestCase):
    def test_bullets_under_an_unclear_heading_after_requirements_are_kept_for_review(self):
        kinds = {i[:20]: (k, h) for k, h, i in posting_items(AMBIGUOUS)}
        self.assertEqual(kinds["Experience with ERP "], ("review", "Minimum qualifications > An ideal candidate also has"))
        self.assertEqual(review_lines(AMBIGUOUS), ["Experience with ERP systems such as NetSuite and SQL."])  # not traits
        self.assertEqual(kinds["Commuter and travel "][0], None)  # a closing heading (Benefits) ends the section
        st = current_state("recommended", [req("2+ years of supply chain analytics experience")], [], [], AMBIGUOUS)
        self.assertEqual(st["review"], ["Experience with ERP systems such as NetSuite and SQL."])
        self.assertEqual(st["current_disposition"], "recommended")  # not stated as required, so it does not gate

    def test_the_display_shows_the_review_line_with_its_heading(self):
        st = current_state("recommended", [req("2+ years of supply chain analytics experience")], [], [], AMBIGUOUS)
        unassessed, review = sy.uncovered_lines({"unresolved_mandatory": st["unresolved"],
                                                 "review_lines": st["review"]}, AMBIGUOUS)
        self.assertEqual(unassessed, [])
        self.assertEqual(review, [("Experience with ERP systems such as NetSuite and SQL.",
                                   "Minimum qualifications > An ideal candidate also has")])

    def test_assessing_the_review_line_or_correcting_it_clears_it(self):
        reqs = [req("2+ years of supply chain analytics experience"), req("Experience with ERP systems (NetSuite, SQL)")]
        self.assertEqual(current_state("recommended", reqs, [], [], AMBIGUOUS)["review"], [])
        corr = [{"kind": "requirement", "requirement": "Experience with ERP systems such as NetSuite and SQL",
                 "required": False, "category": "preferred", "status": "not_established", "evidence_refs": [],
                 "note": "type reviewed"}]
        st = current_state("recommended", reqs[:1], [], corr, AMBIGUOUS)
        self.assertEqual((st["review"], st["current_disposition"]), ([], "recommended"))

    def test_an_unknown_heading_with_no_required_section_before_it_states_nothing(self):
        text = "Life on the team\n- Experience with SQL dashboards.\n"
        self.assertEqual([k for k, _, _ in posting_items(text)], [None])
        self.assertEqual(review_lines(text), [])


class TestOneInterpretation(unittest.TestCase):
    def test_display_sections_are_the_gate_walk(self):
        for text in (REQ_HARD_SOFT, PREF_HARD, REQ_TO_DUTIES, AMBIGUOUS):
            self.assertEqual(sy.posting_sections(text), posting_items(text))

    def test_the_display_lists_exactly_the_items_the_gate_holds_on(self):
        reqs = [req("Financial modeling and Excel")]
        st = current_state("recommended", reqs, [], [], REQ_HARD_SOFT)
        unassessed, _ = sy.uncovered_lines({"unresolved_mandatory": st["unresolved"], "review_lines": st["review"]},
                                           REQ_HARD_SOFT)
        self.assertEqual(["not yet assessed: " + u for u in unassessed], st["unresolved"])
        self.assertEqual(len(unassessed), 2)

    def test_a_partial_preference_marker_does_not_make_the_whole_item_optional(self):
        line = "3-5 years of experience in FP&A or Data Analytics. Logistics experience is a plus."
        self.assertFalse(item_preferred(line))
        self.assertTrue(item_preferred("Bachelor's degree preferred, or equivalent experience."))
        self.assertFalse(item_preferred("Proficiency with SQL (Snowflake preferred)."))
        text = "Requirements\nHard Skills\n- " + line + "\n"
        self.assertEqual(stated_hard_requirements(text), [line])  # the gate
        src = sy.requirement_source("3-5 years of experience in FP&A or Data Analytics", sy.posting_sections(text))
        self.assertEqual((src["kind"], src["wording_preferred"]), ("required", False))  # the display


if __name__ == "__main__":
    unittest.main()
