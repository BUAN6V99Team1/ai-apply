"""INC-022 (2026-12-02): evidence references in Judge findings, the comparison's quotation and A/B checks, and what the
Memory page says about each saved answer.

Judge and comparison outputs are SCRIPTED. They reproduce the shapes recorded live on 2026-12-02 (Priya Raman /
Formlabs review 1: two records joined in one evidence ref; Samwise / Waymo comparison retry: exact excerpts wrapped
in quotation marks). Validation, correction requests, release, the comparison retry and the Memory facts are real
code. The live records themselves are personal run data and stay out of the repository.
"""

from __future__ import annotations

import copy
import json
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply import comparison as cmp
from aiapply import story as sy
from aiapply.judge import FINDING_SCHEMA, JUDGE_INSTRUCTIONS, validate_review
from aiapply.preparer.tools import content_hash
from aiapply.scout.budget import Budget
from tests.preparer_fixtures import COMPACT_RESUME, ONE_PAGE_LETTER, PV
from tests.test_background_prep import Base as LiveBase
from tests.test_judge import PROFILE, PROJ_BULLET, QUOTE, J, call, docs, finding, judge_text, ready, world_with_judge
from tests.test_review_recovery import record_quote

PAIR = {"resume_version": "resume-v1", "cover_letter_version": "cover_letter-v1"}


def ev(*items):
    """A finding citation in the current format: [(ref, quote), ...]."""
    return [{"ref": r, "quote": q} for r, q in items]


def listed(**over):
    f = finding()
    f.pop("evidence_ref")
    f.pop("source_quote")
    f["evidence"] = ev((f"{PV}:proj-01", QUOTE))
    f.update(over)
    return f


def check(*fs):
    return validate_review(judge_text(*fs), {}, docs(), PROFILE, "r1", require_coverage=False)


class TestEvidenceReferences(unittest.TestCase):
    def test_the_schema_has_one_record_per_entry(self):
        props = FINDING_SCHEMA["properties"]
        self.assertNotIn("evidence_ref", props)
        self.assertEqual(props["evidence"]["items"]["required"], ["ref", "quote"])
        self.assertIn("never two refs joined in one string", JUDGE_INSTRUCTIONS)

    def test_several_valid_references_are_accepted_each_with_its_own_quote(self):
        two = listed(evidence=ev((f"{PV}:proj-01", QUOTE), (f"{PV}:job-01", record_quote("job-01"))))
        status, fs, problems, _ = check(two)
        self.assertEqual((status, problems), ("blocked", []))
        self.assertEqual([e["ref"] for e in fs[0]["evidence"]], [f"{PV}:proj-01", f"{PV}:job-01"])
        self.assertEqual((fs[0]["evidence_ref"], fs[0]["source_quote"]), (f"{PV}:proj-01", QUOTE))  # first entry

    def test_records_joined_in_one_reference_are_rejected_with_the_fix_never_split(self):
        joined = f"{PV}:job-01; {PV}:job-02"
        for f in (listed(evidence=ev((joined, QUOTE))),  # in the new format
                  finding(evidence_ref=joined, source_quote=QUOTE)):  # the live 2026-12-02 shape, earlier format
            status, fs, problems, _ = check(f)
            self.assertEqual(status, "invalid")
            self.assertIn("names 2 records in one ref", problems[0])
            self.assertIn("its own entry", problems[0])
        for sep in (", ", " and ", " "):
            self.assertEqual(check(listed(evidence=ev((f"job-01{sep}job-02", QUOTE))))[0], "invalid")

    def test_nonexistent_and_other_candidate_references_are_rejected(self):
        for ref in (f"{PV}:job-99", "pv-0000000000000000:proj-01", "ae:mem-0000000000@v1"):
            status, _fs, problems, _ = check(listed(evidence=ev((ref, QUOTE))))
            self.assertEqual(status, "invalid", ref)
            self.assertIn("does not resolve", problems[0])

    def test_each_quote_must_come_from_its_own_record(self):
        swapped = listed(evidence=ev((f"{PV}:proj-01", record_quote("job-01")), (f"{PV}:job-01", QUOTE)))
        status, _fs, problems, _ = check(swapped)
        self.assertEqual(status, "invalid")
        self.assertEqual(len(problems), 2)
        self.assertIn("evidence 1: quote does not occur", problems[0])

    def test_coverage_refs_joined_in_one_string_are_rejected(self):
        d = docs()
        cov = [{"document": doc, "location": p["location"], "verdict": "supported", "refs": [f"{PV}:job-01"]}
               for doc, v in d.items() for p in v["passages"]]
        cov[0]["refs"] = [f"{PV}:job-01; {PV}:job-02"]
        raw = json.dumps({"coverage": cov, "findings": [], "summary": "s"})
        status, _fs, problems, _ = validate_review(raw, {}, d, PROFILE, "r1")
        self.assertEqual(status, "invalid")
        self.assertTrue(any("names 2 records in one ref" in p for p in problems))


class TestInvalidReviewThenRevision(unittest.TestCase):
    """The recorded Priya sequence, scripted: an invalid review (joined refs), a corrected review that validly asks
    for a change, the Preparer's revision, and a passing recheck of the revised version."""

    def test_invalid_corrected_revised_and_released(self):
        planted = copy.deepcopy(COMPACT_RESUME)
        planted["sections"][1]["entries"][0]["bullets"][0]["text"] = \
            "Led a five-person cross-functional team on trailer dwell time."
        claim = dict(excerpt="Led a five-person cross-functional team", location=PROJ_BULLET)
        joined = judge_text(finding(**claim, evidence_ref=f"{PV}:proj-01; {PV}:job-01", source_quote=QUOTE))
        corrected = judge_text(listed(**claim, evidence=ev((f"{PV}:proj-01", QUOTE),
                                                            (f"{PV}:job-01", record_quote("job-01")))))
        with tempfile.TemporaryDirectory() as tmp:
            budget = Budget(0.10)
            w, provider, events = world_with_judge(tmp, J(joined), J(corrected), J(judge_text()), budget=budget)
            w.max_reviews = 3
            ready(w, resume=planted)
            first = call(w, "request_review", **PAIR).output
            self.assertEqual(first["status"], "invalid")
            self.assertNotIn("blocking_findings", first)  # rejected findings never reach the Preparer as instructions
            self.assertIn("do not change the documents because of it", first["meaning"])
            second = call(w, "request_review", **PAIR).output
            corr = json.loads(provider.requests[1]["input"][0]["content"])["correction_request"]
            self.assertTrue(any("names 2 records in one ref" in p for p in corr["validation_errors"]))
            self.assertEqual((second["status"], second["correction_of"]), ("blocked", "t-review-1"))
            self.assertEqual(len(second["blocking_findings"][0]["evidence"]), 2)
            revised = copy.deepcopy(planted)
            revised["sections"][1]["entries"][0]["bullets"][0]["text"] = COMPACT_RESUME["sections"][1]["entries"][0]["bullets"][0]["text"]
            call(w, "save_resume_draft", **revised)
            call(w, "render_draft", version="resume-v2")
            third = call(w, "request_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1").output
            self.assertEqual(third["status"], "clear")
            self.assertEqual(call(w, "queue_for_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1",
                                  note="n").terminal, "queued")
        for n, e in enumerate(events, 1):  # the trace writer numbers events; here they are numbered in order
            e.setdefault("seq", n)
        rounds = sy.judge_rounds(events, sy.revisions(events, {}))
        self.assertEqual([r["status"] for r in rounds], ["invalid", "blocked", "clear"])
        self.assertTrue(rounds[0]["summary"].startswith("The review had an incorrectly formatted evidence reference"))
        self.assertEqual(rounds[0]["recovery"]["status"], "recovered")
        self.assertIn("Recovery succeeded: Review 2", rounds[0]["recovery"]["text"])
        self.assertEqual(budget.requests_sent, 3)

    def test_plain_reasons_for_other_invalid_reviews(self):
        self.assertIn("isn't in your profile", sy.invalid_review_reason(
            ["finding 1: evidence ref 'pv-1:job-09' does not resolve (no such record)"]))
        self.assertIn("cut off", sy.invalid_review_reason(["incomplete output: the response stopped"]))
        self.assertIn("more than one way", sy.invalid_review_reason(
            ["incomplete output: x", "finding 1: excerpt 'x' does not occur in resume-v1"]))


def pairs_for(order):
    agentic = {"resume": COMPACT_RESUME, "cover_letter": ONE_PAGE_LETTER}
    base = copy.deepcopy(agentic)
    base["resume"]["summary"]["text"] = "Rule-based summary listing skills matching this posting."
    base["cover_letter"]["paragraphs"][0]["text"] = "I am applying for the position."
    return {side: (agentic if who == "agentic" else base) for side, who in order.items()}


def output(pairs, side_of, excerpt_of=None):
    """A complete comparison answer preferring ``side_of`` for both documents, quoting that side's first passage."""
    out = {}
    for doc in ("resume", "cover_letter"):
        first = cmp.passages(doc, pairs[side_of][doc])[0]
        ok = {"factually_acceptable": True, "unsupported_claims": [], "scores": {c: 4 for c in cmp.CRITERIA}}
        out[doc] = {"A": ok, "B": ok, "preference": side_of, "reasons": ["SCRIPTED."],
                    "examples": [{"side": side_of, "location": first["location"],
                                  "excerpt": excerpt_of(first["text"]) if excerpt_of else first["text"][:60],
                                  "point": "SCRIPTED."}]}
    return json.dumps(out)


class TestComparisonQuotations(unittest.TestCase):
    def test_both_blind_orders_keep_the_examples_with_the_right_approach(self):
        seen = set()
        for seed in range(40):
            _s, order = cmp.blind_order(seed)
            seen.add(order["A"])
            pairs = pairs_for(order)
            agentic_side = next(k for k, v in order.items() if v == "agentic")
            data, problems = cmp.validate(output(pairs, agentic_side), pairs)
            self.assertEqual(problems, [], order)
        self.assertEqual(seen, {"agentic", "baseline"})  # both mappings were exercised

    def test_wrapping_quotes_and_whitespace_are_harmless_but_changed_words_are_not(self):
        order = {"A": "baseline", "B": "agentic"}
        pairs = pairs_for(order)
        for wrap in (lambda t: f'"{t[:60]}"', lambda t: f"“{t[:60]}”", lambda t: f"  {t[:60]}  ",
                     lambda t: f'"...{t[5:60]}..."', lambda t: t[:60].replace(" ", "  ")):
            self.assertEqual(cmp.validate(output(pairs, "B", wrap), pairs)[1], [])
        changed = cmp.validate(output(pairs, "B", lambda t: t[:60].replace("e", "a", 1)), pairs)[1]
        self.assertTrue(changed and all("does not occur in side B" in p for p in changed))
        invented = cmp.validate(output(pairs, "B", lambda t: "Built a rocket for a moon landing"), pairs)[1]
        self.assertTrue(invented and all("does not occur" in p for p in invented))

    def test_an_excerpt_from_the_other_side_is_reported_never_relabelled(self):
        order = {"A": "baseline", "B": "agentic"}
        pairs = pairs_for(order)
        raw = json.loads(output(pairs, "B"))
        for doc in raw:
            raw[doc]["examples"][0]["excerpt"] = cmp.passages(doc, pairs["A"][doc])[0]["text"][:40]
        data, problems = cmp.validate(json.dumps(raw), pairs)
        self.assertIsNone(data)
        self.assertTrue(all("is labelled side B, but its excerpt is in side A's document" in p for p in problems))
        self.assertIn("Label each example with the side", cmp.correction_notes(problems))

    def test_the_recorded_shape_of_the_waymo_retry_now_validates(self):
        # every excerpt copied exactly but wrapped in literal quotation marks (2026-12-02, attempt 2)
        order = {"A": "baseline", "B": "agentic"}
        pairs = pairs_for(order)
        raw = json.loads(output(pairs, "B", lambda t: f'"{t[:60]}"'))
        for doc in raw:
            raw[doc]["examples"][0].pop("location")  # the earlier format had no location
        data, problems = cmp.validate(json.dumps(raw), pairs)
        self.assertEqual(problems, [])
        notes = cmp.correction_notes(["resume: example 1 excerpt does not occur in side B's document"])
        self.assertIn("do not add quotation marks", notes)


class TestComparisonRetryOnExactVersions(LiveBase):
    extra_env = {"AIAPPLY_FIXTURE_COMPARE": "quoted", "AIAPPLY_FIXTURE_COMPARE_RETRY": "wrong_side"}

    def prepared(self):
        job = self.match()
        prep = self.w.prepare("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual(prep["status"], "queued")
        return prep, Path(self.w.package_for_run("dana-whitcombe", prep["run_id"])["package_path"])

    def test_quoted_excerpts_complete_and_a_completed_comparison_is_not_rerun(self):
        prep, pkg = self.prepared()
        c = self.w.comparison("dana-whitcombe", prep["run_id"])["comparison"]
        self.assertEqual(c["status"], "completed", c.get("problems"))  # the Waymo shape, accepted
        self.assertEqual({s["approach"] for s in c["sides"].values()}, {"agentic", "baseline"})
        agentic_side = next(k for k, v in c["order"].items() if v == "agentic")
        m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(c["sides"][agentic_side]["resume_hash"], m["documents"]["resume"]["content_hash"])
        for ex in c["examples"]["resume"]:
            self.assertFalse(ex["excerpt"].startswith('"'))  # shown as the document has it
        before = self.ledger.total()["requests"]
        again = self.w.retry_comparison("dana-whitcombe", prep["run_id"])
        self.assertEqual((again["status"], again.get("reused"), again["requests"]), ("completed", True, 0))
        self.assertEqual(self.ledger.total()["requests"], before)

    def test_a_retry_of_changed_files_is_refused_without_a_request(self):
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_COMPARE": "invented"}):
            prep, pkg = self.prepared()
        self.assertEqual(self.w.comparison("dana-whitcombe", prep["run_id"])["comparison"]["status"], "invalid")
        f = pkg / "resume.json"
        saved = f.read_bytes()
        data = json.loads(saved)
        data["content"]["summary"]["text"] += " Edited after release."
        f.write_text(json.dumps(data), encoding="utf-8")
        before = self.ledger.total()["requests"]
        out = self.w.retry_comparison("dana-whitcombe", prep["run_id"])
        self.assertEqual((out["status"], out["requests"]), ("refused", 0))
        self.assertIn("no longer match their recorded versions", out["detail"])
        self.assertEqual(self.ledger.total()["requests"], before)
        f.write_bytes(saved)

    def test_a_wrong_side_retry_is_rejected_kept_as_history_and_documents_unchanged(self):
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_COMPARE": "invented"}):
            prep, pkg = self.prepared()
        files = {x.name: x.read_bytes() for x in pkg.iterdir()}
        out = self.w.retry_comparison("dana-whitcombe", prep["run_id"])
        self.assertEqual(out["status"], "invalid")
        rec = out["comparison"]
        self.assertTrue(all("is labelled side B, but its excerpt is in side A" in p for p in rec["problems"]))
        data = self.w.comparison("dana-whitcombe", prep["run_id"])
        self.assertEqual(len(data["attempts"]), 1)
        self.assertEqual(data["attempts"][0]["status"], "invalid")  # the first attempt, as recorded
        self.assertEqual(rec["versions"], data["attempts"][0]["versions"])  # the same exact documents
        self.assertEqual({x.name: x.read_bytes() for x in pkg.iterdir()}, files)
        m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        for doc in ("resume", "cover_letter"):
            self.assertEqual(content_hash(json.loads((pkg / f"{doc}.json").read_text(encoding="utf-8"))["content"]),
                             m["documents"][doc]["content_hash"])


class TestMemoryUsage(LiveBase):
    def answered(self, posting_id, question="This job states: “Ability to travel up to 25% of the time.” Are you "
                                            "willing and able to travel as stated?", answer="Yes"):
        from aiapply.memory import MemoryStore
        space = self.w._space()
        mem = MemoryStore(space)
        rec, _ = mem.record_question("dana-whitcombe", posting_id, requirement="travel 25%", question=question,
                                     asked_by="scout", run_id="search-x", profile_version=space.profile_row(
                                         "dana-whitcombe")["current_version"], title="Job", employer="Employer")
        self.w.answer("dana-whitcombe", rec["clar_id"], answer)
        return rec["clar_id"]

    def test_automatic_application_is_shown_separately_from_being_shared(self):
        cid = self.answered("greenhouse:x:1")
        space = self.w._space()
        space.add_correction("dana-whitcombe", "greenhouse:x:1", kind="disposition", disposition="recommended",
                             note="answer applied without a model call", source="answer applied (no model call)",
                             evidence_refs=[cid])
        m = next(x for x in self.w.memory("dana-whitcombe") if x["clar_id"] == cid)
        self.assertEqual([a["posting_id"] for a in m["applied_automatically"]], ["greenhouse:x:1"])
        self.assertEqual((m["supplied_runs"], m["cited_jobs"]), (0, []))
        lines = sy.usage_lines(m)
        self.assertEqual(lines[0][0], "auto")
        self.assertTrue(lines[0][1].startswith("Requirement confirmed by your answer on "))

    def test_older_automatic_corrections_are_matched_by_the_quoted_question(self):
        cid = self.answered("greenhouse:x:2")
        q = next(x for x in self.w.memory("dana-whitcombe") if x["clar_id"] == cid)["question"]
        self.w._space().add_correction("dana-whitcombe", "greenhouse:x:2", kind="disposition", disposition="recommended",
                                       note=f"answer applied without a model call: “{q}” → “Yes”",
                                       source="answer applied (no model call)")
        m = next(x for x in self.w.memory("dana-whitcombe") if x["clar_id"] == cid)
        self.assertEqual(len(m["applied_automatically"]), 1)

    def test_discovery_decisions_that_cite_an_answer_count_as_citations(self):
        from aiapply.live import _cited_answers
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp) / "trace.json"
            t.write_text(json.dumps({"timeline": [
                {"kind": "tool_call", "tool": "record_decisions", "arguments": {"decisions": [
                    {"posting_id": "p1", "evidence_ids": ["pv-1:job-01", "ae:mem-aaaaaaaaaa@v1"]},
                    {"posting_id": "p2", "evidence_ids": ["ae:mem-bbbbbbbbbb@v1"]}]}},
                {"kind": "observation", "tool": "record_decisions", "result": {"results": [
                    {"posting_id": "p1", "accepted": True}, {"posting_id": "p2", "accepted": False}]}}]}),
                encoding="utf-8")
            self.assertEqual(_cited_answers(t), [("mem-aaaaaaaaaa", "p1")])  # a refused decision is not a citation


class TestUsageLabels(unittest.TestCase):
    def test_labels_follow_the_records(self):
        app = sy
        shared_only = {"supplied_runs": 1, "shared_with": ["scout"]}
        self.assertEqual([t for _k, t, _l in app.usage_lines(shared_only)],
                         ["Shared with the Scout in 1 run. No explicit citation recorded."])
        cited = {**shared_only, "cited_jobs": [{"posting_id": "p", "title": "Analyst at Co"}]}
        texts = [t for _k, t, _l in app.usage_lines(cited)]
        self.assertEqual(texts, ["Cited by the Scout in its recorded decision for Analyst at Co.",
                                 "Shared with the Scout in 1 run."])
        auto = {**shared_only, "applied_automatically": [{"posting_id": "p", "title": "Engineer at Co",
                                                           "disposition": "recommended", "at": "2026-12-02T00:11:28+00:00"}]}
        texts = [t for _k, t, _l in app.usage_lines(auto)]
        self.assertTrue(texts[0].startswith("Requirement confirmed by your answer on "))
        self.assertTrue(texts[0].endswith("Engineer at Co moved into Matches."))  # recorded disposition: recommended
        held = {"applied_automatically": [{"posting_id": "p", "title": "Engineer at Co", "disposition": "held",
                                           "at": "2026-12-02T00:11:28+00:00"}]}
        self.assertNotIn("Matches", app.usage_lines(held)[0][1])  # only where the job actually moved into Matches
        self.assertIn("No explicit citation recorded.", texts[1])  # automatic use is not a model citation
        self.assertEqual([t for _k, t, _l in app.usage_lines({})],
                         ["Saved and available for this profile; not shared with an agent yet."])
        for k, t, _l in app.usage_lines(shared_only) + app.usage_lines(auto):
            self.assertNotIn("ignored", t)
            self.assertNotIn("relied", t)


if __name__ == "__main__":
    unittest.main()
