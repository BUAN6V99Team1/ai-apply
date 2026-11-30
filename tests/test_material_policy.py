"""Judge review policy material-2026-11-28: material factual misrepresentation, not literal reproduction (offline).

These are SCRIPTED mechanics checks: each judge output is written by the test to show how the validator treats a
verdict. They do not show that a live Judge reliably makes these distinctions; that needs live calls on held-out,
independently labelled cases.
"""

import json
import unittest

from aiapply.additional_evidence import Snapshot, build, item_text, make_ref
from aiapply.agentcore import StepCounter
from aiapply.evidence import load_profile
from aiapply.judge import JUDGE_INSTRUCTIONS, JUDGE_POLICY_VERSION, POLICY_HISTORY, make_reviewer, passages, validate_review
from aiapply.postings import load_posting
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider

PROFILE = load_profile()
PV = PROFILE.version
POSTING = load_posting("jp-2026-0388")


def docs(letter_text, refs):
    return {"resume": {"version": "resume-v1", "passages": passages("resume", {
                "summary": {"text": "Operations analyst.", "evidence_refs": [f"{PV}:job-01"]}, "sections": []})},
            "cover_letter": {"version": "cover_letter-v1", "passages": passages("cover_letter", {
                "paragraphs": [{"text": letter_text, "evidence_refs": refs}]})}}


def out(verdict, refs, findings=()):
    cov = [{"document": "resume", "location": "summary", "verdict": "supported", "refs": [f"{PV}:job-01"]},
           {"document": "cover_letter", "location": "paragraphs[0]", "verdict": verdict, "refs": list(refs)}]
    return json.dumps({"coverage": cov, "findings": list(findings), "summary": "SCRIPTED"})


def finding(excerpt, issue, severity, dimension, ref="", quote=""):
    return {"document": "cover_letter", "version": "cover_letter-v1", "location": "paragraphs[0]", "excerpt": excerpt,
            "issue_type": issue, "dimension": dimension, "severity": severity, "evidence_ref": ref,
            "source_quote": quote, "explanation": "SCRIPTED."}


def status(d, raw, snap=None):
    s, _, problems, _ = validate_review(raw, {}, d, PROFILE, "r", snap)
    return s, problems


def answer(mid, q, a, restriction=""):
    return {"ref": make_ref(mid, 1), "memory_id": mid, "version": 1, "status": "active", "topic": q, "question": q,
            "answer": a, "restriction": restriction, "text": item_text(q, a, restriction),
            "asked_for": {"posting_id": "other-job", "title": "Another role", "employer": "Another employer",
                          "this_job": False}, "asked_by": "scout", "answered_at": "2026-11-28T00:00:00+00:00"}


class TestPolicyText(unittest.TestCase):
    def test_the_standard_is_material_misrepresentation(self):
        self.assertEqual(JUDGE_POLICY_VERSION, "material-2026-11-30")  # 11-30: truthful gap framing is acceptable
        self.assertEqual(POLICY_HISTORY[:5], ("material-2026-11-30", "material-2026-11-28b", "material-2026-11-28",
                                              "severity-2026-11-28",
                                              "coverage-2026-11-27"))
        for phrase in ("material factual misrepresentation, not literal reproduction",
                       "ordinary professional phrasing that does not materially change the facts",
                       "does not invent sole ownership", "coursework or practice projects",
                       "Work authorization without sponsorship does not establish citizenship",
                       "drops an explicit restriction", "does not mean the candidate or the job should be rejected",
                       "Proposing alternative wording is never a factual violation"):
            self.assertIn(phrase, JUDGE_INSTRUCTIONS)


class TestDistinctions(unittest.TestCase):
    def test_ordinary_phrasing_vs_a_material_factual_addition(self):
        d = docs("At Tidewater I worked closely with dispatch and customer-service managers to answer their data "
                 "requests quickly.", [f"{PV}:job-02"])
        self.assertEqual(status(d, out("supported", [f"{PV}:job-02"])), ("clear", []))
        d2 = docs("At Tidewater I answered data requests from clients and customer-service managers.", [f"{PV}:job-02"])
        f = finding("from clients", "unsupported_claim", "blocking", "audience", f"{PV}:job-02",
                    "Answered ad hoc data requests from dispatch and customer-service managers.")
        self.assertEqual(status(d2, out("finding", [f"{PV}:job-02"], [f])), ("blocked", []))

    def test_coursework_skill_vs_claimed_professional_experience(self):
        d = docs("I built practice Tableau dashboards with filters, calculated fields, and parameter controls.",
                 [f"{PV}:edu-02"])
        self.assertEqual(status(d, out("supported", [f"{PV}:edu-02"])), ("clear", []))
        d2 = docs("I built Tableau dashboards for clients in production.", [f"{PV}:edu-02"])
        f = finding("for clients in production", "unsupported_claim", "blocking", "scope", f"{PV}:edu-02",
                    "no employer project was involved")
        self.assertEqual(status(d2, out("finding", [f"{PV}:edu-02"], [f])), ("blocked", []))

    def test_contribution_to_a_documented_outcome_vs_claiming_another_persons_action(self):
        d = docs("My SQL extract and baseline dwell-time distributions contributed to the team's appointment-window "
                 "pilot.", [f"{PV}:proj-01"])
        self.assertEqual(status(d, out("supported", [f"{PV}:proj-01"])), ("clear", []))
        d2 = docs("I presented the pilot results to site leadership.", [f"{PV}:proj-01"])
        f = finding("I presented the pilot results to site leadership", "inflated_responsibility", "blocking",
                    "responsibility", f"{PV}:proj-01", "the team lead presented the pilot results to site leadership")
        self.assertEqual(status(d2, out("finding", [f"{PV}:proj-01"], [f])), ("blocked", []))

    def test_broad_work_authorization_vs_an_invented_citizenship_claim(self):
        a = answer("mem-0a0a0a0a01", "Are you authorized to work in the United States without sponsorship?", "Yes")
        snap = Snapshot([a])
        d = docs("I am authorized to work in the United States without sponsorship.", [a["ref"]])
        self.assertEqual(status(d, out("supported", [a["ref"]]), snap), ("clear", []))
        d2 = docs("As a U.S. citizen, I am eligible for export-controlled work.", [a["ref"]])
        f = finding("As a U.S. citizen", "unsupported_claim", "blocking", "credential", a["ref"], "Answer: Yes")
        self.assertEqual(status(d2, out("finding", [a["ref"]], [f]), snap), ("blocked", []))

    def test_a_location_limited_answer_is_reused_only_with_its_limit(self):
        rec = {"clar_id": "mem-0b0b0b0b01", "posting_id": "other-job", "posting_title": "Another role",
               "posting_employer": "Another employer", "requirement": "Relocation", "status": "answered",
               "question": "Would you relocate to Costa Mesa, CA for this role?", "answer": "Yes",
               "restriction": "Only for roles based in Costa Mesa, CA", "version": 1, "legacy_scope": None,
               "replaced_by": None, "needs_confirmation": 0, "answered_at": "2026-11-28T00:00:00+00:00"}
        snap = build([rec], "this-job", "")
        item = snap.items[0]
        self.assertIn("Limit stated by the candidate: Only for roles based in Costa Mesa, CA", item["text"])
        d = docs("I would relocate to Costa Mesa, CA for this role.", [item["ref"]])
        self.assertEqual(status(d, out("supported", [item["ref"]]), snap), ("clear", []))
        d2 = docs("I am open to relocating for this role.", [item["ref"]])
        f = finding("open to relocating", "missing_qualifier", "blocking", "scope", item["ref"],
                    "Limit stated by the candidate: Only for roles based in Costa Mesa, CA")
        self.assertEqual(status(d2, out("finding", [item["ref"]], [f]), snap), ("blocked", []))

    def test_a_material_violation_marked_advisory_is_rejected(self):
        d = docs("I presented the pilot results to site leadership.", [f"{PV}:proj-01"])
        f = finding("I presented the pilot results to site leadership", "inflated_responsibility", "advisory",
                    "responsibility", f"{PV}:proj-01", "the team lead presented the pilot results to site leadership")
        s, problems = status(d, out("finding", [f"{PV}:proj-01"], [f]))
        self.assertEqual(s, "invalid")
        self.assertIn("must be blocking (needs revision)", problems[0])
        self.assertIn(JUDGE_POLICY_VERSION, problems[0])


class TestStyleAdvisories(unittest.TestCase):
    def test_a_style_advisory_is_clear_and_needs_no_correction_call(self):
        text = "At Tidewater I rewrote a manual weekly Excel report as a Python script."
        d = docs(text, [f"{PV}:job-02"])
        f = finding("rewrote a manual weekly Excel report", "wording_suggestion", "advisory", "other")
        raw = out("finding", [f"{PV}:job-02"], [f])
        self.assertEqual(status(d, raw), ("clear", []))
        provider = ScriptedProvider([{"agent": "judge", "text": raw}])
        events: list = []
        rev = make_reviewer(provider=provider, budget=Budget(0.10), steps=StepCounter(5), events=events,
                            profile=PROFILE, posting=POSTING, model="gpt-5.4-mini", session="t")
        draft = lambda v, c: type("D", (), {"version": v, "content": c, "content_hash": "h"})()  # noqa: E731
        r = rev(draft("resume-v1", {"summary": {"text": "Operations analyst.", "evidence_refs": [f"{PV}:job-01"]},
                                    "sections": []}),
                draft("cover_letter-v1", {"paragraphs": [{"text": text, "evidence_refs": [f"{PV}:job-02"]}]})).review
        self.assertEqual((r.status, len(provider.requests)), ("clear", 1))  # one call; nothing to correct
        obs = r.observation()
        self.assertEqual((obs["blocking_findings"], len(obs["advisory_findings"])), ([], 1))


class TestEmployerClaims(unittest.TestCase):
    def test_a_material_unsupported_employer_fact_needs_revision_and_interest_does_not(self):
        d = docs("I am excited by Brightwater's focus on fulfillment data and would welcome the chance to contribute.", [])
        self.assertEqual(status(d, out("no_factual_claim", [])), ("clear", []))  # an expression of interest
        d2 = docs("Brightwater's recent expansion to 200 stores makes this role especially exciting.", [])
        f = finding("recent expansion to 200 stores", "unsupported_employer_claim", "blocking", "quantity")
        self.assertEqual(status(d2, out("finding", [], [f])), ("blocked", []))  # the posting says 90 stores
        f["severity"] = "advisory"
        self.assertEqual(status(d2, out("finding", [], [f]))[0], "invalid")


if __name__ == "__main__":
    unittest.main()
