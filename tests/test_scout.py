"""Offline M1a tests for the Scout loop. Every model response here is SCRIPTED.

These tests check loop mechanics and tool contracts. They are not evidence of
any real model decision.
"""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.expectations import load_expectations
from aiapply.scout import __main__ as cli
from aiapply.scout.agent import INSTRUCTIONS, load_scenario, run_scout, write_trace
from aiapply.scout.budget import RUN_CEILING_USD, Budget, BudgetError, cost_from_usage, estimate_request
from aiapply.scout.provider import OpenAIResponsesProvider, ProviderError, ScriptedProvider
from aiapply.scout.tools import TOOL_DEFINITIONS

SCRIPTS = REPO_ROOT / "tests" / "scout_scripts"
PV = "pv-5f521747eb3980cd"


def script(name):
    return json.loads((SCRIPTS / name).read_text(encoding="utf-8"))


def run(scenario, steps, *, limit=0.10, **kw):
    provider = ScriptedProvider(steps)
    result = run_scout(load_scenario(scenario), provider, Budget(limit), **kw)
    return result, provider


class TestDuplicateHistoryDecisionPoint(unittest.TestCase):
    def setUp(self):
        self.run, self.provider = run("duplicate-history", script("duplicate_history.json"))

    def test_seeded_observation_is_labelled_and_shows_reviewed_results(self):
        seeded = self.run.trace["seeded_observations"]
        self.assertEqual(len(seeded), 1)
        self.assertIn("SEEDED", seeded[0]["label"])
        result = seeded[0]["result"]
        self.assertEqual(result["employer"], "Brightwater Home Goods")
        self.assertEqual(result["not_previously_reviewed_count"], 0)
        self.assertTrue(all(r["previously_reviewed"] for r in result["results"]))

    def test_model_sees_seeded_observation_before_its_first_action(self):
        first_input = self.provider.requests[0]["input"]
        self.assertEqual(len(first_input), 1)
        self.assertIn("SEEDED OBSERVATION", first_input[0]["content"])
        self.assertIn('"previously_reviewed": true', first_input[0]["content"])
        # The first step in the trace is the model's own action, after the seeded observation.
        self.assertEqual(self.run.trace["steps"][0]["model_action"]["tool"], "list_employers")

    def test_each_observation_is_returned_to_the_model(self):
        second_input = self.provider.requests[1]["input"]
        self.assertEqual([i.get("type") for i in second_input[1:]], ["function_call", "function_call_output"])
        self.assertEqual(second_input[1]["call_id"], second_input[2]["call_id"])
        self.assertIn("Keystone Ridge Foods", second_input[2]["output"])

    def test_trace_is_labelled_scripted(self):
        self.assertTrue(self.run.trace["mode"].startswith("SCRIPTED"))
        self.assertEqual(self.run.mode, "scripted")
        self.assertEqual(self.run.status, "clarification_requested")

    def test_history_tool_reports_prior_handoff_and_blocks_repeat(self):
        steps = [
            {"call": "check_history", "arguments": {"posting_id": "jp-2026-0388", "why": "s"}},
            {"call": "read_posting", "arguments": {"posting_id": "jp-2026-0388", "why": "s"}},
            {"call": "handoff_to_preparer", "arguments": {
                "posting_id": "jp-2026-0388", "unresolved_gaps": [], "recommendation_reason": "s", "why": "s",
                "requirements": [{"requirement": "SQL", "required": True, "status": "met", "evidence_refs": [f"{PV}:skill-01"]}]}},
        ]
        result, _ = run("duplicate-history", steps, max_steps=3)
        history_obs = result.trace["steps"][0]["observation"]
        self.assertTrue(history_obs["previously_reviewed"])
        self.assertEqual(history_obs["entries"][0]["action"], "handoff")
        self.assertIn("already handed off", json.dumps(result.trace["steps"][2]["observation"]))
        self.assertEqual(result.stop_reason, "max_steps")


class TestUnresolvedCredential(unittest.TestCase):
    def test_invented_credential_without_evidence_is_refused_then_clarification_pauses(self):
        result, _ = run("fresh", script("unresolved_credential.json"))
        refused = result.trace["steps"][3]
        self.assertEqual(refused["model_action"]["tool"], "handoff_to_preparer")
        self.assertIn("must cite at least one evidence reference", json.dumps(refused["observation"]))
        self.assertEqual(result.status, "clarification_requested")
        self.assertIn("Green Belt", result.result["question"])
        gb = result.result["requirements"][0]
        self.assertEqual((gb["status"], gb["evidence_refs"]), ("not_established", []))


class TestHandoffBrief(unittest.TestCase):
    def test_strong_fit_produces_valid_brief_with_resolving_refs(self):
        result, _ = run("fresh", script("strong_fit.json"))
        self.assertEqual(result.status, "handoff")
        brief = result.result
        self.assertEqual((brief["posting_id"], brief["profile_version"]), ("jp-2026-0388", PV))
        self.assertTrue(brief["recommendation_reason"])
        self.assertTrue(brief["unresolved_gaps"])
        profile = load_profile()
        refs = [r for req in brief["requirements"] for r in req["evidence_refs"]]
        self.assertTrue(refs)
        for ref in refs:
            profile.resolve(ref)

    def test_bad_refs_and_unread_posting_are_refused(self):
        bad = [
            {"requirement": "SQL", "required": True, "status": "met", "evidence_refs": ["pv-0000000000000000:skill-01"]},
            {"requirement": "Excel", "required": True, "status": "met", "evidence_refs": [f"{PV}:skill-99"]},
        ]
        steps = [{"call": "handoff_to_preparer", "arguments": {
            "posting_id": "jp-2026-0388", "requirements": bad, "unresolved_gaps": [], "recommendation_reason": "x", "why": "x"}}]
        result, _ = run("fresh", steps, max_steps=1)
        problems = result.trace["steps"][0]["observation"]["problems"]
        self.assertTrue(any("has not been read" in p for p in problems))
        self.assertTrue(any("pv-0000000000000000" in p for p in problems))
        self.assertTrue(any("skill-99" in p for p in problems))
        self.assertEqual(result.stop_reason, "max_steps")


class TestStopsAndBudget(unittest.TestCase):
    def test_step_exhaustion(self):
        steps = [{"call": "list_employers", "arguments": {"why": "loop"}}] * 5
        result, provider = run("fresh", steps, max_steps=3)
        self.assertEqual((result.status, result.stop_reason), ("stopped", "max_steps"))
        self.assertEqual(len(provider.requests), 3)

    def test_budget_refuses_request_before_sending(self):
        result, provider = run("fresh", script("strong_fit.json"), limit=0.005)
        self.assertEqual(result.stop_reason, "budget_exhausted")
        self.assertEqual(provider.requests, [])
        self.assertEqual(result.budget["requests_sent"], 0)

    def test_budget_exhausts_midway_from_recorded_usage(self):
        heavy = {"input_tokens": 50_000, "output_tokens": 2_000}  # $0.0465 per step at verified rates
        steps = [{"call": "list_employers", "arguments": {"why": "x"}, "usage": heavy}] * 5
        result, provider = run("fresh", steps, limit=0.10)
        self.assertEqual(result.stop_reason, "budget_exhausted")
        self.assertLessEqual(result.budget["known_spend_usd"], 0.10)
        self.assertEqual(len(provider.requests), 2)

    def test_provider_error_records_uncertain_cost_and_stops(self):
        result, _ = run("fresh", [{"raise": "HTTP 500 simulated"}])
        self.assertEqual(result.stop_reason, "provider_error")
        self.assertFalse(result.budget["cost_is_certain"])
        self.assertGreater(result.budget["uncertain_spend_upper_bound_usd"], 0)

    def test_missing_usage_is_uncertain_and_stops_without_executing(self):
        result, _ = run("fresh", [{"call": "list_employers", "arguments": {"why": "x"}, "usage": None}])
        self.assertEqual(result.stop_reason, "usage_unknown")
        self.assertFalse(result.budget["cost_is_certain"])
        self.assertNotIn("observation", result.trace["steps"][0])

    def test_text_without_tool_call_is_invalid(self):
        result, _ = run("fresh", [{"text": "I think the first job is great."}])
        self.assertEqual(result.stop_reason, "no_valid_action")
        self.assertEqual(result.trace["steps"][0]["model_text"], "I think the first job is great.")

    def test_repeated_invalid_actions_stop(self):
        steps = [{"call": "search_postings", "arguments": {"employer": "Nowhere Inc", "why": "x"}}] * 4
        result, _ = run("fresh", steps)
        # an identical repeat of a refused action can only be refused again: stopped at the second one
        self.assertEqual(result.stop_reason, "repeated_invalid_action")

    def test_changed_correction_attempts_keep_the_three_attempt_limit(self):
        steps = [{"call": "search_postings", "arguments": {"employer": f"Nowhere {n}", "why": "x"}} for n in range(4)]
        result, _ = run("fresh", steps)
        self.assertEqual(result.stop_reason, "invalid_action")  # three different attempts, then the usual stop

    def test_budget_rules(self):
        with self.assertRaises(BudgetError):
            Budget(RUN_CEILING_USD + 0.01)
        with self.assertRaises(BudgetError):
            estimate_request({"model": "unpriced-model", "max_output_tokens": 10, "input": [], "tools": [], "instructions": ""})
        req = {"model": "gpt-5.4-mini", "instructions": INSTRUCTIONS, "input": [{"role": "user", "content": "x" * 4000}],
               "tools": TOOL_DEFINITIONS, "max_output_tokens": 2000}
        est = estimate_request(req)
        self.assertGreaterEqual(est.input_tokens_upper, len(json.dumps(req["tools"]).encode()) + 4000)
        self.assertAlmostEqual(est.usd_upper, (est.input_tokens_upper * 0.75 + 2000 * 4.50) / 1e6)

        class U:  # minimal stand-in for ResponseUsage
            input_tokens, output_tokens = 1_000_000, 1_000_000
            class input_tokens_details: cached_tokens = 200_000
        self.assertAlmostEqual(cost_from_usage("gpt-5.4-mini", U), 0.8 * 0.75 + 0.2 * 0.075 + 4.50)


class TestRequestShapeAndBoundary(unittest.TestCase):
    def setUp(self):
        self.run, self.provider = run("duplicate-history", script("duplicate_history.json"))

    def test_request_shape(self):
        req = self.provider.requests[0]
        self.assertEqual(req["model"], "gpt-5.4-mini")
        self.assertEqual((req["tool_choice"], req["parallel_tool_calls"], req["store"]), ("required", False, False))
        for tool in req["tools"]:
            self.assertTrue(tool["strict"])
            self.assertEqual(set(tool["parameters"]["required"]), set(tool["parameters"]["properties"]))

    def test_no_evaluation_labels_or_contact_in_model_inputs_or_trace(self):
        exp = load_expectations()
        contact = load_profile().contact
        blobs = {"requests": json.dumps(self.provider.requests, ensure_ascii=False),
                 "trace": json.dumps(self.run.trace, ensure_ascii=False)}
        forbidden = ["expected_action", "acceptable_actions", "must_not", "requirement_assessments",
                     contact["Name"], contact["Phone"], contact["Email"]]
        forbidden += [c["rationale"][:50] for c in exp["cases"]] + [c.get("clarifying_question", "")[:50] for c in exp["cases"] if c.get("clarifying_question")]
        for where, blob in blobs.items():
            for text in forbidden:
                self.assertNotIn(text, blob, f"{text!r} leaked into {where}")

    def test_run_never_reads_evals(self):
        opened = []
        real = pathlib.Path.read_text

        def spy(self, *a, **k):
            opened.append(Path(self).resolve())
            return real(self, *a, **k)

        with mock.patch.object(pathlib.Path, "read_text", spy):
            run("duplicate-history", script("duplicate_history.json"))
        self.assertTrue(opened)
        evals = (REPO_ROOT / "evals").resolve()
        self.assertFalse([p for p in opened if evals in p.parents])

    def test_runtime_modules_do_not_import_expectations(self):
        code = ("import sys, json; from aiapply.scout.agent import run_scout, load_scenario; "
                "from aiapply.scout.budget import Budget; from aiapply.scout.provider import ScriptedProvider; "
                "run_scout(load_scenario('fresh'), ScriptedProvider([{'text': 'x'}]), Budget(0.1)); "
                "print('aiapply.expectations' in sys.modules)")
        out = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(out.stdout.strip(), "False")

    def test_trace_file_is_prefixed_scripted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write_trace(self.run, tmp)
            self.assertTrue(path.name.startswith("SCRIPTED-duplicate-history-"))


class TestLiveSafeguards(unittest.TestCase):
    def test_live_provider_needs_key_and_disables_retries(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ProviderError) as ctx:
                OpenAIResponsesProvider()
            self.assertFalse(ctx.exception.possibly_billed)
        with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-not-a-real-key"}):
            provider = OpenAIResponsesProvider()  # constructs a client; makes no request
            self.assertEqual(provider._client.max_retries, 0)

    def test_cli_refuses_budget_above_ceiling_and_paid_rerun(self):
        with self.assertRaises(SystemExit):
            cli.main(["--scenario", "fresh", "--live", "--max-usd", "0.60"])
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "LIVE-fresh-earlier.json").write_text("{}")
            with mock.patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-not-a-real-key"}):
                with mock.patch.object(OpenAIResponsesProvider, "create", side_effect=AssertionError("no call")):
                    self.assertEqual(cli.main(["--scenario", "fresh", "--live", "--out", tmp]), 2)


if __name__ == "__main__":
    unittest.main()


class TestConvergingRefusals(unittest.TestCase):
    """Live 2026-11-30 (search-20261130T025517Z-f0761f): refusals with 3, 2, then 1 problems were stopped by the
    three-strike rule while the model was converging. A refusal with fewer problems than the previous one is progress;
    at most six refusals in a row are paid for."""

    def handoff(self, bad):
        reqs = [{"requirement": f"Skill {i}", "required": True, "status": "met", "evidence_refs": []} for i in range(bad)]
        reqs.append({"requirement": "SQL", "required": True, "status": "met", "evidence_refs": [f"{PV}:skill-01"]})
        return {"call": "handoff_to_preparer", "arguments": {"posting_id": "jp-2026-0388", "unresolved_gaps": [],
                                                             "recommendation_reason": "s", "why": "s", "requirements": reqs}}

    def test_fewer_problems_each_time_is_not_stopped(self):
        steps = [{"call": "read_posting", "arguments": {"posting_id": "jp-2026-0388", "why": "s"}},
                 self.handoff(3), self.handoff(2), self.handoff(1), self.handoff(0)]
        result, _ = run("strong-fit-0388", steps, max_steps=6)
        self.assertEqual(result.status, "handoff", result.stop_reason)

    def test_six_refusals_in_a_row_still_stop(self):
        steps = [{"call": "read_posting", "arguments": {"posting_id": "jp-2026-0388", "why": "s"}}] + \
            [self.handoff(n) for n in (6, 5, 4, 3, 2, 1, 0)]
        result, _ = run("strong-fit-0388", steps, max_steps=9)
        self.assertEqual(result.stop_reason, "invalid_action")
