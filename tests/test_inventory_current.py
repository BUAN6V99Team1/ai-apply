"""The Evaluation page's test inventory (data/evaluation/test_inventory.json) matches the test files.

Regenerate with: python -m tests.build_inventory
"""
import json
import unittest

from tests.build_inventory import OUT, collect


class TestInventoryCurrent(unittest.TestCase):
    def test_saved_inventory_matches_the_test_files(self):
        saved = json.loads(OUT.read_text(encoding="utf-8"))
        self.assertEqual(saved, collect(), "regenerate with: python -m tests.build_inventory")

    def test_every_test_is_counted_once(self):
        inv = collect()
        ids = [t["id"] for g in inv["groups"] for f in g["files"] for t in f["tests"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(ids), inv["total"])


if __name__ == "__main__":
    unittest.main()
