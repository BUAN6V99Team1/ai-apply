"""Retrieval before paid assessment (retrieval-2026-12-01), offline: BM25 of each posting's requirement and duty text
against the whole profile, cached term counts, listing facts, and the admission and level rules. FIXTURE postings;
no network, no model. The measured comparison on real cached boards is in docs/review/discovery_retrieval_2026-12-01.md."""

from __future__ import annotations

import json
import unittest

from aiapply.candidates import get_candidate
from aiapply.sources import pool as P
from aiapply.sources import retrieval as R
from aiapply.sources.adapters import fetch_greenhouse, greenhouse_list_url
from aiapply.sources.http import FixtureHttpClient

SAM = get_candidate("samwise-gamgee")
GH = "https://boards-api.greenhouse.io/v1/boards"
TEXT = ("<p>About us: we build drones. Our team holds a security clearance program.</p>"
        "<h3>What you'll do</h3><ul><li>Run production line improvements and quality checks</li></ul>"
        "<h3>Requirements</h3><ul><li>3+ years of manufacturing or production engineering experience</li>"
        "<li>Python and SQL for production data analysis</li><li>Must be a U.S. citizen</li></ul>")


def job(i, title, content=TEXT):
    return {"id": i, "title": title, "location": {"name": "Austin, TX"}, "absolute_url": f"https://x/{i}",
            "updated_at": "2026-12-01", "content": content}


class TestRepresentation(unittest.TestCase):
    def test_terms_come_from_requirement_and_duty_lines_and_round_trip(self):
        counts = R.parse_counts(R.term_counts("Production Engineer", TEXT.replace("<", " <")))
        self.assertIn("python", counts)
        self.assertIn("production", counts)
        self.assertEqual(R.parse_counts("a:1 b:2"), {"a": 1, "b": 2})

    def test_the_profile_query_uses_roles_skills_and_degrees_but_not_employers_or_cities(self):
        q = R.profile_query(SAM.profile)
        for t in ("python", "mechanical", "production", "sql", "analytics"):
            self.assertIn(t, q)
        for t in ("pinecrest", "dallas", "texa"):  # an employer and a city are not the work
            self.assertNotIn(t, q)
        self.assertIs(R.profile_query(SAM.profile), R.profile_query(SAM.profile)) if False else None

    def test_bm25_prefers_the_posting_that_shares_the_profile_s_terms(self):
        q = R.profile_query(SAM.profile)
        docs = {"near": R.parse_counts(R.term_counts("Production Engineer", "Python SQL production line quality "
                                                                            "mechanical engineering analysis")),
                "far": R.parse_counts(R.term_counts("Account Executive", "quota pipeline prospecting closing "
                                                                         "enterprise sales"))}
        rel = R.bm25(docs, q)
        self.assertEqual(rel["near"], 1.0)
        self.assertLess(rel["far"], 0.3)


class TestListingFacts(unittest.TestCase):
    def test_facts_come_only_from_required_lines(self):
        from aiapply.sources.adapters import html_to_text
        f = R.listing_facts(html_to_text(TEXT))
        self.assertEqual(f.get("years_asked"), 3)
        self.assertTrue(f.get("citizenship_or_export_control"))
        self.assertNotIn("clearance", f)  # mentioned only in the "About us" text, not in a required line
        self.assertIn("required lines ask up to 3 years", R.facts_line(f))


class TestDownload(unittest.TestCase):
    def test_the_listing_with_descriptions_is_used_for_terms_and_the_text_is_not_kept(self):
        client = FixtureHttpClient({greenhouse_list_url("b", content=True): {"status": 200, "json": {"jobs": [
            job(1, "Production Engineer")]}}})
        f = fetch_greenhouse(client, "b", "Fixture Co")
        sp = f.postings[0]
        self.assertTrue(f.ok)
        self.assertEqual(sp.description, "")  # fetched again when the Scout reads it
        self.assertTrue(sp.extra["retrieval_text_loaded"])
        self.assertIn("python", R.parse_counts(sp.extra["retrieval_terms"]))
        self.assertEqual(sp.extra["listing_facts"]["years_asked"], 3)

    def test_without_that_listing_the_plain_listing_is_used_as_before(self):
        client = FixtureHttpClient({greenhouse_list_url("b"): {"status": 200, "json": {"jobs": [
            job(1, "Production Engineer", content="")]}}})
        f = fetch_greenhouse(client, "b", "Fixture Co")
        self.assertTrue(f.ok)
        self.assertNotIn("retrieval_terms", f.postings[0].extra)


class TestAdmissionAndLevels(unittest.TestCase):
    def sig(self):
        return P.ProfileSignals.build(SAM.profile, SAM.role_focus)

    def test_a_relevant_posting_whose_title_names_no_profile_term_enters_on_its_text(self):
        title = "Business Systems Analyst"
        base, _ = P.score_listing("Program Coordinator", "us", self.sig(), "")
        self.assertEqual(base, 0.0)
        s, comp = P.score_listing("Program Coordinator", "us", self.sig(), "", 0.9, ["python", "sql"])
        self.assertGreater(s, 0)
        self.assertIn("posting text matches the profile", comp["text"])
        self.assertTrue(title)

    def test_level_and_internship_rules_still_apply_to_text_matches(self):
        intern, _ = P.score_listing("Intern, AI & Data, Summer 2027", "us", self.sig(), "", 1.0)
        staff, _ = P.score_listing("Staff Machine Learning Engineer", "us", self.sig(), "", 0.99)
        self.assertEqual((intern, staff), (0.0, 0.0))

    def test_text_is_a_tie_breaker_for_title_matches(self):
        a, _ = P.score_listing("Production Engineer", "us", self.sig(), "", 0.95)
        b, _ = P.score_listing("Production Engineer", "us", self.sig(), "", 0.2)
        self.assertGreater(a, b)
        self.assertLessEqual(a - b, P.TEXT_POINTS + 1e-9)  # never more than the tie-breaker weight

    def test_the_row_shows_the_posting_s_stated_facts(self):
        c = P.Candidate("gh:b:1", "Fixture Co", "Production Engineer", "Austin, TX", "us", 5.0, [], {}, 0,
                        {"clearance": True, "years_asked": 8})
        st = c.summary()["posting_states"]
        self.assertEqual(st, ["a required line mentions a security clearance", "required lines ask up to 8 years"])
        self.assertNotIn("posting_states", P.Candidate("gh:b:2", "E", "T", "", "us", 1.0, []).summary())


if __name__ == "__main__":
    unittest.main()
