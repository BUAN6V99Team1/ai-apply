"""INC-012: review validity versus review findings, and bounded correction of malformed judge output.

Judge outputs and Preparer choices are SCRIPTED. Validation, the correction request, review binding, the
release check, the judge-call limit, and the shared budget are REAL code. ``LIVE_INVALID`` is the exact judge output
recorded in the live retry of 2026-11-27 (run prep-20261127T003204Z-c6a024), used here as a fixture.
"""

from __future__ import annotations

import copy
import json
import tempfile
import unittest

from aiapply.judge import JUDGE_INSTRUCTIONS, validate_review
from aiapply.preparer.agent import INSTRUCTIONS as PREPARER_INSTRUCTIONS
from aiapply.scout.budget import Budget
from aiapply.judge import norm
from tests.preparer_fixtures import COMPACT_RESUME, PV
from tests.test_judge import PROFILE, J, call, docs, finding, judge_text, ready, world_with_judge

LIVE_INVALID = ('{"findings":[{"document":"resume","version":"resume-v1","location":"","excerpt":"","issue_type":'
                '"omitted_relevant_evidence","severity":"advisory","evidence_ref":"","source_quote":"","explanation":'
                '"The posting explicitly asks for fluency in English, but neither the résumé nor the cover letter '
                'provides any evidence of English fluency. Adding a truthful statement would better address a stated '
                'requirement."}],"summary":"The résumé and cover letter are well-supported overall. The only gap is '
                'that they do not address the posting’s English-fluency requirement."}')
PAIR = {"resume_version": "resume-v1", "cover_letter_version": "cover_letter-v1"}


def record_quote(eid: str) -> str:
    return norm(PROFILE.resolve(f"{PV}:{eid}").text)[10:90]


def omitted(eid="job-01", **over):
    f = {"document": "resume", "version": "resume-v1", "location": "", "excerpt": "",
         "issue_type": "omitted_relevant_evidence", "severity": "advisory", "evidence_ref": f"{PV}:{eid}",
         "source_quote": record_quote(eid), "explanation": "SCRIPTED: this record is relevant and unused."}
    f.update(over)
    return f


def not_evidenced(**over):
    f = {"document": "resume", "version": "resume-v1", "location": "", "excerpt": "",
         "issue_type": "requirement_not_evidenced", "severity": "advisory", "evidence_ref": "", "source_quote": "",
         "explanation": "SCRIPTED: no evidence record establishes this posting requirement."}
    f.update(over)
    return f


def payload(provider, i):
    return json.loads(provider.requests[i]["input"][0]["content"])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def world(self, *judge, max_reviews=3, resume=COMPACT_RESUME, budget=None):
        self.budget = budget or Budget(0.10)
        w, provider, events = world_with_judge(self.tmp.name, *[J(t) for t in judge], budget=self.budget)
        w.max_reviews = max_reviews
        ready(w, resume=resume)
        return w, provider, events

    def review(self, w):
        return call(w, "request_review", **PAIR)

    def queue(self, w):
        return call(w, "queue_for_review", **PAIR, note="n")


class TestValidityIsNotAFinding(Base):
    def test_live_output_is_invalid_and_recorded_unchanged(self):
        w, _, events = self.world(LIVE_INVALID)
        obs = self.review(w).output
        self.assertEqual((obs["status"], obs["valid"]), ("invalid", False))
        self.assertNotIn("advisory_findings", obs)  # never presented as accepted findings
        self.assertNotIn("blocking_findings", obs)
        self.assertIn("must cite the omitted record", obs["validation_errors"][0])
        self.assertIn("established nothing", obs["meaning"])
        self.assertIn("request_review of the same pair", obs["correction"])  # feedback reaches the Preparer
        ev = next(e for e in events if e.get("kind") == "review")
        self.assertEqual(ev["raw_output"], LIVE_INVALID)  # the original output is preserved byte for byte
        self.assertEqual((ev["findings"], len(ev["unaccepted_findings"])), ([], 1))
        self.assertIn("failed code validation", json.dumps(self.queue(w).output))

    def test_issue_type_citation_rules(self):
        def status(*f):
            return validate_review(judge_text(*f), {}, docs(), PROFILE, "r", require_coverage=False)[0]
        self.assertEqual(status(omitted()), "clear")
        self.assertEqual(status(omitted(source_quote="")), "invalid")  # must quote the omitted record
        self.assertEqual(status(omitted(source_quote="text that is not in the record")), "invalid")
        self.assertEqual(status(not_evidenced()), "clear")  # the corpus lacks it: valid, advisory
        self.assertEqual(status(not_evidenced(severity="blocking")), "invalid")
        self.assertEqual(status(not_evidenced(evidence_ref=f"{PV}:job-01")), "invalid")
        for text in ("requirement_not_evidenced", "copy the relevant text into \"source_quote\"", "correction_request"):
            self.assertIn(text, JUDGE_INSTRUCTIONS)
        self.assertNotIn("English", JUDGE_INSTRUCTIONS)
        self.assertNotIn("Flexport", JUDGE_INSTRUCTIONS)


class TestCorrection(Base):
    def test_correction_request_carries_previous_output_errors_and_same_sources(self):
        w, provider, events = self.world(LIVE_INVALID, judge_text(omitted()))
        self.review(w)
        obs = self.review(w).output
        first, second = payload(provider, 0), payload(provider, 1)
        corr = second.pop("correction_request")
        self.assertEqual(corr["previous_output"], LIVE_INVALID)
        self.assertEqual(corr["validation_errors"], w.reviews[0].problems)
        self.assertNotIn("correction_request", first)
        self.assertEqual(second, first)  # the same posting, evidence, and exact document passages
        self.assertEqual(provider.requests[1]["instructions"], JUDGE_INSTRUCTIONS)
        self.assertEqual((obs["status"], obs["correction_of"], obs["judge_calls_used"]), ("clear", "t-review-1", "2 of 3"))
        self.assertEqual(len(obs["advisory_findings"]), 1)  # the valid corrected advisory is kept
        self.assertEqual(next(e for e in events if e.get("review_id") == "t-review-2")["correction_of"], "t-review-1")
        self.assertEqual(self.queue(w).terminal, "queued")
        m = json.loads((w.out_dir / "package" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(m["independent_judge"]["advisory_findings"]), 1)
        self.assertEqual(self.budget.requests_sent, 2)  # the correction call is charged to the shared budget

    def test_corrected_review_with_a_blocking_finding_still_prevents_release(self):
        planted = copy.deepcopy(COMPACT_RESUME)
        planted["sections"][1]["entries"][0]["bullets"][0]["text"] = "Led a five-person cross-functional team on trailer dwell time."
        w, _, _ = self.world(LIVE_INVALID, judge_text(finding(excerpt="Led a five-person cross-functional team")),
                             resume=planted)
        self.review(w)
        self.assertEqual(self.review(w).output["status"], "blocked")
        self.assertIn("unresolved blocking findings", json.dumps(self.queue(w).output))

    def test_repeated_invalid_reviews_stop_at_three_calls_and_never_clear(self):
        w, provider, _ = self.world(LIVE_INVALID, LIVE_INVALID, "not json at all")
        self.assertIsNone(self.review(w).stop)
        self.assertIsNone(self.review(w).stop)
        third = self.review(w)
        self.assertEqual(third.stop, "review_limit_reached")
        self.assertIn("no valid review covers these drafts", third.output["error"])
        self.assertEqual(len(provider.requests), 3)
        self.assertEqual([r.status for r in w.reviews], ["invalid"] * 3)
        self.assertIn("failed code validation", json.dumps(self.queue(w).output))
        fourth = self.review(w)
        self.assertEqual((fourth.ok, fourth.stop, len(provider.requests)), (False, "review_limit_reached", 3))

    def test_a_correction_applies_only_to_the_same_exact_pair(self):
        w, provider, _ = self.world(LIVE_INVALID, judge_text())
        self.review(w)
        edited = copy.deepcopy(COMPACT_RESUME)
        edited["summary"]["text"] = edited["summary"]["text"].rstrip(".") + " in fast-paced operations."
        call(w, "save_resume_draft", **edited)
        call(w, "render_draft", version="resume-v2")
        obs = call(w, "request_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1").output
        self.assertNotIn("correction_request", payload(provider, 1))  # a changed pair gets a fresh review
        self.assertEqual(obs["reviewed"]["resume_version"], "resume-v2")
        self.assertEqual(obs["reviewed"]["profile_version"], PROFILE.version)
        self.assertIn("failed code validation", json.dumps(self.queue(w).output))  # the clear one covers v2 only


class TestRenderedLetter(Base):
    def test_letter_names_the_role_without_the_internal_posting_id(self):
        from pypdf import PdfReader
        w, _, _ = self.world()
        pdf = next(w.out_dir.rglob("cover_letter-v1.pdf"))
        text = PdfReader(str(pdf)).pages[0].extract_text()
        self.assertIn("Re: ", text)
        self.assertNotIn("(posting ", text)
        self.assertNotIn("jp-2026-0388", text)


class TestEligibilityStaysWithEvidence(Base):
    def test_preparer_instructions_separate_wording_from_evidence(self):
        for text in ("What the documents say is different from what the evidence shows",
                     "An invalid review", "An ordinary skill or experience gap is not a reason to return",
                     "never claim the missing qualification"):
            self.assertIn(text, PREPARER_INSTRUCTIONS)

    def test_a_truly_undocumented_mandatory_qualification_can_be_returned(self):
        # Contrast: the corpus genuinely lacks a mandatory requirement. A valid review says so (advisory, no claim),
        # and returning the job to the Scout with the evidence it checked is accepted.
        w, _, _ = self.world(judge_text(not_evidenced(explanation="SCRIPTED: the posting requires a licence that no "
                                                                  "evidence record establishes.")))
        obs = self.review(w).output
        self.assertEqual((obs["status"], obs["advisory_findings"][0]["issue_type"]), ("clear", "requirement_not_evidenced"))
        res = call(w, "return_to_scout", reason="SCRIPTED: mandatory licence not established by any record",
                   gap_requirement="SCRIPTED licence (required)", evidence_refs=[f"{PV}:job-01"])
        self.assertEqual(res.terminal, "returned_to_scout")


if __name__ == "__main__":
    unittest.main()
