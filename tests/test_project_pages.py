"""The Evaluation and Architecture and Deployment pages state the current configuration (2026-12-02)."""
import html
import json
import re
import unittest

from aiapply import project_pages as pp
from aiapply.preparer.agent import DEFAULT_MODEL as PREPARER_MODEL
from aiapply.scout.agent import DEFAULT_MODEL as DETAILED_MODEL
from aiapply.scout.light import SCOUT_MODEL


class TestStatedConfiguration(unittest.TestCase):
    def test_models_match_the_code(self):
        self.assertEqual(pp.MODELS["scout"], SCOUT_MODEL)
        self.assertEqual(pp.MODELS["preparer"], PREPARER_MODEL)
        self.assertEqual(pp.MODELS["judge"], PREPARER_MODEL)  # make_reviewer receives the Preparer's model
        self.assertEqual(pp.MODELS["comparison"], DETAILED_MODEL)  # live.py passes scout.agent.DEFAULT_MODEL

    def test_diagrams_name_the_current_models_and_match_their_source(self):
        for name in ("overview", "discovery", "preparation"):
            dot = (pp.ARCHITECTURE / f"{name}.dot").read_text(encoding="utf-8")
            svg = html.unescape((pp.ARCHITECTURE / f"{name}.svg").read_text(encoding="utf-8"))
            for model in set(re.findall(r"gpt-[\w.-]+", dot)):
                self.assertIn(model, set(pp.MODELS.values()), (name, model))
                self.assertIn(model, svg, f"{name}.svg is older than {name}.dot; re-render it")
        overview = (pp.ARCHITECTURE / "overview.dot").read_text(encoding="utf-8")
        self.assertIn(f"Scout\\n{SCOUT_MODEL}", overview)
        self.assertIn("BM25", overview)  # the retrieval actually implemented (aiapply/sources/retrieval.py)

    def test_every_test_group_is_explained(self):
        inv = json.loads(pp.INVENTORY.read_text(encoding="utf-8"))
        self.assertEqual({g["group"] for g in inv["groups"]}, set(pp.TEST_GROUPS))

    def test_deployment_facts_name_the_host_without_dates(self):
        self.assertIn("Railway", dict(pp.TECH_STACK)["Host"])
        self.assertNotIn("Planned host", dict(pp.TECH_STACK))
        for item, status in pp.DEPLOY_STATUS:
            self.assertIsNone(DATE.search(item + " " + status), (item, status))


DATE = re.compile(r"(?:19|20)\d\d|\b(?:Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s+\d|\bMay\s+\d")
YOU = re.compile(r"\b(?:you|your|yours)\b", re.I)
QUOTE = "You miss every shot you don't take"  # the one deliberate quotation


def evaluation_texts():
    """Every string the Evaluation page shows: its own source literals and the content it reads."""
    import ast
    from pathlib import Path
    src = (Path(pp.__file__).resolve().parents[1] / "streamlit_app.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in ("page_evaluation", "examples_section")]
    out = [n.value for f in fns for n in ast.walk(f) if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    out += [n.value for f in fns for n in ast.walk(f) if isinstance(n, ast.JoinedStr)
            for n in n.values if isinstance(n, ast.Constant)]
    cases = [(c[0],) + c[2:6] for c in pp.USER_CASES]  # found-by and status fields are not shown
    for block in (pp.JOURNEYS, cases, pp.CHECK_KINDS, pp.COST_STEPS, pp.COST_RUNS, pp.SCOUT_COMPARISON,
                  pp.DESIGN_CHANGES, pp.LIMITATIONS, [tuple(v.values()) for v in pp.TEST_GROUPS.values()],
                  [pp.FIXED, pp.LATEST_FULL_SUITE[0]], [pp.no_dates(c[7]) for c in pp.USER_CASES]):
        for item in block:
            out += [item] if isinstance(item, str) else [x for x in item if isinstance(x, str)]
    return out


class TestEvaluationWording(unittest.TestCase):
    def test_no_dates_on_the_evaluation_page(self):
        found = [t for t in evaluation_texts() if DATE.search(t)]
        self.assertEqual(found, [])
        inv = json.loads(pp.INVENTORY.read_text(encoding="utf-8"))
        for g in inv["groups"]:
            for f in g["files"]:
                self.assertIsNone(DATE.search(pp.no_dates(f["about"] or "")), f["about"])
                for t in f["tests"]:
                    self.assertIsNone(DATE.search(pp.no_dates(t["description"])), t["description"])
                    self.assertIsNone(DATE.search(pp.shown_test_id(t["id"]).rpartition("::")[2]), t["id"])

    def test_written_as_we_and_no_pending_confirmation(self):
        texts = evaluation_texts()
        self.assertEqual([t for t in texts if YOU.search(t.replace(QUOTE, ""))], [])
        self.assertFalse([t for t in texts if "awaiting" in t.lower()])
        self.assertEqual(pp.FIXED, "Fixed and tested")


if __name__ == "__main__":
    unittest.main()
