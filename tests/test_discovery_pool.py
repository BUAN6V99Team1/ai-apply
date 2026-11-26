"""Broader discovery: prefetched multi-employer pool, batches, explicit stop reasons, and continuation (offline).

SCRIPTED provider doubles (tests/pool_fixture.py) exercise the mechanics against real tool and ledger code; the
scripts are written from the actual pool, so they are not model decisions."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.candidates import get_candidate
from aiapply.live import ConfigProblem, Workspace
from aiapply.scout.tools import ScoutWorld
from aiapply.sources import pool as pool_mod
from aiapply.sources.pool import CandidatePool, concise_location, prefetch
from tests import pool_fixture

PW = "correct horse battery"
DANA = get_candidate("dana-whitcombe")


def registry():
    return pool_fixture.sources([])[0]


class TestPoolMechanics(unittest.TestCase):
    def setUp(self):
        self.cache = Path(tempfile.mkdtemp(prefix="aiapply-cache-"))
        self.addCleanup(shutil.rmtree, self.cache, True)

    def test_one_failed_board_does_not_discard_the_others(self):
        reg = registry()
        st = {b.employer: b for b in prefetch(reg, self.cache)}
        self.assertFalse(st["Down Board Co (fixture)"].ok)
        self.assertIn("Timeout", st["Down Board Co (fixture)"].error)
        self.assertEqual(st["Down Board Co (fixture)"].attempts, 2)  # one bounded retry for a timeout
        self.assertTrue(all(st[e].ok for e in st if e != "Down Board Co (fixture)"))
        pool = CandidatePool.build(reg, DANA.profile, DANA.role_focus)
        self.assertEqual({c.employer for c in pool.candidates},
                         {"Alpha Distribution (fixture)", "Beacon Grocers (fixture)", "Cobalt Freight (fixture)"})

    def test_cache_reuse_refresh_and_duplicate_identities(self):
        reg = registry()
        first = {b.employer: b for b in prefetch(reg, self.cache)}
        self.assertEqual(first["Alpha Distribution (fixture)"].postings, 8)  # 9 listing entries, one duplicate identity
        n = pool_fixture.CLIENT[-1].requests
        reg2, client2 = pool_fixture.sources([])
        again = {b.employer: b for b in prefetch(reg2, self.cache)}
        self.assertTrue(again["Alpha Distribution (fixture)"].from_cache)
        self.assertEqual(client2.requests, 2)  # only the failed board is retried; cached boards make no request
        reg3, client3 = pool_fixture.sources([])
        fresh = {b.employer: b for b in prefetch(reg3, self.cache, refresh=True)}
        self.assertFalse(fresh["Alpha Distribution (fixture)"].from_cache)
        with mock.patch.object(pool_mod, "_now", lambda: time.time() + pool_mod.CACHE_TTL_S + 1):
            reg4, _ = pool_fixture.sources([])
            stale = {b.employer: b for b in prefetch(reg4, self.cache)}
        self.assertFalse(stale["Alpha Distribution (fixture)"].from_cache)

    def test_batches_draw_from_several_employers_without_forcing(self):
        reg = registry()
        prefetch(reg, self.cache)
        pool = CandidatePool.build(reg, DANA.profile, DANA.role_focus)
        self.assertNotIn("Software Engineer", {c.title for c in pool.candidates})  # no title match: not offered
        self.assertTrue(all(c.eligibility != "non_us" for c in pool.candidates))
        b1 = pool.next_batch(size=6, per_employer=2)
        per = {}
        for c in b1:
            per[c.employer] = per.get(c.employer, 0) + 1
        self.assertEqual(len(per), 3)
        self.assertTrue(all(v <= 2 for v in per.values()))
        # when only one employer remains, the batch is filled from it (diversity offered, not forced)
        only = CandidatePool([c for c in pool.candidates if c.employer.startswith("Alpha")], pool.stats)
        b = only.next_batch(size=4, per_employer=1)
        self.assertEqual(len(b), min(4, len(only.candidates)))

    def test_concise_locations(self):
        self.assertEqual(concise_location("Columbus, OH; Dallas, TX; Reno, NV"), ("Multiple U.S. locations (3)", 3))
        self.assertEqual(concise_location("Columbus, OH")[0], "Columbus, OH")
        self.assertEqual(concise_location("Austin, TX; London, UK")[0], "Multiple locations, 1 in the U.S.")

    def test_early_stop_defect_is_closed(self):
        """INC-009: results were cut at 25 by posting ID with no way to see more, and finishing early was unqualified."""
        reg = registry()
        prefetch(reg, self.cache)
        pool = CandidatePool.build(reg, DANA.profile, DANA.role_focus)
        w = ScoutWorld(profile=DANA.profile, postings={}, employers=list(reg.by_name), history={}, discovery=True,
                       max_results=10, sources=reg, pool=pool, us_only=True)
        out = w.execute("finish_search", json.dumps({"summary": "enough", "reason": "target_reached"}))
        self.assertFalse(out.ok)
        self.assertIn("needs 10 recommendations", json.dumps(out.output))
        page1 = w.execute("search_postings", json.dumps({"employer": "Alpha Distribution (fixture)", "keywords": "", "page": 1}))
        self.assertFalse(page1.output["more_results"])
        titles = [r["title"] for r in page1.output["results"]]
        self.assertLess(titles.index("Warehouse Operations Analyst"), titles.index("Software Engineer"))  # ranked, not by ID
        nb = w.execute("next_candidates", "{}")
        self.assertTrue(nb.ok)
        self.assertEqual(nb.output["target"], 10)
        self.assertIn("remaining_after_this_batch", nb.output)


class TestSearchAndContinue(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.pool_fixture:provider", AIAPPLY_SOURCES_FACTORY="tests.pool_fixture:sources",
                   AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-pool-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        pool_fixture.CALLS.clear()

    def trace(self, run_id):
        return json.loads((self.w.run(run_id)[1] / "trace.json").read_text(encoding="utf-8"))

    def test_coverage_batches_and_continuation_without_repeat_or_reset(self):
        pool_fixture.PLAN.update(batches=1, recommend_every=3, finish="other")
        r1 = self.w.find_jobs("dana-whitcombe")
        o1 = self.trace(r1["run_id"])["outcome"]
        self.assertEqual(r1["stop_category"], "model_finished")
        self.assertGreater(r1["remaining_candidates"], 0)
        cov = {c["employer"]: c for c in o1["coverage"]}
        self.assertFalse(cov["Down Board Co (fixture)"]["board_ok"])
        self.assertEqual(sum(c["offered_in_batches"] for c in cov.values()), 12)
        self.assertGreaterEqual(sum(1 for c in cov.values() if c["offered_in_batches"]), 3)
        self.assertEqual(len(o1["batches"]), 1)
        self.assertEqual(o1["counts"]["fetched_from_boards"], 20)  # prefetched listings count (not Scout events)
        self.assertEqual(o1["counts"]["excluded_outside_us"], 2)
        self.assertEqual(o1["counts"]["offered_in_batches"], 12)
        ov = self.w.search_overview("dana-whitcombe")
        self.assertTrue(ov["can_continue"], ov)
        first = {r["posting_id"] for r in self.w.rows("dana-whitcombe")["rows"]}
        journeys = self.app.conn().__enter__().execute("SELECT COUNT(*) FROM journeys").fetchone()[0]
        pool_fixture.PLAN.update(batches=3, recommend_every=1, finish="no_relevant_candidates_remain")
        r2 = self.w.continue_search("dana-whitcombe")
        t2 = self.trace(r2["run_id"])
        reads = [e["arguments"]["posting_id"] for e in t2["timeline"] if e.get("kind") == "tool_call"
                 and e["tool"] == "read_posting"]
        self.assertTrue(reads)
        self.assertFalse(set(reads) & first)  # nothing assessed twice
        self.assertEqual(self.app.conn().__enter__().execute("SELECT COUNT(*) FROM journeys").fetchone()[0], journeys)
        self.assertEqual(r2["journey_id"], r1["journey_id"])  # same allowance, not reset
        rows = self.w.rows("dana-whitcombe")["rows"]
        self.assertEqual(len(rows), len({r["posting_id"] for r in rows}))
        self.assertEqual(len(first) + len(set(reads)), len(rows))
        ov2 = self.w.search_overview("dana-whitcombe")
        self.assertEqual(ov2["runs"][1], r2["run_id"])
        self.assertLessEqual(ov2["matches"], ov2["target"])

    def test_fewer_than_ten_legitimate_matches_reports_why(self):
        pool_fixture.PLAN.update(batches=5, recommend_every=2, finish="no_relevant_candidates_remain")
        r = self.w.find_jobs("dana-whitcombe")
        ov = self.w.search_overview("dana-whitcombe")
        self.assertLess(ov["matches"], 10)
        self.assertEqual(r["remaining_candidates"], 0)
        self.assertEqual(ov["stop_category"], "candidates_exhausted")
        self.assertFalse(ov["can_continue"])
        self.assertEqual(self.w.continue_search("dana-whitcombe")["status"], "refused")

    def test_target_reached_stops_and_is_not_continued(self):
        self.app.set_setting("search_target", 3)
        pool_fixture.PLAN.update(batches=2, recommend_every=1, finish="other")
        r = self.w.find_jobs("dana-whitcombe")
        self.assertEqual(r["stop_category"], "target_reached")
        self.assertFalse(self.w.search_overview("dana-whitcombe")["can_continue"])

    def test_no_board_readable_costs_nothing(self):
        with mock.patch.object(pool_fixture, "BOARDS", [pool_fixture.BOARDS[3]]):
            with self.assertRaises(ConfigProblem) as cm:
                self.w.find_jobs("dana-whitcombe")
        self.assertIn("No job board could be read", str(cm.exception))
        self.assertEqual(self.app.conn().__enter__().execute("SELECT COUNT(*) FROM journeys").fetchone()[0], 0)
        self.assertEqual(pool_fixture.CALLS, [])

    def test_browsing_the_overview_makes_no_provider_call(self):
        pool_fixture.PLAN.update(batches=1, recommend_every=1, finish="other")
        self.w.find_jobs("dana-whitcombe")
        n = len(pool_fixture.CALLS)
        self.w.search_overview("dana-whitcombe")
        for r in self.w.recommendations("dana-whitcombe"):
            self.assertIn("Requirements:", self.w.posting("dana-whitcombe", None, r["posting_id"])["text"])
        self.assertEqual(len(pool_fixture.CALLS), n)


if __name__ == "__main__":
    unittest.main()
