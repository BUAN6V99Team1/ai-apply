"""M2 screening policy: offline checks.

The model's choices here are SCRIPTED. These tests check that the policy reaches
the Scout's instructions, that the code accepts each policy outcome without
deciding fit itself, and that the clarification limit is enforced in code. The limit was
revised for the M4 workspace from one per workflow run to one per candidate and posting. They do NOT show that a real model follows the policy.
"""

import json
import tempfile
import unittest
from pathlib import Path

from aiapply import workflow as wf
from aiapply.scout.agent import INSTRUCTIONS, load_scenario, run_scout
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider

PV = "pv-5f521747eb3980cd"


def s(tool, **args):
    return {"agent": "scout", "call": tool, "arguments": {**args, "why": f"SCRIPTED: {tool}"}}


def look(employer, posting_id):
    return [s("search_postings", employer=employer), s("read_posting", posting_id=posting_id),
            s("get_candidate_evidence", evidence_ids=[])]


class TestPolicyInInstructions(unittest.TestCase):
    def test_policy_text_is_in_the_scout_instructions(self):
        for phrase in ("generally comprehensive", "required credential not established in the profile",
                       "missing preferred credential alone does not disqualify", "At most one optional clarification"):
            self.assertIn(phrase, INSTRUCTIONS)

    def test_instructions_do_not_name_fixture_postings_or_labels(self):
        for leak in ("jp-2026-", "Green Belt", "Tableau Desktop", "expected_action"):
            self.assertNotIn(leak, INSTRUCTIONS)


class TestThreePolicyCases(unittest.TestCase):
    def test_required_and_undocumented_can_be_rejected_with_policy_reason(self):
        steps = look("Keystone Ridge Foods", "jp-2026-0317") + [s(
            "record_rejection", posting_id="jp-2026-0317", reason="required credential not established in the profile",
            requirements=[{"requirement": "Lean Six Sigma Green Belt certification (required)", "required": True,
                           "status": "not_established", "evidence_refs": []}])]
        run = run_scout(load_scenario("policy-required-undocumented"), ScriptedProvider(steps), Budget(0.10))
        self.assertEqual(run.status, "rejected")
        self.assertEqual(run.result["reason"], "required credential not established in the profile")

    def test_preferred_and_undocumented_does_not_block_handoff(self):
        reqs = [{"requirement": "2+ years analytics in warehouse or distribution", "required": True, "status": "met",
                 "evidence_refs": [f"{PV}:job-01", f"{PV}:job-02"]},
                {"requirement": "Lean Six Sigma Green Belt (preferred)", "required": False,
                 "status": "not_established", "evidence_refs": []}]
        steps = look("Northline Parts Supply", "jp-2026-0463") + [s(
            "handoff_to_preparer", posting_id="jp-2026-0463", requirements=reqs,
            unresolved_gaps=["Preferred Green Belt not established"], recommendation_reason="SCRIPTED")]
        run = run_scout(load_scenario("policy-preferred-undocumented"), ScriptedProvider(steps), Budget(0.10))
        self.assertEqual(run.status, "handoff")

    def test_ambiguous_training_allows_one_clarification(self):
        steps = look("Riverside Market Logistics", "jp-2026-0451") + [s(
            "request_clarification", posting_id="jp-2026-0451", question="SCRIPTED: certified?",
            blocking_requirement="Tableau Desktop Specialist certification (required)",
            requirements=[{"requirement": "Tableau Desktop Specialist certification", "required": True,
                           "status": "not_established", "evidence_refs": [f"{PV}:edu-02"]}])]
        run = run_scout(load_scenario("policy-ambiguous-training"), ScriptedProvider(steps), Budget(0.10))
        self.assertEqual(run.status, "clarification_requested")
        self.assertEqual(run.session.world.clarifications.used, 1)

    def test_second_clarification_for_the_same_posting_is_refused(self):
        """Revised policy: at most one question per candidate and posting (previously one per workflow run)."""
        scenario = dict(load_scenario("policy-ambiguous-training"), clarifications_already_asked=["jp-2026-0451"])
        clar = look("Riverside Market Logistics", "jp-2026-0451")[1:] + [s(
            "request_clarification", posting_id="jp-2026-0451", question="SCRIPTED: certified?",
            blocking_requirement="Tableau certification", requirements=[])]
        after = [s("record_rejection", posting_id="jp-2026-0451", requirements=[],
                   reason="required credential not established in the profile")]
        with tempfile.TemporaryDirectory() as tmp:
            run = wf.run_workflow(scenario, ScriptedProvider(clar + after), Budget(0.10), out_dir=Path(tmp))
        refused = [e for e in run.trace["timeline"] if e["kind"] == "observation" and e["tool"] == "request_clarification"]
        self.assertFalse(refused[0]["ok"])
        self.assertIn("at most one per candidate and posting", json.dumps(refused[0]["result"]))
        self.assertEqual((run.status, run.agent), ("rejected", "scout"))

    def test_a_question_about_another_posting_is_still_allowed(self):
        scenario = dict(load_scenario("policy-ambiguous-training"), clarifications_already_asked=["jp-2026-0317"])
        steps = look("Riverside Market Logistics", "jp-2026-0451") + [s(
            "request_clarification", posting_id="jp-2026-0451", question="SCRIPTED: certified?",
            blocking_requirement="Tableau certification", requirements=[])]
        with tempfile.TemporaryDirectory() as tmp:
            run = wf.run_workflow(scenario, ScriptedProvider(steps), Budget(0.10), out_dir=Path(tmp))
        self.assertEqual(run.status, "clarification_requested")

    def test_question_is_remembered_per_candidate_in_job_history(self):
        from aiapply.history import HistoryStore
        store = HistoryStore(":memory:")
        store.set_state("jp-2026-0451", "clarification_requested", "Earlier question?", "old-run")
        steps = look("Riverside Market Logistics", "jp-2026-0451") + [s(
            "request_clarification", posting_id="jp-2026-0451", question="SCRIPTED: again?",
            blocking_requirement="Tableau certification", requirements=[])]
        run = run_scout(load_scenario("policy-ambiguous-training"), ScriptedProvider(steps), Budget(0.10), store=store)
        obs = [e for e in run.trace["steps"] if e.get("model_action", {}).get("tool") == "request_clarification"][0]
        self.assertIn("Earlier question?", json.dumps(obs["observation"]))
        other = store.for_candidate("priya-raman")  # another candidate's question does not count
        run2 = run_scout(load_scenario("policy-ambiguous-training"), ScriptedProvider(steps), Budget(0.10), store=other)
        self.assertEqual(run2.status, "clarification_requested")

if __name__ == "__main__":
    unittest.main()
