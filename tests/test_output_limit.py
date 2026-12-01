"""A Scout response cut off at its output cap (live 2026-12-01, search-20261201T000746Z-3ebb34).

A fresh Samwise search used all 4,000 output tokens on the step after a Databricks assessment and stopped with 0
matches and one saved question. These checks use the same condition (status "incomplete", reason
"max_output_tokens", a partial recommend_posting call): the partial call is never executed, a discovery session gets
one bounded retry with a larger allowance and a short note, a second cut-off in a row stops the search with earlier
decisions kept, and the Jobs message says what happened without blaming the budget or the catalog. SCRIPTED: real
tools, no model."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply import story as sy
from aiapply.accounts import AppStore
from aiapply.candidates import get_candidate
from aiapply.live import Workspace
from aiapply.scout.agent import (DISCOVERY_MAX_OUTPUT_TOKENS, DISCOVERY_RECOVERY_MAX_OUTPUT_TOKENS, run_scout)
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests import pool_fixture

PW = "correct horse battery"
DANA = get_candidate("dana-whitcombe")
CUT = {"status": "incomplete", "incomplete_reason": "max_output_tokens",
       "usage": {"input_tokens": 20000, "output_tokens": 4000}}
SCENARIO = {"scenario_id": "t", "mode": "discovery", "as_of": "2026-12-01",
            "configured_employers": ["Brightwater Home Goods"], "max_results": 10}


def partial_recommendation() -> dict:
    return {"agent": "scout", "call": "recommend_posting", **CUT,
            "arguments": {"posting_id": "jp-2026-0388", "requirements": [], "unresolved_gaps": [],
                          "fit_reason": "cut off", "material_gap": "", "fit_strength": "strong"}}


class TestScoutLoop(unittest.TestCase):
    def run_script(self, steps, scenario=SCENARIO):
        prov = ScriptedProvider(steps)
        run = run_scout(dict(scenario), prov, Budget(limit_usd=0.25), max_steps=6, profile=DANA.profile,
                        max_output_tokens=DISCOVERY_MAX_OUTPUT_TOKENS)
        return prov, run

    def test_one_cut_off_is_not_executed_and_the_scout_chooses_again_with_a_larger_allowance(self):
        prov, run = self.run_script([
            partial_recommendation(),
            {"agent": "scout", "call": "list_employers", "arguments": {"why": "shorter next step"}},
            {"agent": "scout", "call": "list_employers", "arguments": {"why": "again"}},
        ])
        caps = [r["max_output_tokens"] for r in prov.requests]
        self.assertEqual(caps[:3], [DISCOVERY_MAX_OUTPUT_TOKENS, DISCOVERY_RECOVERY_MAX_OUTPUT_TOKENS,
                                    DISCOVERY_MAX_OUTPUT_TOKENS])  # only the retry gets the larger allowance
        note = prov.requests[1]["input"][-1]
        self.assertEqual(note["role"], "user")
        self.assertIn("cut off at its output limit (4000 tokens) while writing a recommend_posting call", note["content"])
        self.assertIn("Nothing from it was executed or recorded", note["content"])
        self.assertNotIn("jp-2026-0388", run.session.world.dispositions)  # the partial assessment was never acted on
        self.assertFalse(any(i.get("name") == "recommend_posting" for i in prov.requests[1]["input"]
                             if isinstance(i, dict)))  # nor placed in the model's history
        cut = [e for e in run.trace["steps"] if e.get("response_status") == "incomplete"]
        self.assertEqual(len(cut), 1)
        self.assertNotIn("observation", cut[0])

    def test_a_second_cut_off_in_a_row_stops_with_earlier_decisions_kept(self):
        events: list = []
        prov = ScriptedProvider([partial_recommendation(), partial_recommendation()])
        run = run_scout(dict(SCENARIO), prov, Budget(limit_usd=0.25), max_steps=6, profile=DANA.profile,
                        max_output_tokens=DISCOVERY_MAX_OUTPUT_TOKENS, events=events)
        self.assertEqual((run.status, run.stop_reason), ("stopped", "output_limit"))
        self.assertEqual(len(prov.requests), 2)  # bounded: no third request
        self.assertIn("cut off at its length limit", run.detail)
        self.assertIn("decisions recorded earlier in the search are kept", run.detail)
        self.assertNotIn("no tool call", run.detail)
        cut = [e for e in events if e["kind"] == "incomplete_response"]
        self.assertEqual([e["max_output_tokens"] for e in cut],
                         [DISCOVERY_MAX_OUTPUT_TOKENS, DISCOVERY_RECOVERY_MAX_OUTPUT_TOKENS])
        self.assertTrue(all(e["executed"] is False and e["partial_tools"] == ["recommend_posting"]
                            and e["cost"]["output_tokens"] == 4000 for e in cut))  # usage kept for diagnosis
        self.assertEqual(run.session.world.dispositions, {})

    def test_a_cut_off_that_looped_is_named_in_the_retry_note(self):
        # live 2026-12-01 (search-20261201T022719Z-939a30): ask_candidate listed the same evidence refs in a loop
        refs = ["pv-c55a92e31d924277:job-0%d" % (i % 4 + 1) for i in range(160)]
        looped = {"agent": "scout", "call": "ask_candidate", **CUT,
                  "arguments": {"posting_id": "jp-2026-0388", "question": "Are you a U.S. person?",
                                "blocking_requirement": "U.S. person",
                                "requirements": [{"requirement": "x", "required": True, "status": "met",
                                                  "evidence_refs": refs}]}}
        prov, _run = self.run_script([looped, {"agent": "scout", "call": "list_employers", "arguments": {"why": "x"}}])
        note = prov.requests[1]["input"][-1]["content"]
        self.assertIn("repeated the same text in a loop", note)
        self.assertIn("for ask_candidate, the blocking requirement alone", note)

    def test_retries_are_limited_per_session(self):
        ok = {"agent": "scout", "call": "list_employers", "arguments": {"why": "x"}}
        prov, run = self.run_script([partial_recommendation(), ok, partial_recommendation(), ok,
                                     partial_recommendation(), ok])
        self.assertEqual((run.status, run.stop_reason), ("stopped", "output_limit"))
        self.assertEqual(len(prov.requests), 5)  # two retries used, the third cut-off stops

    def test_outside_discovery_a_cut_off_still_stops_at_once(self):
        prov, run = self.run_script([partial_recommendation()],
                                    scenario={k: v for k, v in SCENARIO.items() if k != "mode"})
        self.assertEqual(run.stop_reason, "output_limit")
        self.assertEqual(len(prov.requests), 1)


class TestNormalSearch(unittest.TestCase):
    """The ordinary service path (Workspace.find_more) with the pool fixture."""

    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.pool_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.pool_fixture:sources", AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        saved = dict(pool_fixture.PLAN)
        self.addCleanup(lambda: (pool_fixture.PLAN.clear(), pool_fixture.PLAN.update(saved)))
        pool_fixture.PLAN.clear()
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-cut-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.set_setting("paid_enabled", True)
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])

    def search(self):
        return self.w.find_more("dana-whitcombe", request_id=os.urandom(4).hex())

    def test_a_fresh_search_recovers_from_one_cut_off_and_keeps_going(self):
        pool_fixture.PLAN.update(batches=1, recommend_every=1, read_per_batch=3, finish="other", cut_off_at=1)
        r = self.search()
        self.assertNotEqual(r.get("stop_category"), "output_limit")
        self.assertEqual(self.w.active_match_count("dana-whitcombe"), 3)  # the cut-off posting was assessed on retry
        d = self.w.run(r["run_id"])[1]
        tl = __import__("json").loads((d / "trace.json").read_text(encoding="utf-8"))["timeline"]
        self.assertEqual(sum(e["kind"] == "incomplete_response" for e in tl), 1)
        texts = [x["text"] for x in sy.timeline(tl, "scout", [])]
        self.assertTrue(any("cut short at its length limit" in t for t in texts))

    def test_two_cut_offs_stop_the_search_and_the_message_names_the_cause_and_next_step(self):
        pool_fixture.PLAN.update(batches=1, recommend_every=1, read_per_batch=3, finish="other", cut_off_at=1,
                                 cut_off_twice=True)
        r = self.search()
        self.assertEqual(r.get("stop_category"), "output_limit")
        self.assertEqual(self.w.active_match_count("dana-whitcombe"), 1)  # the decision before the cut-off is kept
        for text in (sy.OUTPUT_LIMIT_STOP, sy.STOP["output_limit"], sy.plain_stop(r["detail"], "output_limit")):
            self.assertIn("cut", text)
            self.assertNotIn("budget", text.lower().replace("not a spending limit", ""))
            self.assertNotIn("no tool call", text)
        self.assertIn("Find more jobs", sy.OUTPUT_LIMIT_STOP)
        r2 = self.search()  # the button continues: a new session, earlier results kept, no duplicates
        self.assertNotEqual(r2.get("status"), "refused")
        self.assertGreaterEqual(self.w.active_match_count("dana-whitcombe"), 1)

    def test_the_preparation_limit_shown_is_the_jobs_own_search_allowance(self):
        # live 2026-12-01: the label read the latest search's allowance; preparation charges the job's own search
        pool_fixture.PLAN.update(batches=1, recommend_every=1, read_per_batch=2, finish="other")
        self.search()
        first = next(r for r in self.w.rows("dana-whitcombe")["rows"] if r["current_disposition"] == "recommended")
        self.search()  # a second session with its own allowance
        prev = self.w.preview_preparation_for("dana-whitcombe", first["search_dir"])
        from aiapply.workspace import load_search
        own = load_search(__import__("pathlib").Path(first["search_dir"]))["results"]["run_id"]
        expected = self.w.preview_preparation("dana-whitcombe", own)
        self.assertEqual(prev["available"], expected["available"])
        self.assertEqual(prev["limit_kind"], "search_and_application")
        self.assertLessEqual(prev["available"], 0.50)

    def test_the_recorded_wording_of_the_failed_live_run_reads_correctly(self):
        old = "the response was incomplete (max_output_tokens); no tool call was executed"
        text = sy.humanize(old)
        self.assertNotIn("no tool call", text)
        self.assertIn("cut short", text)
        self.assertIn("decisions recorded earlier in the search are kept", text)


if __name__ == "__main__":
    unittest.main()
