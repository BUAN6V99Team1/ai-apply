"""Run views show recorded in-app activity only; developer evaluation stays in repository reports.

Source-level checks of the Streamlit pages (no app start, no model, no key)."""
import ast
import unittest
from pathlib import Path

from aiapply import story as sy

APP = Path(__file__).resolve().parents[1] / "streamlit_app.py"
SRC = APP.read_text(encoding="utf-8")
TREE = ast.parse(SRC)


def fn(name: str) -> str:
    node = next(n for n in ast.walk(TREE) if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(SRC, node)


class TestRunViews(unittest.TestCase):
    def test_judge_page_has_no_external_review_sections(self):
        src = fn("page_judge")
        for gone in ("KNOWN_JUDGE_MISSES", "Found during later review", "incident", "Agreement with independent"):
            self.assertNotIn(gone, src)
        self.assertIn('comparison_view(prep, "judge")', src)
        self.assertIn("isn't thereby accurate or approved for use", src)

    def test_scout_page_shows_only_the_recorded_stop_reason(self):
        self.assertNotIn("run_issue(", SRC)

    def test_evaluation_is_static_and_shows_no_run(self):
        # Since 2026-12-02 the Evaluation page evaluates the product (static content from aiapply/project_pages.py);
        # the comparison of a selected run is on the Judge page only.
        src = fn("page_evaluation")
        for gone in ("comparison_view(", "INCIDENTS", "KNOWN_JUDGE_MISSES", "_safeguard_experiments", "W.comparison("):
            self.assertNotIn(gone, src)
        self.assertIn("different from the Judge", src)

    def test_one_comparison_component_on_every_page(self):
        self.assertEqual(SRC.count("comparison_view(prep, "), 1)  # the Judge page only (2026-12-02)
        self.assertIn('comparison_view(prep, "judge")', fn("page_judge"))
        self.assertNotIn("comparison_view(", fn("page_preparer"))  # the Preparer links to the Judge page instead
        self.assertIn('go("Judge", view_run=', fn("review_link"))

    def test_comparison_view_reads_saved_records_only(self):
        src = fn("comparison_view")
        self.assertIn("W.comparison(", src)
        for spending in ("find_jobs", "prepare(", "resume_job", "continue_search", "run_comparison", "compare_pair"):
            self.assertNotIn(spending, src)
        self.assertIn("These documents haven't been compared", src)
        self.assertIn("NOT_COMPARED", src)
        self.assertIn("not_run_not_requested", SRC)
        self.assertIn("A preference isn't a factual approval", src)
        self.assertNotIn("human_review", src)  # the in-app preference form was removed (2026-11-30)

    def test_known_claim_problem_is_a_short_notice_with_details_on_demand(self):
        src = fn("later_review_notice")
        self.assertIn("Review this claim before using the document", src)
        self.assertIn('st.expander("What to check")', src)
        self.assertNotIn("incident", src)
        self.assertNotIn("found_by", src)
        for m in sy.KNOWN_JUDGE_MISSES:
            self.assertTrue(m["check"] and "INC-" not in m["check"] and "Claude" not in m["check"])

    def test_review_workspace_banner(self):
        self.assertIn("EXPERIMENT REVIEW WORKSPACE", SRC)
        self.assertIn("nothing here is a real application", SRC)


if __name__ == "__main__":
    unittest.main()


class TestRunLabels(unittest.TestCase):
    def fictional(self):
        ns: dict = {}
        exec(fn("fictional"), ns)  # the page helper itself, without starting the app
        return ns["fictional"]

    def test_fixture_postings_are_labelled_fictional_and_text_results_never_crash(self):
        f = self.fictional()
        real = {"run": {"posting_id": "greenhouse:flexport:8011615", "employer": "Flexport"},
                "events": [{"kind": "observation", "result": "plain text result"}, {"result": None},
                           {"result": {"posting_id": "greenhouse:flexport:8011615"}}]}
        self.assertFalse(f(real))
        fixture = {"run": {"posting_id": None, "employer": None},
                   "events": [{"result": "text"}, {"result": {"posting_id": "greenhouse:fixture-larkmoor:2001"}}]}
        self.assertTrue(f(fixture))


class TestBlindedLabels(unittest.TestCase):
    def test_the_comparison_view_explains_the_blinded_labels(self):
        self.assertIn("The reviewer saw the two versions as A and B", fn("comparison_view"))
