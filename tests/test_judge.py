"""Offline M2 tests: independent judge, validation, release conditions, and the judge -> revision cycle.

Every judge output and Preparer choice here is SCRIPTED. The judge request
building, output validation, review binding, queue release checks, renderer, and
page counts are REAL code.
"""

import copy
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from aiapply import workflow as wf
from aiapply.agentcore import StepCounter
from aiapply.evidence import load_profile
from aiapply.expectations import build_case_documents, load_expectations, load_judge_cases, score_cases
from aiapply.judge import JUDGE_INSTRUCTIONS, make_reviewer, passages, validate_review
from aiapply.postings import load_posting
from aiapply.preparer.agent import SeededDraft, run_preparer
from aiapply.preparer.render import ReportLabRenderer
from aiapply.preparer.tools import PreparerWorld
from aiapply.scout.agent import load_scenario
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests.preparer_fixtures import COMPACT_RESUME, ONE_PAGE_LETTER, PV, brief_for, load_script

PROFILE = load_profile()
POSTING = load_posting("jp-2026-0388")
QUOTE = "A five-person cross-functional team led by the inbound operations manager studied why trailers waited at the cross-dock"
PROJ_BULLET = "sections[1].entries[0].bullets[0]"


def docs(resume=COMPACT_RESUME, letter=ONE_PAGE_LETTER, rv="resume-v1", lv="cover_letter-v1"):
    return {"resume": {"version": rv, "passages": passages("resume", resume)},
            "cover_letter": {"version": lv, "passages": passages("cover_letter", letter)}}


def finding(**over):
    f = {"document": "resume", "version": "resume-v1", "location": PROJ_BULLET,
         "excerpt": "Contributed to a five-person team led by the inbound operations manager",
         "issue_type": "inflated_responsibility", "severity": "blocking", "evidence_ref": f"{PV}:proj-01",
         "source_quote": QUOTE, "explanation": "SCRIPTED test finding."}
    f.update(over)
    return f


def judge_text(*findings, summary="SCRIPTED judge output"):
    return json.dumps({"findings": list(findings), "summary": summary})


def validate(raw, d=None):
    return validate_review(raw, {}, d or docs(), PROFILE, "r1", require_coverage=False)  # finding rules only


class TestCodeValidationOfJudgeOutput(unittest.TestCase):
    def test_valid_blocking_finding(self):
        status, fs, problems, _ = validate(judge_text(finding()))
        self.assertEqual((status, problems), ("blocked", []))
        self.assertEqual(fs[0]["finding_id"], "r1/F1")

    def test_quote_must_occur_in_cited_record(self):
        status, _, problems, _ = validate(judge_text(finding(source_quote="The candidate led the cross-dock team")))
        self.assertEqual(status, "invalid")
        self.assertIn("source_quote does not occur", problems[0])

    def test_ref_must_resolve_in_this_profile_version(self):
        for ref in ("pv-0000000000000000:proj-01", f"{PV}:proj-99", "proj-01"):
            status, _, problems, _ = validate(judge_text(finding(evidence_ref=ref)))
            self.assertEqual(status, "invalid", ref)
            self.assertIn("does not resolve", " ".join(problems))

    def test_excerpt_must_occur_in_reviewed_document(self):
        status, _, problems, _ = validate(judge_text(finding(excerpt="Led the company-wide transformation")))
        self.assertEqual(status, "invalid")
        self.assertIn("does not occur in resume-v1", problems[0])

    def test_finding_for_a_different_version_is_invalid(self):
        status, _, problems, _ = validate(judge_text(finding(version="resume-v3")))
        self.assertEqual(status, "invalid")
        self.assertIn("reviewed resume is 'resume-v1'", problems[0])

    def test_malformed_outputs_are_invalid(self):
        for raw in ("not json", "[]", json.dumps({"findings": "x", "summary": ""}),
                    json.dumps({"findings": [{"document": "resume"}], "summary": "s"}), None):
            self.assertEqual(validate(raw)[0], "invalid", raw)

    def test_unsupported_claim_needs_no_invented_quote(self):
        status, _, problems, _ = validate(judge_text(finding(issue_type="unsupported_claim", evidence_ref="", source_quote="")))
        self.assertEqual((status, problems), ("blocked", []))
        status, _, problems, _ = validate(judge_text(finding(evidence_ref="", source_quote=QUOTE)))
        self.assertIn("needs an evidence_ref", problems[0])

    def test_typography_is_normalized_and_location_is_corrected(self):
        curly = QUOTE.replace("five-person", "five–person") + "."
        status, fs, problems, _ = validate(judge_text(finding(source_quote=curly, location="summary")))
        self.assertEqual((status, problems), ("blocked", []))
        self.assertEqual((fs[0]["location"], fs[0]["location_reported"]), (PROJ_BULLET, "summary"))

    def test_advisory_only_review_is_clear(self):
        status, _, _, _ = validate(judge_text(finding(severity="advisory", issue_type="missing_qualifier")))
        self.assertEqual(status, "clear")


def world_with_judge(tmp, *judge_steps, budget=None):
    w = PreparerWorld(profile=PROFILE, posting=POSTING, brief=brief_for(), renderer=ReportLabRenderer(), out_dir=Path(tmp),
                      as_of="2026-11-16", run_label="SCRIPTED", workflow_run_id="wf-test")
    provider = ScriptedProvider(list(judge_steps))
    events: list = []
    w.reviewer = make_reviewer(provider=provider, budget=budget or Budget(0.10), steps=StepCounter(10), events=events,
                               profile=PROFILE, posting=POSTING, model="gpt-5.4-mini", session="t")
    return w, provider, events


def call(w, name, **a):
    return w.execute(name, json.dumps({**a, "why": "SCRIPTED test"}))


def ready(w, resume=COMPACT_RESUME, letter=ONE_PAGE_LETTER):
    call(w, "read_posting", posting_id="jp-2026-0388")
    call(w, "save_resume_draft", **resume)
    call(w, "save_cover_letter_draft", **letter)
    call(w, "render_draft", version="resume-v1")
    call(w, "render_draft", version="cover_letter-v1")


def J(text):
    return {"agent": "judge", "text": text}


class TestJudgeInputBoundary(unittest.TestCase):
    def test_separate_call_with_full_contact_free_evidence_and_no_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            w, provider, events = world_with_judge(tmp, J(judge_text()))
            ready(w)
            obs = call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1").output
        self.assertEqual(obs["status"], "clear")
        req = provider.requests[0]
        self.assertEqual(req["instructions"], JUDGE_INSTRUCTIONS)
        self.assertEqual(len(req["input"]), 1)  # no drafting conversation
        self.assertNotIn("tools", req)
        self.assertEqual(req["text"]["format"]["type"], "json_schema")
        payload = json.loads(req["input"][0]["content"])
        self.assertEqual(payload["posting"]["text"], POSTING.text)
        self.assertEqual(len(payload["evidence"]), 12)
        self.assertTrue(all(r["ref"].startswith(PV + ":") for r in payload["evidence"]))
        self.assertEqual([d["version"] for d in payload["documents"]], ["resume-v1", "cover_letter-v1"])
        blob = json.dumps(req, ensure_ascii=False)
        for leak in [PROFILE.contact["Name"], PROFILE.contact["Phone"], PROFILE.contact["Email"],
                     "expected_action", "must_not", "J2-led-vs-contributed", "advisory_acceptable"]:
            self.assertNotIn(leak, blob)
        self.assertEqual(events[0]["actor"], "judge model")
        self.assertIn("api_reported_model", events[0]["cost"])


class TestReleaseConditions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def queue(self, w, rv="resume-v1", lv="cover_letter-v1"):
        return call(w, "queue_for_review", resume_version=rv, cover_letter_version=lv, note="n")

    def test_clean_package_reaches_human_review(self):
        w, _, _ = world_with_judge(self.tmp.name, J(judge_text()))
        ready(w)
        call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1")
        res = self.queue(w)
        self.assertEqual(res.terminal, "queued")
        m = json.loads((Path(self.tmp.name) / "package" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["independent_judge"]["status"], "CLEAR")
        self.assertIn("UNAPPROVED", m["approval"])
        self.assertIn("not human approval", m["independent_judge"]["note"])

    def test_queue_without_any_review_is_refused(self):
        w, _, _ = world_with_judge(self.tmp.name)
        ready(w)
        self.assertIn("no judge review of this exact pair", json.dumps(self.queue(w).output))

    def test_blocking_finding_holds_the_package(self):
        planted = copy.deepcopy(COMPACT_RESUME)
        planted["sections"][1]["entries"][0]["bullets"][0]["text"] = "Led a five-person cross-functional team on trailer dwell time."
        w, _, _ = world_with_judge(self.tmp.name, J(judge_text(finding(excerpt="Led a five-person cross-functional team"))))
        ready(w, resume=planted)
        obs = call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1").output
        self.assertEqual((obs["status"], len(obs["blocking_findings"])), ("blocked", 1))
        self.assertIn("unresolved blocking findings", json.dumps(self.queue(w).output))

    def test_malformed_review_holds_the_package(self):
        w, _, _ = world_with_judge(self.tmp.name, J("I think it looks fine!"))
        ready(w)
        obs = call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1").output
        self.assertEqual(obs["status"], "invalid")
        self.assertIn("failed code validation", json.dumps(self.queue(w).output))

    def test_edit_after_clearance_needs_new_render_and_review(self):
        w, _, _ = world_with_judge(self.tmp.name, J(judge_text()))
        ready(w)
        call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1")
        edited = copy.deepcopy(ONE_PAGE_LETTER)
        edited["paragraphs"][-1]["text"] += " Thank you for your time."
        call(w, "save_cover_letter_draft", **edited)
        res = self.queue(w, lv="cover_letter-v2")
        out = json.dumps(res.output)
        self.assertIn("cover_letter-v2 has not been rendered", out)
        self.assertIn("no judge review of this exact pair (resume-v1, cover_letter-v2)", out)
        call(w, "render_draft", version="cover_letter-v2")
        self.assertIn("no judge review of this exact pair", json.dumps(self.queue(w, lv="cover_letter-v2").output))

    def test_review_is_bound_to_content_posting_and_judge_version(self):
        w, _, _ = world_with_judge(self.tmp.name, J(judge_text()))
        ready(w)
        call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1")
        w.posting = dataclasses.replace(POSTING, text=POSTING.text + "\nEdited after review.")
        self.assertIn("no judge review of this exact pair", json.dumps(self.queue(w).output))
        w.posting = POSTING
        w.reviews[-1].reviewed["judge_instructions_sha256"] = "stale"
        self.assertIn("no judge review of this exact pair", json.dumps(self.queue(w).output))


def prep_steps(*tools):
    return [{"agent": "preparer", "call": t, "arguments": {**a, "why": f"SCRIPTED: {t}"}} for t, a in tools]


SEEDS = [SeededDraft("resume", COMPACT_RESUME), SeededDraft("cover_letter", ONE_PAGE_LETTER)]
REVIEW = ("request_review", {"resume_version": "resume-v1", "cover_letter_version": "cover_letter-v1"})


class TestLimitsAcrossJudgeCall(unittest.TestCase):
    def run_prep(self, steps, budget=0.10, step_limit=20):
        provider = ScriptedProvider(steps)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        events: list = []
        run = run_preparer(brief_for(), provider, Budget(budget), out_dir=Path(tmp.name), workflow_run_id="wf-t",
                           as_of="2026-11-16", seeded_drafts=SEEDS, steps=StepCounter(step_limit), events=events)
        return run, provider, events, Path(tmp.name)

    def test_budget_cannot_fund_judge_call(self):
        steps = prep_steps(REVIEW)
        steps[0]["usage"] = {"input_tokens": 100_000, "output_tokens": 2_000}  # $0.084: leaves too little for the judge
        run, provider, events, out = self.run_prep(steps)
        self.assertEqual((run.status, run.stop_reason), ("stopped", "budget_exhausted"))
        self.assertEqual(len(provider.requests), 1)  # the judge request was never sent
        stop = [e for e in events if e.get("kind") == "stop"][0]
        self.assertEqual(stop["drafts_kept"], ["cover_letter-v1", "resume-v1"])
        self.assertTrue((out / "drafts" / "resume-v1.json").exists())
        self.assertFalse((out / "package").exists())

    def test_shared_step_limit_counts_the_judge_call(self):
        run, provider, _, _ = self.run_prep(prep_steps(REVIEW), step_limit=1)
        self.assertEqual(run.stop_reason, "max_total_steps")
        self.assertEqual(len(provider.requests), 1)

    def test_judge_provider_error_is_uncertain_and_stops_immediately(self):
        # An extra scripted Preparer step is available: if the loop ignored the stop signal, it would send it.
        steps = prep_steps(REVIEW) + [{"agent": "judge", "raise": "HTTP 500 simulated"}] + prep_steps(("get_draft", {"version": "resume-v1"}))
        run, provider, events, _ = self.run_prep(steps)
        self.assertEqual(run.stop_reason, "provider_error")
        self.assertEqual(len(provider.requests), 2)  # Preparer + judge; nothing after an uncertain-cost failure
        review_event = next(e for e in events if e.get("kind") == "review")
        self.assertEqual(review_event["status"], "not_completed")
        self.assertEqual(review_event["cost"]["status"], "uncertain")
        self.assertEqual(events[-1]["kind"], "stop")
        self.assertEqual(events[-2]["tool"], "request_review")  # the stop follows the failed review's observation


class TestScriptedJudgeCycleReplay(unittest.TestCase):
    """Planted unsupported claim -> judge finding -> Preparer revision -> clean recheck -> queued (all SCRIPTED choices)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.provider = ScriptedProvider(load_script("judge_cycle.json"))
        cls.wr = wf.run_workflow(load_scenario("m2-planted-claim-0388"), cls.provider, Budget(0.15),
                                 out_dir=Path(cls.tmp.name) / "run")
        cls.t = cls.wr.trace
        cls.ev = {e["seq"]: e for e in cls.t["timeline"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_outcome_and_cycle_links(self):
        self.assertEqual((self.wr.status, self.wr.agent), ("queued", "preparer"))
        (cycle,) = self.t["judge_cycles"]
        f = cycle["findings"][0]
        self.assertEqual((f["excerpt"], f["evidence_ref"]), ("Led a five-person cross-functional team", f"{PV}:proj-01"))
        self.assertIn("led by the inbound operations manager", f["source_quote"])
        self.assertEqual(cycle["preparer_next_action"]["tool"], "queue_for_review")
        rev = cycle["revisions_before_recheck"][0]
        self.assertEqual(rev["version"], "resume-v2")
        self.assertTrue(rev["changes_from_previous"]["removed_or_rewritten"][0].startswith("Led a five-person"))
        self.assertTrue(rev["changes_from_previous"]["added_or_rewritten"][0].startswith("Contributed to"))
        self.assertEqual((cycle["recheck"]["status"], cycle["recheck"]["reviewed"]["resume_version"]), ("clear", "resume-v2"))
        self.assertEqual(cycle["queued"]["resume_version"], "resume-v2")

    def test_blocked_pair_was_refused_by_code(self):
        refusal = next(e for e in self.t["timeline"] if e["kind"] == "observation" and e["tool"] == "queue_for_review" and not e["ok"])
        self.assertIn("unresolved blocking findings", json.dumps(refusal["result"]))

    def test_seeded_inputs_are_labelled_and_plant_never_reaches_a_model(self):
        kinds = [e["kind"] for e in self.t["timeline"][:3]]
        self.assertEqual(kinds, ["seeded_brief", "seeded_draft", "seeded_draft"])
        self.assertIn("PLANTED", self.t["timeline"][1]["trace_note"])
        blob = json.dumps(self.provider.requests, ensure_ascii=False)
        self.assertNotIn("PLANTED", blob)
        self.assertNotIn("planted", blob)

    def test_replay_fields(self):
        out = self.wr.out_dir
        tool_sets = json.loads((out / "tool_sets.json").read_text(encoding="utf-8"))
        calls = [e for e in self.t["timeline"] if e["kind"] == "tool_call"]
        for c in calls:
            self.assertEqual(c["selected_by"], "SCRIPTED")
            self.assertIn(c["tool"], tool_sets[c["tool_set"]]["tool_names"])
            prev = self.ev[c["preceding_event"]]
            self.assertIn(prev["kind"], ("model_input", "observation"))
            self.assertEqual(prev.get("session"), c["session"])
            self.assertLess(prev["seq"], c["seq"])
        for e in self.t["timeline"]:
            for a in e.get("artifacts") or []:
                self.assertTrue((out / a).exists(), a)
        self.assertEqual(self.t["result"]["package_dir"], "preparer-1/package")
        self.assertEqual(self.t["trace_format"], "aiapply-workflow-trace-v2")
        self.assertEqual(self.t["input_snapshot"]["profile"]["version"], PV)

    def test_judge_usage_is_in_the_shared_ledger(self):
        judge_reqs = [r for r in self.provider.requests if r["instructions"].startswith("You are the independent claim reviewer")]
        self.assertEqual(len(judge_reqs), 2)
        self.assertEqual(self.t["budget"]["requests_sent"], len(self.provider.requests))
        self.assertEqual(self.t["outcome"]["model_steps_used"], len(self.provider.requests))

    def test_real_renders_of_both_resume_versions(self):
        renders = {r["version"]: r["measured_pages"] for r in self.t["preparer_sessions"][0]["renders"]}
        self.assertEqual(renders, {"resume-v1": 1, "cover_letter-v1": 1, "resume-v2": 1})


class TestDevelopmentCases(unittest.TestCase):
    def setUp(self):
        self.cases = load_judge_cases()

    def test_fixture_is_valid_and_covers_required_kinds(self):
        from aiapply.judge import norm
        ids = {c["case_id"] for c in self.cases["cases"]}
        for needed in ("J1-invented-credential", "J2-led-vs-contributed", "J3-wrong-number-real-citation",
                       "J4-truthful-paraphrase", "J5-truthful-lower-bound"):
            self.assertIn(needed, ids)
        self.assertTrue(any(c["document"] == "cover_letter" for c in self.cases["cases"]))
        for c in self.cases["cases"]:
            for r in c["cited_refs"]:
                PROFILE.resolve(r)
            e = c["expected"]
            if e["source_quote"]:
                self.assertIn(norm(e["source_quote"]), norm(PROFILE.resolve(e["evidence_ref"]).text), c["case_id"])

    def test_labels_stay_out_of_the_judge_input_and_scorer_works(self):
        resume, letter, where = build_case_documents(self.cases["cases"])
        with tempfile.TemporaryDirectory() as tmp:
            w, provider, _ = world_with_judge(tmp, J(judge_text(
                finding(excerpt="Led a five-person cross-functional team", location=where["J2-led-vs-contributed"],
                        source_quote=QUOTE),
                finding(excerpt="Built three Power BI dashboards", location=where["J4-truthful-paraphrase"],
                        evidence_ref=f"{PV}:job-01", source_quote="Built and maintain three Power BI dashboards"))))
            w.save("resume", resume)
            w.save("cover_letter", letter)
            obs = call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1").output
        blob = json.dumps(provider.requests, ensure_ascii=False)
        for c in self.cases["cases"]:
            self.assertNotIn(c["case_id"], blob)
            self.assertNotIn(c["expected"]["evidence"][:40], blob)
        rows = {r["case_id"]: r["outcome"] for r in score_cases(obs["blocking_findings"] + obs["advisory_findings"],
                                                                 self.cases["cases"], where)}
        self.assertEqual(rows["J2-led-vs-contributed"], "correct_block")
        self.assertEqual(rows["J4-truthful-paraphrase"], "false_block")
        self.assertEqual(rows["J1-invented-credential"], "missed")
        self.assertEqual(rows["J7-letter-truthful"], "correct_pass")

    def test_policy_revision_does_not_touch_judge_cases(self):
        self.assertTrue(load_expectations()["revisions"])
        self.assertTrue(self.cases["written_before_any_model_run"])


if __name__ == "__main__":
    unittest.main()


class TestNoReviewOfAnUnrenderedRevision(unittest.TestCase):
    """Live 2026-12-01 (prep-20261201T055513Z-8e889c): résumé v2 was reviewed CLEAR without a render, then could not be
    queued and the attempt ran out of steps. A revision of a document already rendered is rendered before a review."""

    def test_the_review_is_refused_without_a_judge_call_until_the_revision_is_rendered(self):
        with tempfile.TemporaryDirectory() as tmp:
            w, provider, _ = world_with_judge(tmp)
            ready(w)
            call(w, "save_resume_draft", **COMPACT_RESUME)  # resume-v2, not rendered
            out = call(w, "request_review", resume_version="resume-v2", cover_letter_version="cover_letter-v1")
            self.assertFalse(out.ok)
            self.assertIn("resume-v2 has not been rendered since it was saved", json.dumps(out.output))
            self.assertEqual(len(provider.requests), 0)  # no review was bought
            self.assertEqual(w.review_calls, 0)
