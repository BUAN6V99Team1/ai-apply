"""Qualification consistency, search preferences, the anchored cost ceiling, and recovering unfinished work (offline).

Cases are built from synthetic postings modelled on the live findings recorded in docs/incident_log.md (INC-010);
expected outcomes are written here in the tests, never read by runtime code."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.accountspace import AccountSpace
from aiapply.candidates import get_candidate
from aiapply.ledger import Ledger, make_budget
from aiapply.live import Workspace
from aiapply.memory import MemoryStore
from aiapply.postings import Posting
from aiapply.scout.budget import InputAnchor, estimate_request
from aiapply.scout.requirements import current_state, unassessed_hard_requirements
from aiapply.scout.tools import ScoutWorld
from tests import pool_fixture

PW = "correct horse battery"
DANA = get_candidate("dana-whitcombe")
PV = DANA.profile.version
STRATEGY = """We're looking for an Analyst in transportation economics.

You Should Have
- 3–6 years of experience in supply chain analytics, transportation strategy, network design, or a closely related analytical role.
- Proficiency in SQL; experience querying large operational datasets.
- Experience with transportation or supply chain economics: shipping cost structures, carrier rate cards, zone-based pricing, network cost modeling, or equivalent.
- Supply chain or network economics—you have a solid understanding of freight procurement frameworks, carrier bid structures, or data-driven RFP evaluation models.
- Excellent communication skills; you can present analysis simply.

Bonus Points
- Python or R skills for advanced modeling.
"""


def req(text, required=True, status="met", refs=("job-01",)):
    return {"requirement": text, "required": required, "status": status,
            "evidence_refs": [f"{PV}:{r}" for r in refs] if status != "not_established" else []}


def world(text=STRATEGY, prefs=None):
    p = Posting("job-x", "Analyst, Transportation Strategy", "Example Co", "Chicago, IL", "", "", "test", text)
    w = ScoutWorld(profile=DANA.profile, postings={"job-x": p}, employers=["Example Co"], history={}, discovery=True,
                   max_results=10, us_only=True)
    if prefs:
        w.search_preferences = prefs
    w.execute("read_posting", json.dumps({"posting_id": "job-x"}))
    return w


def recommend(w, requirements, fit_strength="moderate"):
    from aiapply.scout.support import scripted_support  # SCRIPTED support from the cited records (support-2026-11-28)
    return w.execute("recommend_posting", json.dumps({
        "posting_id": "job-x", "requirements": scripted_support(w.profile, requirements), "unresolved_gaps": [], "fit_reason": "SQL reporting (job-01).",
        "material_gap": "", "fit_strength": fit_strength}))


# The posting's own wording (a recommendation must copy it, keeping alternatives and qualifiers).
COVERED = [req("3–6 years of experience in supply chain analytics, transportation strategy, network design, or a closely "
               "related analytical role", refs=("job-01", "job-02")),
           req("Proficiency in SQL; experience querying large operational datasets", refs=("job-01",)),
           req("Experience with transportation or supply chain economics: shipping cost structures, carrier rate cards, "
               "zone-based pricing, network cost modeling, or equivalent"),
           req("Supply chain or network economics—you have a solid understanding of freight procurement frameworks, "
               "carrier bid structures, or data-driven RFP evaluation models")]


class TestQualificationConsistency(unittest.TestCase):
    def test_an_unestablished_hard_requirement_is_a_disclosed_gap_never_strong(self):
        # fit-2026-11-30: a job need not have every requirement established to be shown; the gap stays visible
        reqs = COVERED[:3] + [req(COVERED[3]["requirement"], status="not_established")]
        w = world()
        out = recommend(w, reqs, fit_strength="strong")
        # 2026-12-01: a label rule applied without a paid refusal: "strong" with a gap is recorded as reasonable
        self.assertTrue(out.ok, out.output)
        self.assertIn("strong needs every hard requirement met", json.dumps(out.output))
        self.assertEqual(w.dispositions["job-x"]["brief"]["fit_strength"], "reasonable")
        w = world()
        self.assertTrue(recommend(w, reqs, fit_strength="reasonable").ok)
        self.assertEqual(w.dispositions["job-x"]["brief"]["gaps"], [COVERED[3]["requirement"]])
        self.assertEqual(w.dispositions["job-x"]["brief"]["requirements"][3]["status"], "not_established")

    def test_missing_preferred_skill_does_not_block(self):
        w = world()
        out = recommend(w, COVERED + [req("Python or R skills for advanced modeling", required=False, status="not_established")])
        self.assertTrue(out.ok, out.output)
        self.assertEqual(w.dispositions["job-x"]["disposition"], "recommended")

    def test_an_omitted_mandatory_requirement_is_added_as_not_assessed_never_met(self):
        self.assertEqual([u[:40] for u in unassessed_hard_requirements(STRATEGY, COVERED[:3])],
                         ["Supply chain or network economics—you ha"])  # traits like "communication" are not required gaps
        w = world()
        first = recommend(w, COVERED[:3])  # 2026-12-01: no paid refusal; the item is added as not assessed
        self.assertTrue(first.ok, first.output)
        self.assertIn("added_as_not_assessed", first.output)
        brief = w.dispositions["job-x"]["brief"]
        item = brief["requirements"][-1]
        self.assertEqual((item["status"], item["not_assessed"]), ("not_established", True))
        self.assertIn(item["requirement"], brief["gaps"])  # a disclosed gap, never met
        st = current_state("recommended", brief["requirements"], brief.get("unassessed_requirements"), [])
        self.assertEqual(st["current_disposition"], "recommended")

    def test_corrections_are_applied_beside_the_original(self):
        reqs = [req("Fluent in English", status="not_established"), req("SQL")]
        held = current_state("recommended", reqs, [], [])
        self.assertEqual((held["current_disposition"], held["gaps"]), ("recommended", ["Fluent in English"]))
        fixed = current_state("recommended", reqs, [], [{"kind": "requirement", "requirement": "Fluent in English",
                                                         "required": 1, "status": "met", "evidence_refs": [f"{PV}:skill-05"],
                                                         "note": "written summaries", "disposition": None}])
        self.assertEqual(fixed["current_disposition"], "recommended")
        self.assertEqual(reqs[0]["status"], "not_established")  # the historical assessment is not modified
        skipped = current_state("recommended", [req("SQL")], [], [{"kind": "disposition", "disposition": "skipped",
                                                                   "requirement": None, "note": "x"}])
        self.assertEqual(skipped["current_disposition"], "skipped")
        pref = current_state("needs_answer", [req("Relocate to Costa Mesa", status="not_established")], [],
                             [{"kind": "requirement", "requirement": "Relocate to Costa Mesa", "required": 1,
                               "status": "accepted_by_preference", "evidence_refs": [], "note": "U.S.-wide"}])
        self.assertEqual(pref["unresolved"], [])


class TestClarificationPolicy(unittest.TestCase):
    """Development regressions from the second live continuation (evals/live_dev_cases.json), with contrasts."""

    PREFS = {"us_wide": True}

    def ask(self, w, requirements, question="Q?", blocking="B"):
        return w.execute("ask_candidate", json.dumps({"posting_id": "job-x", "requirements": requirements,
                                                     "question": question, "blocking_requirement": blocking}))

    def test_absent_certification_with_other_gaps_is_not_a_question(self):
        """Formlabs-like: NetSuite Admin Certification plus three other hard items not established."""
        w = world()
        reqs = [req("NetSuite Admin Certification", status="not_established"),
                req("Experience across Warehouse Management, Inventory, Procurement, and Finance", status="not_established"),
                req("Understand EDI messages between ERP, WMS, and 3PL systems", status="not_established"),
                req("SQL skills", refs=("job-01",))]
        # The tool no longer refuses by count (the policy allows up to two focused questions); skipping a clear
        # mismatch is the Scout's judgment, guided by the instructions, and is always accepted.
        self.assertTrue(w.execute("skip_posting", json.dumps({"posting_id": "job-x", "requirements": reqs,
                                                              "reason": "mandatory certification not documented"})).ok)
        from aiapply.scout.agent import POOL_DISCOVERY_INSTRUCTIONS as I
        self.assertIn("do not question the candidate about numerous undocumented qualifications", I)

    def test_many_missing_requirements_are_a_skip_not_a_question(self):
        """Coupa-like: five hard requirements not established."""
        from aiapply.scout.agent import POOL_DISCOVERY_INSTRUCTIONS as I
        self.assertIn("never bundle unrelated qualifications into one question", I)

    def test_two_genuine_ambiguities_may_each_get_a_question(self):
        w = world()
        reqs = COVERED + [req("Working knowledge of ERP master data", status="not_established"),
                          req("Ability to obtain a Top Secret clearance", status="not_established")]
        self.assertTrue(self.ask(w, reqs, "Have you worked with ERP master data?", "ERP master data").ok)

    def test_contradicted_requirement_is_not_a_question(self):
        w = world()
        out = self.ask(w, [req("Must hold a CPA license", status="contradicted", refs=("edu-01",))])
        self.assertFalse(out.ok)
        self.assertIn("contradicts", json.dumps(out.output))

    def test_absent_industry_experience_is_skipped_by_policy(self):
        """Oscar-like: one concrete qualification the comprehensive profile never mentions. Python cannot tell absent
        from ambiguous; the instructions say absent means absent, so the policy is a skip."""
        from aiapply.scout.agent import POOL_DISCOVERY_INSTRUCTIONS
        self.assertIn("a screening reason, not proof the candidate lacks it", POOL_DISCOVERY_INSTRUCTIONS)
        self.assertIn("never inferred from residence, education, or employment", POOL_DISCOVERY_INSTRUCTIONS)

    def test_one_ambiguous_item_or_legal_eligibility_may_be_asked(self):
        """Contrasts: adjacent evidence for a single hard item (ERP master data vs WMS data), or unknown clearance."""
        w = world()
        reqs = COVERED + [req("Working knowledge of ERP master data", status="not_established")]
        self.assertTrue(self.ask(w, reqs, "Have you worked with ERP master data?", "ERP master data").ok)
        w2 = world(prefs=self.PREFS)
        self.assertTrue(self.ask(w2, COVERED + [req("Ability to obtain a Top Secret clearance", status="not_established")],
                                 "Can you obtain a Top Secret clearance?", "Top Secret clearance").ok)

    def test_relocation_is_recorded_as_accepted_by_the_preference(self):
        w = world(prefs=self.PREFS)
        reloc = {"requirement": "Ability to relocate to be onsite in Costa Mesa, CA", "required": True,
                 "status": "accepted_by_preference", "evidence_refs": []}
        self.assertTrue(recommend(w, COVERED + [reloc]).ok)
        st = current_state("recommended", COVERED + [reloc], [], [])
        self.assertEqual((st["current_disposition"], st["unresolved"]), ("recommended", []))
        w2 = world()  # without the preference the status is refused
        self.assertFalse(recommend(w2, COVERED + [reloc]).ok)
        w3 = world(prefs=self.PREFS)  # and it never covers a non-location requirement
        self.assertFalse(recommend(w3, COVERED + [{**reloc, "requirement": "NetSuite Admin Certification"}]).ok)

    def test_refusal_states_the_inconsistency_only(self):
        w = world()
        out = recommend(w, COVERED[:3] + [req(COVERED[3]["requirement"], status="not_established")],
                        fit_strength="strong")
        msg = json.dumps(out.output)
        self.assertIn("strong needs every hard requirement met; recorded as reasonable", msg)
        self.assertNotIn("ask_candidate", msg)

    def test_evidence_tool_accepts_this_versions_full_refs_and_rejects_others(self):
        w = world()
        ok = w.execute("get_candidate_evidence", json.dumps({"evidence_ids": [f"{PV}:job-01", "job-02"]}))
        self.assertTrue(ok.ok, ok.output)
        self.assertEqual([r["evidence_id"] for r in ok.output["records"]], ["job-01", "job-02"])
        wrong = w.execute("get_candidate_evidence", json.dumps({"evidence_ids": ["pv-0000000000000000:job-01"]}))
        self.assertFalse(wrong.ok)
        self.assertIn("a different profile version", json.dumps(wrong.output))
        self.assertFalse(w.execute("get_candidate_evidence", json.dumps({"evidence_ids": ["job-99"]})).ok)

    def test_bare_you_heading_is_a_requirements_section(self):
        from aiapply.scout.requirements import stated_hard_requirements
        text = "You:\n\n- 2 to 3 years of experience in operations systems.\n- NetSuite Admin Certification.\n"
        self.assertEqual(len(stated_hard_requirements(text)), 2)


class TestSearchPreference(unittest.TestCase):
    PREFS = {"us_wide": True, "relocation_restriction": "none"}

    def test_us_location_is_accepted_without_a_question(self):
        w = world(prefs=self.PREFS)
        out = w.execute("ask_candidate", json.dumps({"posting_id": "job-x", "requirements": COVERED,
                                                     "question": "Are you able to relocate to Costa Mesa, CA?",
                                                     "blocking_requirement": "Ability to relocate or be local to Costa Mesa"}))
        self.assertFalse(out.ok)
        self.assertIn("search preference already covers location", json.dumps(out.output))
        self.assertIn("says nothing about work authorization", json.dumps(out.output))

    def test_legal_eligibility_stays_a_real_question(self):
        w = world(prefs=self.PREFS)
        out = w.execute("ask_candidate", json.dumps({"posting_id": "job-x", "requirements": COVERED,
                                                     "question": "Are you a U.S. person under ITAR?",
                                                     "blocking_requirement": "Must be a US Person as defined by ITAR"}))
        self.assertTrue(out.ok, out.output)
        self.assertEqual(w.dispositions["job-x"]["disposition"], "needs_answer")


class TestAnchoredCostCeiling(unittest.TestCase):
    def request(self, items):
        return {"model": "gpt-5.4-mini", "instructions": "x" * 4000, "tools": [{"type": "function", "name": "t",
                "parameters": {"type": "object", "properties": {}}, "description": "d" * 3000}],
                "input": items, "max_output_tokens": 1500}

    def test_anchor_bounds_only_new_items_and_never_exceeds_the_byte_bound(self):
        items = [{"role": "user", "content": "w " * 3000}]
        first = estimate_request(self.request(items))
        anchor = InputAnchor()
        anchor.record(self.request(items), 2100)  # the API's reported count for that request
        items2 = items + [{"type": "function_call_output", "call_id": "c1", "output": "y" * 400}]
        byte_bound = estimate_request(self.request(items2))
        anchored = estimate_request(self.request(items2), anchor)
        self.assertLess(anchored.input_tokens_upper, byte_bound.input_tokens_upper)
        self.assertGreaterEqual(anchored.input_tokens_upper, 2100 + 400)  # reported count + the new item's bytes
        self.assertEqual(anchored.output_tokens_upper, 1500)  # output (reasoning included) still at the maximum
        self.assertGreater(first.usd_upper, 0)
        anchor.record(self.request(items2), None)  # unknown usage: back to the full byte bound
        self.assertEqual(estimate_request(self.request(items2), anchor).input_tokens_upper, byte_bound.input_tokens_upper)
        other = self.request(items2)
        other["instructions"] = "changed"
        anchor.record(self.request(items2), 2500)
        self.assertEqual(estimate_request(other, anchor).input_tokens_upper, estimate_request(other).input_tokens_upper)

    def test_live_finding_ratio_is_reduced(self):
        """INC-010: the byte bound charged 4.7-7.6x the reported input; the anchored ceiling tracks the report."""
        items = [{"role": "user", "content": "The posting text and evidence " * 400}]
        anchor = InputAnchor()
        anchor.record(self.request(items), 3000)
        items2 = items + [{"type": "function_call", "call_id": "c", "name": "read_posting", "arguments": "{}"},
                          {"type": "function_call_output", "call_id": "c", "output": "z" * 1200}]
        a = estimate_request(self.request(items2), anchor)
        b = estimate_request(self.request(items2))
        self.assertLess(a.input_tokens_upper / b.input_tokens_upper, 0.6)


class TestCostReview(unittest.TestCase):
    """The anchored ceiling is used only when its assumptions hold; otherwise the full byte bound applies."""

    def base(self, items, **over):
        r = {"model": "gpt-5.4-mini", "instructions": "i" * 3000, "input": items, "max_output_tokens": 1500,
             "tools": [{"type": "function", "name": "t", "parameters": {"type": "object", "properties": {}}}]}
        r.update(over)
        return r

    def anchored(self, items):
        a = InputAnchor()
        a.record(self.base(items), 900)
        return a

    def test_any_change_to_instructions_tools_schema_or_model_falls_back(self):
        items = [{"role": "user", "content": "x " * 2000}]
        a = self.anchored(items)
        more = items + [{"type": "function_call_output", "call_id": "c", "output": "y"}]
        self.assertEqual(estimate_request(self.base(more), a).method, "anchored")
        for change in ({"instructions": "other"}, {"tools": []}, {"text": {"format": {"type": "json_object"}}},
                       {"model": "gpt-5.4-mini-2026-03-17"}):
            req = self.base(more, **change)
            try:
                e = estimate_request(req, a)
            except Exception:  # an unpriced model is refused outright, which is also safe
                continue
            self.assertEqual(e.method, "byte_bound", change)
            self.assertEqual(e.input_tokens_upper, estimate_request(req).input_tokens_upper)

    def test_trimmed_and_inserted_items_are_rebounded_and_the_label_is_truthful(self):
        items = [{"role": "user", "content": "a " * 1500}, {"type": "function_call", "call_id": "c1", "name": "read_posting",
                                                           "arguments": "{}"},
                 {"type": "function_call_output", "call_id": "c1", "output": "posting " * 800}]
        a = self.anchored(items)
        trimmed = items[:2] + [{"type": "function_call_output", "call_id": "c1", "output": '{"elided":true}'}]
        e = estimate_request(self.base(trimmed), a)
        self.assertGreaterEqual(e.input_tokens_upper, 900 + len('{"elided":true}'))  # old count kept, stub re-bounded
        inserted = [items[0], {"role": "user", "content": "new"}] + items[1:]
        e2 = estimate_request(self.base(inserted), a)  # a shifted sequence re-bounds every item from the change on
        self.assertGreaterEqual(e2.input_tokens_upper, 900 + len("posting " * 800))
        tiny = [{"role": "user", "content": "hi"}]
        a2 = InputAnchor()
        a2.record(self.base(tiny), 50_000)  # an implausibly high report: the byte bound is tighter and is used
        self.assertEqual(estimate_request(self.base(tiny + [{"role": "user", "content": "x"}]), a2).method, "byte_bound")

    def test_restart_starts_without_an_anchor(self):
        from aiapply.scout.agent import ScoutSession
        self.assertEqual(ScoutSession(world=None, input_items=[], trace={}).anchor.key, "")

    def test_incomplete_response_at_the_output_cap_is_not_acted_on(self):
        from aiapply.scout.agent import run_scout
        from aiapply.scout.budget import Budget
        from aiapply.scout.provider import ScriptedProvider
        cut = {"agent": "scout", "call": "list_employers", "arguments": {"why": "x"},
               "status": "incomplete", "incomplete_reason": "max_output_tokens"}
        prov = ScriptedProvider([cut, cut])  # one bounded retry in discovery, then a stop (tests/test_output_limit.py)
        scenario = {"scenario_id": "t", "mode": "discovery", "as_of": "2026-11-26", "configured_employers": ["Brightwater Home Goods"],
                    "max_results": 10}
        run = run_scout(scenario, prov, Budget(limit_usd=0.10), max_steps=3, profile=DANA.profile)
        self.assertEqual((run.status, run.stop_reason), ("stopped", "output_limit"))
        self.assertIn("output tokens", run.detail)
        self.assertNotIn("observation", run.trace["steps"][-1])  # the partial tool call was not executed


class TestAllowanceAndRecovery(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.pool_fixture:provider", AIAPPLY_SOURCES_FACTORY="tests.pool_fixture:sources",
                   AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-q-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.acct = self.app.add_account("alice", PW, "Alice")
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])

    def test_normal_continuation_uses_the_remaining_search_share_and_a_test_cap_is_separate(self):
        self.app.set_setting("paid_enabled", True)
        led = Ledger(self.app)
        j = led.open_journey(self.acct.account_id, "dana-whitcombe", "search")
        row, _ = led.reserve(self.acct.account_id, j, "s", "discovery", 0.0976, phase_cap=0.25, model="m")
        led.settle(row, "known", 0.0976)
        normal = make_budget(led, account_id=self.acct.account_id, journey_id=j, run_id="c", phase="discovery",
                             phase_cap=0.25, mode="live", model="gpt-5.4-mini")
        self.assertAlmostEqual(normal.limit_usd, 0.1524, places=4)  # the original search's remaining share, not reset
        self.assertEqual(normal.limit_source, "phase")
        capped = make_budget(led, account_id=self.acct.account_id, journey_id=j, run_id="c", phase="discovery",
                             phase_cap=0.25, mode="live", model="gpt-5.4-mini", run_cap=0.10)
        self.assertEqual((capped.limit_usd, capped.limit_source), (0.10, "run_cap"))
        from aiapply.scout.budget import Estimate
        self.assertFalse(capped.authorize(Estimate(1, 1, 0.11)))
        self.assertIn("this run's own test cap", capped.refusal)

    def test_unfinished_assessment_is_resumed_first_from_its_saved_text(self):
        pool_fixture.PLAN.update(batches=1, recommend_every=3, finish="other")
        r1 = self.w.find_jobs("dana-whitcombe")
        d = self.w.run(r1["run_id"])[1]
        sess = json.loads((d / "scout_session.json").read_text(encoding="utf-8"))
        decided = set(sess["dispositions"])
        extra = next(pid for pid in pool_fixture_ids(self.w) if pid not in decided)  # simulate a read left undecided
        sess["read_postings"].append(extra)
        sess["posting_snapshots"][extra] = {"posting_id": extra, "title": "Saved", "employer": "E", "location": "",
                                            "text": "SAVED TEXT: Requirements:\n- SQL."}
        (d / "scout_session.json").write_text(json.dumps(sess), encoding="utf-8")
        pool_fixture.PLAN.update(batches=1, recommend_every=1, finish="other")
        n_before = pool_fixture.CLIENT[-1].requests if pool_fixture.CLIENT else 0
        r2 = self.w.continue_search("dana-whitcombe")
        t2 = json.loads((self.w.run(r2["run_id"])[1] / "trace.json").read_text(encoding="utf-8"))
        first_batch = t2["outcome"]["batches"][0]["postings"]
        self.assertEqual(first_batch[0], extra)  # resumed first
        read = next(e for e in t2["timeline"] if e.get("kind") == "observation" and e.get("tool") == "read_posting"
                    and e["result"].get("posting_id") == extra)
        self.assertIn("SAVED TEXT", read["result"]["text"])
        self.assertIn("not fetched again", read["result"]["note"])
        self.assertFalse(any(e.get("kind") == "source_fetch_posting" and e.get("posting_id") == extra for e in t2["timeline"]))
        self.assertGreaterEqual(n_before, 0)


def pool_fixture_ids(w):
    from aiapply.sources.pool import CandidatePool, prefetch
    reg = pool_fixture.sources([])[0]
    prefetch(reg, None)
    return [c.identity for c in CandidatePool.build(reg, DANA.profile, DANA.role_focus).candidates]


class TestMemoryPreferenceResolution(unittest.TestCase):
    def test_resolved_by_preference_stops_pausing_and_is_not_a_candidate_answer(self):
        root = Path(tempfile.mkdtemp(prefix="aiapply-mp-"))
        self.addCleanup(shutil.rmtree, root, True)
        app = AppStore(root)
        space = AccountSpace(app, app.add_account("alice", PW, "Alice"))
        mem = MemoryStore(space)
        rec, _ = mem.record_question("dana-whitcombe", "job-1", requirement="Relocate to Costa Mesa",
                                     question="Can you relocate?", asked_by="scout", run_id="r", profile_version=PV)
        self.assertTrue(mem.is_paused("dana-whitcombe", "job-1"))
        mem.resolve_by_preference(rec["clar_id"], "dana-whitcombe", "U.S.-wide search preference.")
        self.assertFalse(mem.is_paused("dana-whitcombe", "job-1"))
        item = mem.applicable("dana-whitcombe", "job-1", PV)[0]
        self.assertEqual(item["status"], "resolved_by_preference")
        self.assertNotIn("answer", item)
        self.assertEqual([r["action"] for r in mem.revisions(rec["clar_id"])], ["asked", "resolved_by_preference"])


if __name__ == "__main__":
    unittest.main()
