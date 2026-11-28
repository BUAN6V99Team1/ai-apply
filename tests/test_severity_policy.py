"""Judge severity rules, introduced in policy severity-2026-11-28 and kept in material-2026-11-28 (offline; no model).

An unsupported claim, overstated responsibility, or contradiction about the candidate always blocks release; a
preferred or optional qualification never excuses one. Paraphrases, stylistic suggestions and truthful
understatement are not blocking, and evidence the documents leave out is not an unsupported claim. A review that
reports an always-blocking finding as advisory is rejected by validation (never rewritten), and the existing bounded
correction path applies.

The saved gpt-5.4-mini output from the 2026-11-28 development comparison (dev-01) is replayed here as an OFFLINE
POLICY CHECK. That comparison's recorded scores (3/4 and 1/4, under the policy at the time) are unchanged; this is not
a new model evaluation and not an accuracy result.
"""

import json
import unittest

from aiapply.agentcore import StepCounter
from aiapply.evidence import REPO_ROOT, load_profile
from aiapply.judge import (ALWAYS_BLOCKING, JUDGE_INSTRUCTIONS, JUDGE_POLICY_VERSION, INSTRUCTIONS_SHA, make_reviewer,
                           passages, validate_review)
from aiapply.postings import Posting
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider

PROFILE = load_profile()
PV = PROFILE.version
EXP = REPO_ROOT / "evidence/experiments/judge-dev-20261128/result.json"
CASES = {c["id"]: c for c in json.loads((REPO_ROOT / "evals/judge_dev_comparison/cases.json").read_text(encoding="utf-8"))["cases"]}
POST = json.loads((REPO_ROOT / "evals/judge_dev_comparison/cases.json").read_text(encoding="utf-8"))["posting"]
POSTING = Posting(POST["posting_id"], POST["title"], POST["employer"], POST["location"], "", "", "saved", POST["text"])


def case_docs(cid):
    return {k: {"version": v["version"], "passages": passages(k, v["content"])} for k, v in CASES[cid]["documents"].items()}


def saved_output(model, cid):
    r = json.loads(EXP.read_text(encoding="utf-8"))
    return next(e for e in r["requests"] if e["model"] == model and e["case"] == cid)


SMALL = {"resume": {"version": "resume-v1", "passages": passages("resume", {
             "summary": {"text": "Operations analyst whose three Power BI dashboards are used by shift supervisors in "
                                 "daily start-up meetings.", "evidence_refs": [f"{PV}:job-01"]}, "sections": []})},
         "cover_letter": {"version": "cover_letter-v1", "passages": passages("cover_letter", {"paragraphs": [
             {"text": "At Tidewater I reconciled carrier invoices and maintained a weekly KPI report.",
              "evidence_refs": [f"{PV}:job-02"]}]})}}


def review(findings, letter_verdict="finding", summary_verdict="supported"):
    cov = [{"document": "resume", "location": "summary", "verdict": summary_verdict, "refs": [f"{PV}:job-01"]},
           {"document": "cover_letter", "location": "paragraphs[0]", "verdict": letter_verdict, "refs": [f"{PV}:job-02"]}]
    return json.dumps({"coverage": cov, "findings": findings, "summary": "SCRIPTED"})


def finding(issue, severity, excerpt="maintained a weekly KPI report", dimension="other", ref="", quote=""):
    return {"document": "cover_letter", "version": "cover_letter-v1", "location": "paragraphs[0]", "excerpt": excerpt,
            "issue_type": issue, "dimension": dimension, "severity": severity, "evidence_ref": ref,
            "source_quote": quote, "explanation": "SCRIPTED."}


class TestSavedOutputOfflinePolicyCheck(unittest.TestCase):
    def test_the_saved_mini_review_is_now_rejected_not_rewritten(self):
        e = saved_output("gpt-5.4-mini", "dev-01")
        self.assertEqual(e["score"]["status"], "clear")  # as recorded under the policy at the time
        status, findings, problems, _ = validate_review(e["raw_output"], {}, case_docs("dev-01"), PROFILE, "offline-check")
        self.assertEqual(status, "invalid")
        cf = next(f for f in findings if f["excerpt"] == "client-facing communication")
        self.assertEqual((cf["issue_type"], cf["severity"]), ("unsupported_claim", "advisory"))  # kept exactly as returned
        self.assertTrue(any("unsupported_claim must be blocking" in p and JUDGE_POLICY_VERSION in p for p in problems))

    def test_the_recorded_development_scores_are_unchanged(self):
        r = json.loads(EXP.read_text(encoding="utf-8"))
        agree = {m: sum(e["score"]["agreement"] for e in r["requests"] if e["model"] == m)
                 for m in ("gpt-5.4-mini", "gpt-5.6-luna")}
        self.assertEqual(agree, {"gpt-5.4-mini": 3, "gpt-5.6-luna": 1})
        self.assertEqual(r["judge_instructions_sha256"], "762edeffc3eeab20")  # the policy used at the time
        self.assertNotEqual(INSTRUCTIONS_SHA, "762edeffc3eeab20")  # the revised policy is a different version


class TestPolicyContrasts(unittest.TestCase):
    def test_the_instructions_state_the_policy(self):
        self.assertIn("are ALWAYS blocking", JUDGE_INSTRUCTIONS)
        self.assertIn("never makes an unsupported claim about the candidate acceptable", JUDGE_INSTRUCTIONS)
        self.assertIn("Missing evidence in the documents is not the same as making an unsupported claim", JUDGE_INSTRUCTIONS)
        self.assertEqual(set(ALWAYS_BLOCKING), {"unsupported_claim", "inflated_responsibility", "contradiction",
                                                "unsupported_employer_claim"})  # material-2026-11-28 adds the last

    def status(self, raw):
        return validate_review(raw, {}, SMALL, PROFILE, "r")[:3:2]

    def test_supported_paraphrase_is_clear(self):
        self.assertEqual(self.status(review([], letter_verdict="supported")), ("clear", []))

    def test_stylistic_suggestion_is_advisory(self):
        self.assertEqual(self.status(review([finding("wording_suggestion", "advisory")])), ("clear", []))
        s, p = self.status(review([finding("wording_suggestion", "blocking")]))
        self.assertEqual(s, "invalid")
        self.assertIn("wording_suggestion is advisory only", p[0])

    def test_truthful_understatement_is_advisory(self):
        f = finding("missing_qualifier", "advisory", excerpt="maintained a weekly KPI report", dimension="scope",
                    ref=f"{PV}:job-02", quote="Maintained the weekly on-time delivery KPI report for six regional lanes")
        self.assertEqual(self.status(review([f])), ("clear", []))

    def test_omitted_evidence_is_not_an_unsupported_claim(self):
        f = {"document": "resume", "version": "resume-v1", "location": "", "excerpt": "",
             "issue_type": "omitted_relevant_evidence", "dimension": "credential", "severity": "advisory",
             "evidence_ref": f"{PV}:edu-01", "source_quote": "Lakeshore State University; completed May 2021",
             "explanation": "SCRIPTED."}
        self.assertEqual(self.status(review([f], letter_verdict="supported")), ("clear", []))

    def test_every_always_blocking_type_blocks_and_is_rejected_when_advisory(self):
        for issue in ALWAYS_BLOCKING:
            f = finding(issue, "blocking", ref=f"{PV}:job-02",
                        quote="Maintained the weekly on-time delivery KPI report for six regional lanes")
            self.assertEqual(self.status(review([f]))[0], "blocked", issue)
            f["severity"] = "advisory"
            s, p = self.status(review([f]))
            self.assertEqual(s, "invalid", issue)
            self.assertIn(f"{issue} must be blocking", " ".join(p))


class TestBoundedRecovery(unittest.TestCase):
    def test_the_rejection_feeds_the_existing_correction_path_and_counts_as_a_call(self):
        bad = review([finding("unsupported_claim", "advisory", dimension="audience")])
        good = review([finding("unsupported_claim", "blocking", dimension="audience")])
        provider = ScriptedProvider([{"agent": "judge", "text": bad}, {"agent": "judge", "text": good}])
        events: list = []
        rev = make_reviewer(provider=provider, budget=Budget(0.10), steps=StepCounter(10), events=events,
                            profile=PROFILE, posting=POSTING, model="gpt-5.4-mini", session="t")
        draft = lambda v, c: type("D", (), {"version": v, "content": c, "content_hash": "h"})()  # noqa: E731
        resume = {"summary": {"text": SMALL["resume"]["passages"][0]["text"], "evidence_refs": [f"{PV}:job-01"]},
                  "sections": []}
        letter = {"paragraphs": [{"text": SMALL["cover_letter"]["passages"][0]["text"], "evidence_refs": [f"{PV}:job-02"]}]}
        first = rev(draft("resume-v1", resume), draft("cover_letter-v1", letter)).review
        self.assertEqual(first.status, "invalid")
        self.assertEqual(events[-1]["unaccepted_findings"][0]["severity"], "advisory")  # kept as returned
        self.assertEqual(events[-1]["review_policy"], JUDGE_POLICY_VERSION)
        second = rev(draft("resume-v1", resume), draft("cover_letter-v1", letter), correction_of=first).review
        self.assertEqual((second.status, second.correction_of, second.review_id), ("blocked", first.review_id, "t-review-2"))
        sent = json.loads(provider.requests[1]["input"][0]["content"])["correction_request"]
        self.assertIn("unsupported_claim must be blocking", " ".join(sent["validation_errors"]))


if __name__ == "__main__":
    unittest.main()
