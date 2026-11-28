"""Closeout checks for the review contract and the isolated-experiment authorization (offline; no model, no key).

* A passage with several claims: "supported" must cover every material claim. Software can require complete
  coverage and validate references, but it cannot tell whether a "supported" verdict is semantically right.
* The review's output cap grows with the passage count, is reserved in full, and a response that stops at the cap
  is an invalid (incomplete) review, never accepted in part.
* An operator-authorized experiment journey may spend while the app's paid switch stays off; nothing else may.
"""

import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aiapply.accounts import AppStore
from aiapply.agentcore import StepCounter
from aiapply.evidence import load_profile
from aiapply.judge import (JUDGE_INSTRUCTIONS, REVIEW_REASONING_ALLOWANCE, build_request, make_reviewer, passages,
                           review_output_cap, validate_review)
from aiapply.ledger import Ledger, make_budget
from aiapply.postings import load_posting
from aiapply.scout.budget import Budget, cost_from_usage, estimate_request
from tests.preparer_fixtures import COMPACT_RESUME, ONE_PAGE_LETTER, PV

PROFILE = load_profile()
POSTING = load_posting("jp-2026-0388")


def docs(resume=COMPACT_RESUME, letter=ONE_PAGE_LETTER):
    return {"resume": {"version": "resume-v1", "passages": passages("resume", resume)},
            "cover_letter": {"version": "cover_letter-v1", "passages": passages("cover_letter", letter)}}


def all_supported(d, ref=f"{PV}:job-01"):
    return [{"document": k, "location": p["location"], "verdict": "supported", "refs": [ref]}
            for k, v in d.items() for p in v["passages"]]


class TestSeveralClaimsInOnePassage(unittest.TestCase):
    MIXED = {"summary": {"text": "Operations analyst.", "evidence_refs": [f"{PV}:job-01"]}, "sections": []}
    LETTER = {"paragraphs": [{"text": "At Northgate I built three Power BI dashboards for shift supervisors and led the "
                                      "five-person cross-dock dwell-time study.",
                              "evidence_refs": [f"{PV}:job-01", f"{PV}:proj-01"]}]}

    def test_the_instructions_require_every_material_claim(self):
        self.assertIn("every material factual claim in the passage", JUDGE_INSTRUCTIONS)
        self.assertIn("One supported clause does not make a passage supported", JUDGE_INSTRUCTIONS)

    def test_a_finding_on_the_unsupported_span_blocks_and_coverage_marks_the_passage(self):
        d = docs(self.MIXED, self.LETTER)
        cov = [{"document": "resume", "location": "summary", "verdict": "supported", "refs": [f"{PV}:job-01"]},
               {"document": "cover_letter", "location": "paragraphs[0]", "verdict": "finding",
                "refs": [f"{PV}:job-01", f"{PV}:proj-01"]}]
        f = {"document": "cover_letter", "version": "cover_letter-v1", "location": "paragraphs[0]",
             "excerpt": "led the five-person cross-dock dwell-time study", "issue_type": "inflated_responsibility",
             "dimension": "responsibility", "severity": "blocking", "evidence_ref": f"{PV}:proj-01",
             "source_quote": "led by the inbound operations manager", "explanation": "SCRIPTED."}
        raw = json.dumps({"coverage": cov, "findings": [f], "summary": "s"})
        self.assertEqual(validate_review(raw, {}, d, PROFILE, "r")[:3:2], ("blocked", []))

    def test_software_cannot_tell_that_a_supported_verdict_missed_one_claim(self):
        d = docs(self.MIXED, self.LETTER)
        raw = json.dumps({"coverage": all_supported(d), "findings": [], "summary": "s"})
        self.assertEqual(validate_review(raw, {}, d, PROFILE, "r")[0], "clear")  # coverage complete; meaning unchecked


class TestOutputCapAndIncompleteOutput(unittest.TestCase):
    def test_the_cap_fits_complete_coverage_with_a_reasoning_allowance_and_is_reserved(self):
        for d in (docs(), self._many(33), self._many(60)):
            n = sum(len(v["passages"]) for v in d.values())
            cap = review_output_cap(n)
            full = json.dumps({"coverage": all_supported(d), "findings": [], "summary": "No findings."})
            approx_tokens = len(full.encode("utf-8")) / 3  # conservative for JSON (about 3-4 bytes per token)
            self.assertLessEqual(approx_tokens + 300, cap - REVIEW_REASONING_ALLOWANCE, n)
            req = build_request("gpt-5.4-mini", POSTING, PROFILE, d, cap)
            est = estimate_request(req)
            self.assertEqual(est.output_tokens_upper, cap)  # reasoning counts toward max_output_tokens; all reserved
            self.assertGreaterEqual(est.usd_upper, cap * 4.50 / 1_000_000)

    @staticmethod
    def _many(n):
        letter = {"paragraphs": [{"text": f"Paragraph {i} about SQL reporting.", "evidence_refs": [f"{PV}:job-01"]}
                                 for i in range(n - 1)]}
        return docs({"summary": {"text": "Operations analyst.", "evidence_refs": [f"{PV}:job-01"]}, "sections": []}, letter)

    def test_a_response_stopped_at_the_cap_is_an_invalid_review_kept_whole(self):
        d_resume, d_letter = COMPACT_RESUME, ONE_PAGE_LETTER
        partial = json.dumps({"coverage": all_supported(docs()), "findings": [], "summary": "No findings."})

        class Truncating:
            mode = "live"
            legacy_judge_fixture = False

            def create(self, request):
                self.cap = request["max_output_tokens"]
                return SimpleNamespace(id="resp-test", model="gpt-5.4-mini-2026-03-17", output_text=partial,
                                       status="incomplete", incomplete_details=SimpleNamespace(reason="max_output_tokens"),
                                       usage=SimpleNamespace(input_tokens=6000, output_tokens=self.cap,
                                                             input_tokens_details=SimpleNamespace(cached_tokens=0),
                                                             output_tokens_details=SimpleNamespace(reasoning_tokens=100)))
        events: list = []
        provider = Truncating()
        review = make_reviewer(provider=provider, budget=Budget(0.10), steps=StepCounter(5), events=events,
                               profile=PROFILE, posting=POSTING, model="gpt-5.4-mini", session="t")
        draft = lambda v, c: SimpleNamespace(version=v, content=c, content_hash="h")  # noqa: E731
        out = review(draft("resume-v1", d_resume), draft("cover_letter-v1", d_letter))
        self.assertEqual(out.review.status, "invalid")  # complete-looking JSON is still not accepted
        self.assertIn("incomplete output", out.review.problems[0])
        ev = events[-1]
        self.assertEqual((ev["status"], ev["output_cap"], ev["raw_output"]), ("invalid", provider.cap, partial))
        self.assertEqual(ev["cost"]["status"], "known")  # the call was billed and is charged


class TestExperimentAuthorization(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-exp-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.acct = self.app.add_account("alice", "correct horse battery 1", "Alice")
        self.app.update_account("alice", allowance_usd=1.0)
        self.app.set_setting("paid_enabled", False)
        self.ledger = Ledger(self.app)

    def test_only_the_authorized_experiment_spends_while_paid_execution_is_off(self):
        search = self.ledger.open_journey(self.acct.account_id, "p", "search")
        row, why = self.ledger.reserve(self.acct.account_id, search, "r", "discovery", 0.01, phase_cap=None, model="gpt-5.4-mini")
        self.assertIsNone(row)
        self.assertIn("switched off", why)
        exp = self.ledger.authorize_experiment(self.acct.account_id, "p", cap_usd=0.30, models=["gpt-5.4-mini", "gpt-5.6-luna"],
                                               purpose="judge dev comparison", authorized_by="test")
        self.assertFalse(self.app.paid_enabled())  # the app's switch is unchanged
        row, why = self.ledger.reserve(self.acct.account_id, exp, "r", "judge_experiment", 0.05, phase_cap=None,
                                       model="gpt-5.6-luna")
        self.assertIsNotNone(row, why)
        again, why = self.ledger.reserve(self.acct.account_id, search, "r", "discovery", 0.01, phase_cap=None, model="gpt-5.4-mini")
        self.assertIsNone(again)  # app journeys stay blocked while an experiment is authorized
        other, why = self.ledger.reserve(self.acct.account_id, exp, "r", "judge_experiment", 0.01, phase_cap=None, model="gpt-5.4")
        self.assertIn("does not cover model", why)
        over, why = self.ledger.reserve(self.acct.account_id, exp, "r", "judge_experiment", 0.26, phase_cap=None,
                                        model="gpt-5.4-mini")
        self.assertIsNone(over)  # 0.05 reserved + 0.26 > the 0.30 experiment cap
        self.assertIn("journey balance", why)

    def test_revoking_an_experiment_refuses_further_requests_and_keeps_records(self):
        exp = self.ledger.authorize_experiment(self.acct.account_id, "p", cap_usd=0.10, models=["gpt-5.4-mini"],
                                               purpose="fixed-case test", authorized_by="op")
        row, _ = self.ledger.reserve(self.acct.account_id, exp, "r", "discovery", 0.01, phase_cap=None,
                                     model="gpt-5.4-mini")
        with self.assertRaises(RuntimeError):  # never revoked underneath an unresolved request
            self.ledger.revoke_experiment(exp, revoked_by="op", reason="done")
        self.ledger.settle(row, "known", 0.004)
        a = self.ledger.revoke_experiment(exp, revoked_by="op", reason="done")
        self.assertEqual((a["revoked_by"], a["revoke_reason"]), ("op", "done"))
        row2, why = self.ledger.reserve(self.acct.account_id, exp, "r", "discovery", 0.001, phase_cap=None,
                                        model="gpt-5.4-mini")
        self.assertIsNone(row2)
        self.assertIn("revoked", why)
        self.assertEqual(self.ledger.journey_summary(exp)["phases"][0]["charged_usd"], 0.004)  # charges unchanged

    def test_expiry_and_account_allowance_still_apply(self):
        exp = self.ledger.authorize_experiment(self.acct.account_id, "p", cap_usd=0.30, models=["gpt-5.4-mini"],
                                               purpose="x", authorized_by="test")
        self.app.update_account("alice", allowance_usd=0.02)
        row, why = self.ledger.reserve(self.acct.account_id, exp, "r", "judge_experiment", 0.05, phase_cap=None,
                                       model="gpt-5.4-mini")
        self.assertIsNone(row)
        self.assertIn("account balance", why)
        b = make_budget(self.ledger, account_id=self.acct.account_id, journey_id=exp, run_id="r", phase="judge_experiment",
                        phase_cap=None, mode="live", model="gpt-5.4-mini")
        self.assertAlmostEqual(b.limit_usd, 0.02)  # the narrowest balance sizes the run
        c = sqlite3.connect(self.root / "app.sqlite3")
        c.execute("UPDATE experiment_authorizations SET expires_at='2000-01-01T00:00:00+00:00'")
        c.commit()
        c.close()
        self.app.update_account("alice", allowance_usd=1.0)
        row, why = self.ledger.reserve(self.acct.account_id, exp, "r", "judge_experiment", 0.01, phase_cap=None,
                                       model="gpt-5.4-mini")
        self.assertIn("expired", why)

    def test_bounds_on_the_authorization_itself(self):
        with self.assertRaises(ValueError):
            self.ledger.authorize_experiment(self.acct.account_id, "p", cap_usd=0.60, models=["gpt-5.4-mini"],
                                             purpose="x", authorized_by="t")
        from aiapply.scout.budget import BudgetError
        with self.assertRaises(BudgetError):  # only models with verified pricing
            self.ledger.authorize_experiment(self.acct.account_id, "p", cap_usd=0.10, models=["gpt-9"],
                                             purpose="x", authorized_by="t")


class TestVerifiedLunaPricing(unittest.TestCase):
    def test_cache_writes_are_charged_conservatively_and_reserved_at_the_12h_write_rate(self):
        u = SimpleNamespace(input_tokens=2000, output_tokens=1000, input_tokens_details=SimpleNamespace(cached_tokens=1000))
        self.assertAlmostEqual(cost_from_usage("gpt-5.6-luna", u), (1000 * 0.25 + 1000 * 0.02 + 1000 * 1.20) / 1e6)
        self.assertAlmostEqual(cost_from_usage("gpt-5.4-mini", u), (1000 * 0.75 + 1000 * 0.075 + 1000 * 4.50) / 1e6)
        req = {"model": "gpt-5.6-luna", "input": [{"role": "user", "content": "x" * 1000}], "max_output_tokens": 100}
        est = estimate_request(req)
        self.assertAlmostEqual(est.usd_upper, (est.input_tokens_upper * 0.50 + 100 * 1.20) / 1e6)


if __name__ == "__main__":
    unittest.main()


class TestDocumentLevelFindingsNameNoPassage(unittest.TestCase):
    def test_a_location_on_a_document_level_finding_is_named_as_such(self):
        d = docs()
        f = {"document": "resume", "version": "resume-v1", "location": "summary", "excerpt": "",
             "issue_type": "omitted_relevant_evidence", "dimension": "credential", "severity": "advisory",
             "evidence_ref": f"{PV}:edu-01", "source_quote": "Lakeshore State University; completed May 2021",
             "explanation": "SCRIPTED."}
        raw = json.dumps({"coverage": all_supported(d), "findings": [f], "summary": "s"})
        status, _, problems, _ = validate_review(raw, {}, d, PROFILE, "r")
        self.assertEqual(status, "invalid")  # the contract says empty: still enforced, now with a clear message
        self.assertEqual(len(problems), 1)
        self.assertIn("leave excerpt and location empty", problems[0])
        f["location"] = ""
        self.assertEqual(validate_review(json.dumps({"coverage": all_supported(d), "findings": [f], "summary": "s"}),
                                         {}, d, PROFILE, "r")[0], "clear")
