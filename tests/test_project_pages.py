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

    def test_no_claim_of_hosting(self):
        status = {row[0]: row[4] for row in pp.DEPLOY_STATUS}
        self.assertTrue(all(v.startswith("No") for v in status.values()))


if __name__ == "__main__":
    unittest.main()
