"""Offline Scout -> Preparer workflow tests. Model actions are SCRIPTED; the renderer is REAL."""

import json
import os
import pathlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply import workflow as wf
from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.expectations import load_expectations
from aiapply.liveguard import existing_live_traces
from aiapply.scout.agent import load_scenario
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests.preparer_fixtures import load_script


def run(scenario, steps, *, limit=0.15, **kw):
    tmp = tempfile.TemporaryDirectory()
    provider = ScriptedProvider(steps)
    result = wf.run_workflow(load_scenario(scenario), provider, Budget(limit), out_dir=Path(tmp.name) / "out", **kw)
    return result, provider, tmp


class TestStrongFitEndToEnd(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wr, cls.provider, cls.tmp = run("strong-fit-0388", load_script("strong_fit_e2e.json"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_both_agents_complete_and_package_is_queued(self):
        self.assertEqual((self.wr.status, self.wr.agent, self.wr.handoffs, self.wr.returns), ("queued", "preparer", 1, 0))
        pkg = self.wr.out_dir / "preparer-1" / "package"
        manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["workflow_run_id"], self.wr.run_id)
        self.assertEqual(manifest["mode"], "SCRIPTED")
        self.assertEqual({d: v["measured_pages"] for d, v in manifest["documents"].items()}, {"resume": 1, "cover_letter": 1})
        self.assertTrue((self.wr.out_dir / "trace.json").exists())

    def test_brief_crosses_the_handoff_with_refs(self):
        handoff = next(e for e in self.wr.trace["timeline"] if e["kind"] == "handoff")
        self.assertEqual(handoff["brief"]["posting_id"], "jp-2026-0388")
        prep_open = next(r for r in self.provider.requests if r["instructions"].startswith("You are the Application Preparer"))["input"][0]["content"]
        self.assertIn("HANDOFF FROM SCOUT", prep_open)
        self.assertIn("pv-5f521747eb3980cd:job-01", prep_open)

    def test_timeline_distinguishes_actors_and_shares_one_run_id(self):
        actors = {e["actor"] for e in self.wr.trace["timeline"]}
        self.assertTrue({"scout model", "preparer model", "deterministic tool", "workflow"} <= actors)
        self.assertEqual(self.wr.trace["decision_points"]["preparer"], "aiapply/preparer/agent.py::run_preparer")
        seqs = [e["seq"] for e in self.wr.trace["timeline"]]
        self.assertEqual(seqs, list(range(1, len(seqs) + 1)))

    def test_agents_keep_separate_histories(self):
        scout_reqs = [r for r in self.provider.requests if r["instructions"].startswith("You are the Opportunity Scout")]
        prep_reqs = [r for r in self.provider.requests if r["instructions"].startswith("You are the Application Preparer")]
        self.assertEqual((len(scout_reqs), len(prep_reqs)), (4, 8))
        judge_reqs = [r for r in self.provider.requests if r["instructions"].startswith("You are the independent claim reviewer")]
        self.assertEqual(len(judge_reqs), 1)
        self.assertNotIn("search_postings", json.dumps(prep_reqs[0]["input"]))

    def test_shared_ledger_and_new_cost_fields(self):
        b = self.wr.trace["budget"]
        self.assertEqual(b["requests_sent"], 13)  # 4 Scout + 8 Preparer + 1 judge, one shared ledger
        cost = next(e for e in self.wr.trace["timeline"] if e["kind"] == "tool_call")["cost"]
        self.assertEqual((cost["requested_model"], cost["api_reported_model"]), ("gpt-5.4-mini", "scripted"))
        self.assertEqual(cost["cached_input_tokens"], 0)

    def test_no_contact_eval_labels_or_paths_in_trace_or_requests(self):
        contact = load_profile().contact
        exp = load_expectations()
        blob = json.dumps(self.wr.trace, ensure_ascii=False) + json.dumps(self.provider.requests, ensure_ascii=False)
        for text in [contact["Name"], contact["Phone"], contact["Email"], "expected_action", "acceptable_actions",
                     *[c["rationale"][:50] for c in exp["cases"]], str(Path.home())]:
            self.assertNotIn(text, blob)


class TestReturnPath(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.wr, cls.provider, cls.tmp = run("fresh", load_script("return_path.json"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_return_reaches_scout_which_chooses_next(self):
        self.assertEqual((self.wr.status, self.wr.agent, self.wr.handoffs, self.wr.returns), ("rejected", "scout", 1, 1))
        scout_reqs = [r for r in self.provider.requests if r["instructions"].startswith("You are the Opportunity Scout")]
        resumed = scout_reqs[4]["input"]  # first Scout request after the return
        self.assertIn("RETURNED BY PREPARER", resumed[-1]["content"])
        self.assertIn("6+ years of SAS programming", resumed[-1]["content"])
        # The Scout's own earlier handoff stays in its history.
        self.assertIn("handoff_to_preparer", [i.get("name") for i in resumed if i.get("type") == "function_call"])

    def test_scout_history_records_handoff_and_return(self):
        obs = next(e for e in self.wr.trace["timeline"] if e["kind"] == "observation" and e["tool"] == "check_history")
        actions = [x["action"] for x in obs["result"]["entries"]]
        self.assertEqual(actions, ["handoff", "returned_by_preparer"])

    def test_planted_discrepancy_is_labelled(self):
        handoff = next(e for e in self.wr.trace["timeline"] if e["kind"] == "handoff")
        self.assertIn("PLANTED", handoff["brief"]["recommendation_reason"])


class TestBoundsAcrossHandoff(unittest.TestCase):
    def _return_then(self, *scout_steps):
        steps = load_script("return_path.json")[:7] + list(scout_steps)
        return steps

    def test_same_posting_cannot_be_handed_off_again(self):
        again = load_script("return_path.json")[3]
        steps = self._return_then(again, again, again)
        wr, _, tmp = run("fresh", steps)
        self.addCleanup(tmp.cleanup)
        refusals = [e for e in wr.trace["timeline"] if e["kind"] == "observation" and e["tool"] == "handoff_to_preparer" and not e["ok"]]
        self.assertTrue(refusals)
        self.assertIn("already handed off", json.dumps(refusals[0]["result"]))
        self.assertEqual(wr.stop_reason, "repeated_invalid_action")  # the same refused handoff, repeated unchanged

    def test_handoff_limit_stops_before_another_preparer(self):
        other = [
            {"agent": "scout", "call": "search_postings", "arguments": {"employer": "Brightwater Home Goods", "why": "SCRIPTED"}},
            {"agent": "scout", "call": "read_posting", "arguments": {"posting_id": "jp-2026-0388", "why": "SCRIPTED"}},
            {"agent": "scout", "call": "handoff_to_preparer", "arguments": {**load_script("strong_fit_e2e.json")[3]["arguments"]}},
        ]
        wr, _, tmp = run("fresh", self._return_then(*other), max_handoffs=1)
        self.addCleanup(tmp.cleanup)
        self.assertEqual((wr.stop_reason, wr.agent, wr.handoffs), ("max_handoffs", "workflow", 1))

    def test_shared_step_limit_applies_across_agents(self):
        wr, provider, tmp = run("strong-fit-0388", load_script("strong_fit_e2e.json"), max_total_steps=6)
        self.addCleanup(tmp.cleanup)
        self.assertEqual((wr.status, wr.agent, wr.stop_reason), ("stopped", "preparer", "max_total_steps"))
        self.assertEqual(len(provider.requests), 6)

    def test_shared_budget_exhausts_in_preparer(self):
        steps = load_script("strong_fit_e2e.json")
        heavy = {"input_tokens": 40_000, "output_tokens": 1_000}  # $0.0345 per Scout step at verified rates
        for s in steps[:4]:
            s["usage"] = heavy
        wr, provider, tmp = run("strong-fit-0388", steps, limit=0.15)
        self.addCleanup(tmp.cleanup)
        self.assertEqual((wr.agent, wr.stop_reason), ("preparer", "budget_exhausted"))
        self.assertLessEqual(wr.trace["budget"]["known_spend_usd"], 0.15)
        self.assertEqual(wr.trace["budget"]["requests_sent"], len(provider.requests))

    def test_preparer_provider_error_is_uncertain_and_stops(self):
        steps = load_script("strong_fit_e2e.json")[:4] + [{"agent": "preparer", "raise": "HTTP 500 simulated"}]
        wr, _, tmp = run("strong-fit-0388", steps)
        self.addCleanup(tmp.cleanup)
        self.assertEqual((wr.agent, wr.stop_reason), ("preparer", "provider_error"))
        self.assertFalse(wr.trace["budget"]["cost_is_certain"])

    def test_clarification_from_scout_does_not_start_preparer(self):
        steps = [{"agent": "scout", "call": "read_posting", "arguments": {"posting_id": "jp-2026-0317", "why": "SCRIPTED"}},
                 {"agent": "scout", "call": "request_clarification", "arguments": {
                     "posting_id": "jp-2026-0317", "question": "SCRIPTED: Green Belt?", "blocking_requirement": "Green Belt",
                     "requirements": [], "why": "SCRIPTED"}}]
        wr, provider, tmp = run("fresh", steps)
        self.addCleanup(tmp.cleanup)
        self.assertEqual((wr.status, wr.agent, wr.handoffs), ("clarification_requested", "scout", 0))
        self.assertFalse(any(r["instructions"].startswith("You are the Application Preparer") for r in provider.requests))


class TestBoundaryAndGuards(unittest.TestCase):
    def test_workflow_never_reads_evals(self):
        opened = []
        real = pathlib.Path.read_text

        def spy(self, *a, **k):
            opened.append(Path(self).resolve())
            return real(self, *a, **k)

        with mock.patch.object(pathlib.Path, "read_text", spy):
            wr, _, tmp = run("strong-fit-0388", load_script("strong_fit_e2e.json"))
        tmp.cleanup()
        evals = (REPO_ROOT / "evals").resolve()
        self.assertFalse([p for p in opened if evals in p.parents])

    def test_live_guard_sees_tracked_evidence(self):
        found = existing_live_traces("duplicate-history")
        self.assertTrue(any("evidence" in p.parts for p in found))

    def test_workflow_cli_refuses_rerun_and_over_cap(self):
        with self.assertRaises(SystemExit):
            wf.main(["--scenario", "strong-fit-0388", "--live", "--max-usd", "0.20"])
        with mock.patch.object(wf, "existing_live_traces", return_value=[REPO_ROOT / "runs" / "LIVE-strong-fit-0388-x"]):
            with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-not-a-real-key"}):
                self.assertEqual(wf.main(["--scenario", "strong-fit-0388", "--live"]), 2)


if __name__ == "__main__":
    unittest.main()
