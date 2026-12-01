"""Support for required items marked met (support-2026-11-28; aiapply/scout/support.py), offline.

SCRIPTED submissions and real tools on Renata Okafor's synthetic profile. They check the software's mechanics: what
is refused, reminded, held, kept through compaction. They do not show that a live Scout assesses more accurately.
A passage that exists in a record is never treated as proof of support.
"""

from __future__ import annotations

import json
import unittest
from datetime import date

from aiapply.candidates import get_candidate
from aiapply.postings import Posting
from aiapply.scout import support
from aiapply.scout.agent import decision_summary
from aiapply.scout.requirements import current_state, unresolved_mandatory
from aiapply.scout.tools import ScoutWorld

REN = get_candidate("renata-okafor").profile
PV = REN.version
TODAY = date(2026, 11, 28)
JOB01 = "Distribution Operations Manager | Granite Peak Retail, Groveport, OH | Mar 2022 – Present"
JOB02 = "Inventory Control Supervisor | Granite Peak Retail, Groveport, OH | Aug 2019 – Feb 2022"
JOB03 = "Transportation Analyst | Tri-County Freight Services, Columbus, OH | Jun 2015 – Jul 2019"
WMS = "warehouse management system (RF picking, yard module), transportation management system reporting"


def item(text, sup, explanation="How the passages establish it.", alt=None, required=True, status="met"):
    refs = sorted({f"{PV}:{r}" for r, _ in sup})
    return {"requirement": text, "required": required, "status": status, "evidence_refs": refs,
            "support": [{"ref": f"{PV}:{r}", "passage": p} for r, p in sup] if sup else None,
            "explanation": explanation if sup else None, "posting_alternative": alt}


def world(*bullets, preferred=()):
    text = "FICTIONAL posting.\n\nRequirements:\n" + "".join(f"- {b}\n" for b in bullets)
    if preferred:
        text += "\nPreferred qualifications:\n" + "".join(f"- {b}\n" for b in preferred)
    w = ScoutWorld(profile=REN, postings={"fx:1": Posting("fx:1", "Material Planner", "Fixture Co", "Columbus, OH", "",
                                                          "", "fixture", text)},
                   employers=["Fixture Co"], history={}, discovery=True, search_preferences={"us_wide": True})
    w.execute("read_posting", json.dumps({"posting_id": "fx:1"}))
    return w


def recommend(w, reqs):
    return w.execute("recommend_posting", json.dumps({
        "posting_id": "fx:1", "requirements": reqs, "unresolved_gaps": [], "fit_reason": "SCRIPTED fit reason.",
        "material_gap": "", "fit_strength": "moderate"}))


class TestContract(unittest.TestCase):
    def test_misquoted_passage_foreign_ref_and_shortened_wording_are_refused(self):
        full = "Bachelor's degree in a technical field (i.e. engineering, analytics, etc.) or business field (i.e. supply chain management, etc.)"
        w = world(full)
        bad = item(full, [("edu-01", "B.S. in Industrial Engineering")])  # not in the record
        out = recommend(w, [bad])
        self.assertFalse(out.ok)
        self.assertIn("not an exact excerpt", json.dumps(out.output))
        short = item("Bachelor's degree in a technical field or business field",
                     [("edu-01", "B.S., Supply Chain Management (minor: business analytics)")])
        # each problem on a fresh world: since 2026-12-01 a second contract problem for the same posting records the
        # item as not shown (a disclosed gap) instead of a further paid refusal (tested in TestOneCorrection)
        out = recommend(world(full), [short])
        self.assertIn("copy the requirement from the posting", json.dumps(out.output))
        foreign = item(full, [("edu-01", "B.S., Supply Chain Management")])
        foreign["support"][0]["ref"] = f"{PV}:job-01"
        self.assertIn("not one of this item's evidence_refs", json.dumps(recommend(world(full), [foreign]).output))
        self.assertNotIn("fx:1", w.dispositions)

    def test_a_complete_supported_item_is_accepted_without_another_call(self):
        w = world("Proficiency in SQL; experience querying large operational datasets.")
        out = recommend(w, [item("Proficiency in SQL; experience querying large operational datasets.",
                                 [("job-03", "from SQL extracts of the transportation management system"),
                                  ("skill-03", "SQL, Excel (Power Query, pivot tables), Power BI")])])
        self.assertTrue(out.ok, out.output)
        self.assertEqual(out.output["recorded"], "recommended")
        self.assertNotIn("support", json.dumps(out.output))  # the tool result stays compact

    def test_quote_accuracy_is_not_described_as_proof(self):
        self.assertIn("NOT proof", support.__doc__)
        from aiapply.scout.agent import POOL_DISCOVERY_INSTRUCTIONS
        self.assertIn("that does not prove support", POOL_DISCOVERY_INSTRUCTIONS)


class TestDistinctions(unittest.TestCase):
    def test_accurate_quotation_that_does_not_support_is_recorded_as_a_gap(self):
        # support-2026-12-01: the cited records are read in full, so a qualifier they do not show is recorded at once
        # as a disclosed gap (a reminder cost a paid round trip, and the Scout sometimes abandoned the job after it)
        req = "Experience with ERP systems such as Oracle, NetSuite, and CRM systems like Salesforce."
        w = world(req)
        reqs = [item(req, [("skill-02", WMS)], "She uses enterprise operations systems.")]
        second = recommend(w, reqs)
        self.assertTrue(second.ok, second.output)
        self.assertEqual(second.output["recorded"], "recommended")  # the job stays worth considering, with the gap
        self.assertEqual(second.output["recorded_as_gaps_support_not_shown"], [req])
        third = recommend(w, reqs)  # a repeated attempt changes nothing
        self.assertEqual(third.output["recorded"], "already recommended (unchanged)")
        d = w.dispositions["fx:1"]
        self.assertFalse(d["held"])
        brief = d["brief"]
        self.assertEqual(brief["requirements"][0]["status"], "not_established")  # never recorded as met
        self.assertEqual(brief["support_not_shown"][0]["not_shown"], ["named system: ERP", "named system: CRM"])
        # fit-2026-11-30: the unsupported claim is rejected (recorded as not established, never met) and disclosed
        # as a gap; the job itself stays worth considering
        st = current_state("recommended", brief["requirements"], brief.get("unassessed_requirements"), [])
        self.assertEqual((st["current_disposition"], st["unresolved"]), ("recommended", []))
        self.assertEqual(st["requirements"][0]["status"], "not_established")
        self.assertTrue(st["requirements"][0]["support_not_shown"])
        self.assertEqual(st["gaps"], [req])
        # a reviewed correction replaces the unsupported claim
        fixed = current_state("recommended", brief["requirements"], None, [{
            "kind": "requirement", "requirement": req, "required": 1, "status": "met", "evidence_refs": [],
            "note": "reviewed", "category": None}])
        self.assertEqual(fixed["current_disposition"], "recommended")

    def test_explicitly_permitted_alternative_and_named_system_variants(self):
        sap = ["Configured purchase orders in SAP S/4HANA for three plants"]
        self.assertEqual(support.signals("Experience with ERP and/or WMS platforms (e.g., NetSuite, SAP, Oracle, or similar)",
                                         [WMS]), [])  # WMS is explicitly accepted
        self.assertTrue(support.signals("Oracle ERP experience required", sap))  # Oracle required: SAP is not Oracle
        self.assertEqual(support.signals("Experience with Oracle or a similar ERP system", sap), [])  # SAP is an ERP
        self.assertTrue(support.signals("Experience with Oracle or a similar ERP system", [WMS]))  # a WMS is not an ERP
        self.assertEqual(support.signals("Ability to learn new systems such as Oracle", [WMS]), [])  # ability to learn
        self.assertEqual(support.signals("Willingness to learn Oracle", [WMS]), [])
        self.assertTrue(support.signals("2+ years of hands-on experience using Oracle", [JOB01]))  # prior use

    def test_parenthetical_list_names_alternatives_not_a_mandatory_industry(self):
        # live 2026-11-30 (DoorDash Restaurant Growth, event 20): "(consulting, tech, banking)" was read as requiring
        # banking; a bare parenthetical list names kinds or alternatives
        from aiapply.scout.support import signals
        req = "You have 4-6+ years of experience in a problem-solving role (consulting, tech, banking)."
        self.assertEqual(signals(req, ["Data Scientist, research analytics office, 2019-2026"]), [])
        self.assertIn("4+ years", " ".join(signals(req, ["Analyst, 2024-2026"])))  # the years still count
        self.assertEqual(signals("3+ years of experience in banking", ["Data Scientist 2020-2026"]),
                         ["industry environment: banking"])  # a stated industry still needs support
        self.assertEqual(signals("Experience with SQL, Python and Tableau", ["Used SQL and Python"]),
                         ["named system: Tableau"])  # a list outside parentheses is unchanged

    def test_preferred_named_system_never_blocks(self):
        w = world("Proficiency in SQL.", preferred=("Oracle ERP experience.",))
        out = recommend(w, [item("Proficiency in SQL.", [("skill-03", "SQL, Excel (Power Query, pivot tables)")]),
                            item("Oracle ERP experience.", [], required=False, status="not_established")])
        self.assertTrue(out.ok, out.output)
        self.assertEqual(out.output["recorded"], "recommended")

    def test_general_transferable_experience_is_met_by_examples(self):
        req = "Excellent communication skills; you can present analysis simply to leadership."
        w = world(req)
        out = recommend(w, [item(req, [("job-01", "present the site KPI review to the general manager")])])
        self.assertTrue(out.ok, out.output)
        self.assertEqual(out.output["recorded"], "recommended")

    def test_industry_experience_is_not_established_by_adjacent_work(self):
        req = "6+ years of experience in a supply chain or production role within a fast-paced manufacturing environment dealing with complex assemblies."
        sig = support.signals(req, [JOB01, JOB02, JOB03], today=TODAY)
        self.assertEqual(sig, ["industry environment: manufacturing / assemblies / production"])  # years are shown
        plant = ["Lead kaizen events on two packaging lines in a snack-food plant with 180 production employees.",
                 "Dates: March 2016–Present; full-time."]
        self.assertEqual(support.signals(req, plant, today=TODAY), [])  # a plant shows a manufacturing environment

    def test_legal_status_and_travel_are_not_established_by_location(self):
        self.assertTrue(support.signals("Must be a U.S. citizen", [JOB01]))  # residence is not citizenship
        self.assertTrue(support.signals("Ability to travel up to 10% of the time.",
                                        ["Distribution operations manager with ten years across transportation analysis"]))
        w = world("Ability to travel up to 10% of the time.")
        out = recommend(w, [{"requirement": "Ability to travel up to 10% of the time.", "required": True,
                             "status": "accepted_by_preference", "evidence_refs": [], "support": None,
                             "explanation": None, "posting_alternative": None}])
        self.assertIn("says nothing about willingness to travel", json.dumps(out.output))

    def test_duration_needs_dated_records_with_overlaps_counted_once(self):
        req = "6+ years of experience in supply chain or logistics operations."
        self.assertEqual(support.signals(req, [JOB01], today=TODAY),
                         ["6+ years: the quoted dates cover about 4.7 years"])  # one record is not enough
        self.assertEqual(support.signals(req, [JOB01, JOB02, JOB03], today=TODAY), [])  # three dated records are
        self.assertEqual(support.duration_years(["Jan 2020 – Dec 2022", "Jan 2021 – Dec 2021"], TODAY), 2.9)  # overlap
        self.assertTrue(support.signals(req, ["Managed outbound operations for a regional distribution centre"]))
        self.assertEqual(support.signals("5+ years of supply chain experience",
                                         ["Distribution operations manager with ten years across transportation"]), [])

    def test_compaction_keeps_the_unresolved_qualifier(self):
        req = "Ability to travel up to 10% of the time."
        w = world(req)
        reqs = [item(req, [("other-02", "Distribution operations manager with ten years across transportation analysis")])]
        recommend(w, reqs)
        recommend(w, reqs)
        short = decision_summary("fx:1", w.dispositions["fx:1"])
        self.assertEqual(short["recorded"], "recommended")  # travel not shown: to confirm, never a hold (2026-12-01)
        self.assertIn("travel", short["qualifiers_not_shown"][0])
        self.assertNotIn("support", json.dumps(short))  # passages stay in the trace and brief, not in the context


class TestStructurallyEmptySupport(unittest.TestCase):
    def test_the_observed_date_only_response_is_refused(self):
        """The live fixed-case check (evidence/experiments/support-fixed-cases-20261128, fx-06, event 4) quoted only
        dates for '2+ years ... built and optimized processes'. Its original response is unchanged; the same item is
        now refused with a concise observation."""
        from pathlib import Path
        tr = json.loads(Path("evidence/experiments/support-fixed-cases-20261128/traces/fx-06-transferable.json")
                        .read_text(encoding="utf-8"))
        call = next(e for e in tr["timeline"] if e.get("kind") == "tool_call" and e["tool"] == "recommend_posting"
                    and e["seq"] == 4)
        item = call["arguments"]["requirements"][0]
        self.assertEqual([s["passage"] for s in item["support"]], ["Mar 2022 – Present", "Aug 2019 – Feb 2022",
                                                                    "2023–2024", "2022"])
        problems, flagged = support.check([item], "", REN.resolve, TODAY)
        self.assertEqual(len(problems), 1)
        self.assertIn("only dates, an evidence ID or a generic heading", problems[0])

    def test_dates_id_and_generic_headings_are_empty_but_short_specific_passages_are_not(self):
        for empty in ("Mar 2022 – Present", "2023–2024", "2022", "job-01", f"{PV}:job-02", "Experience",
                      "Professional Experience", "SUMMARY", "Dates: August 2023–Present; full-time.", "Skills"):
            self.assertTrue(support.structurally_empty(empty), empty)
        for specific in ("B.S., Supply Chain Management", "Inventory Control Supervisor", "CSCP", "SQL",
                         "Power BI data-analyst learning path", "OSHA 30", JOB01):
            self.assertFalse(support.structurally_empty(specific), specific)

    def test_legitimate_short_passages_are_accepted(self):
        req = "Bachelor's degree in industrial engineering, supply chain, or a related field."
        w = world(req)
        out = recommend(w, [item(req, [("edu-01", "B.S., Supply Chain Management")])])
        self.assertTrue(out.ok, out.output)
        req2 = "2+ years of experience in inventory control."
        w2 = world(req2)  # a role title with its dates: duration and the kind of work
        out2 = recommend(w2, [item(req2, [("job-02", JOB02)])])
        self.assertTrue(out2.ok, out2.output)
        w3 = world(req2)  # dates alone: refused (time without what the candidate did)
        out3 = recommend(w3, [item(req2, [("job-02", "Aug 2019 – Feb 2022")])])
        self.assertFalse(out3.ok)
        self.assertIn("dates count only toward duration", json.dumps(out3.output))
        w4 = world(req2)  # a date-only passage beside a specific one is fine
        out4 = recommend(w4, [item(req2, [("job-02", "Aug 2019 – Feb 2022"),
                                          ("job-02", "Supervised a six-person inventory control team")])])
        self.assertTrue(out4.ok, out4.output)


class TestOutputCapacity(unittest.TestCase):
    def test_discovery_output_cap_fits_a_supported_recommendation_and_is_reserved_in_full(self):
        from pathlib import Path
        from aiapply.scout.agent import DISCOVERY_MAX_OUTPUT_TOKENS
        from aiapply.scout.budget import estimate_request
        saved = json.loads(Path("evals/assessment_support/results_2026-11-28.json").read_text(encoding="utf-8"))
        largest = max(r["output_chars_after"] for r in saved["growth"]["saved_recommendations"])
        needed = largest / 3.9 + 500  # measured characters per output token, plus reasoning
        self.assertGreaterEqual(DISCOVERY_MAX_OUTPUT_TOKENS, needed * 1.4)  # headroom
        req = {"model": "gpt-5.4-mini", "instructions": "x", "input": [{"role": "user", "content": "y"}], "tools": [],
               "max_output_tokens": DISCOVERY_MAX_OUTPUT_TOKENS}
        est = estimate_request(req)
        self.assertGreaterEqual(est.usd_upper, DISCOVERY_MAX_OUTPUT_TOKENS * 4.5 / 1e6)  # reserved before sending

    def test_discovery_requests_use_the_discovery_cap(self):
        import os
        import tempfile
        from pathlib import Path
        from unittest import mock
        from aiapply import workspace as ws
        from aiapply.history import HistoryStore
        from aiapply.samples import discovery_script
        from aiapply.scout.agent import DISCOVERY_MAX_OUTPUT_TOKENS
        from aiapply.scout.provider import ScriptedProvider
        cand = get_candidate("dana-whitcombe")
        prov = ScriptedProvider(discovery_script(cand))
        with mock.patch.dict(os.environ, {}, clear=False):
            ws.run_discovery(cand, prov, store=HistoryStore(":memory:", candidate=cand.candidate_id),
                             out_root=Path(tempfile.mkdtemp()))
        self.assertTrue(prov.requests)
        self.assertTrue(all(r["max_output_tokens"] == DISCOVERY_MAX_OUTPUT_TOKENS for r in prov.requests))


class TestSeededObservations(unittest.TestCase):
    def test_hooks_apply_before_seeded_observations(self):
        from aiapply.scout.agent import _new_session
        from aiapply.scout.budget import Budget
        from aiapply.scout.provider import ScriptedProvider
        seen = []
        from aiapply.additional_evidence import Snapshot
        hook = lambda pid, text="": seen.append(pid) or Snapshot([])  # noqa: E731
        scen = {"scenario_id": "t", "mode": "discovery", "configured_employers": [], "as_of": "2026-11-28",
                "seeded_observations": [{"tool": "get_candidate_evidence", "arguments": {"evidence_ids": []}}]}
        _new_session(scen, ScriptedProvider([]), "gpt-5.4-mini", "r", 3, 4000, Budget(limit_usd=0.01),
                     profile=REN, hooks={"additional_evidence": hook})
        self.assertTrue(seen)  # the seeded evidence call went through the same hook a live call would


class TestDevelopmentCases(unittest.TestCase):
    def test_saved_unsupported_cases_are_reminded_and_supported_contrasts_accepted(self):
        from evals.assessment_support.run_dev_cases import dev_cases
        r = dev_cases()["first_attempt"]
        self.assertEqual(r["unsupported_reminded"], r["unsupported_cases"])  # SCRIPTED submissions only
        self.assertEqual(r["unsupported_missed"], [])
        self.assertEqual(r["false_reminders"], ["con-04"])  # known: an "or" branch the Scout must quote


if __name__ == "__main__":
    unittest.main()
