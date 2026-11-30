"""Fixes for the defects exposed by the saved live Samwise preparations (2026-11-28), checked offline.

No model call. The saved evidence (evidence/experiments/samwise-live-preparations-20261128) is read, never changed.
These tests check software behaviour only: budget accounting, checks before a paid review, plan completeness, the
posting supplied with the handoff, the Judge's input, and the baseline. Whether a live model now writes or reviews
qualifications correctly is NOT shown here (see evals/samwise_live/qualification_cases_2026-11-28.json).
"""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from aiapply.candidates import get_candidate
from aiapply.evidence import REPO_ROOT
from aiapply.postings import Posting

EV = REPO_ROOT / "evidence/experiments/samwise-live-preparations-20261128"
SAM = get_candidate("samwise-gamgee").profile
PV = SAM.version


class TestSharedCap(unittest.TestCase):
    """The two observed refusals, reproduced; and the shared $0.25 cap at those same two points."""

    def setUp(self):
        from aiapply.accounts import AppStore
        from aiapply.ledger import Ledger
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-cap-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.acct = self.app.add_account("op", "operator password 2026!", "Op")
        self.ledger = Ledger(self.app)
        self.jid = self.ledger.authorize_experiment(self.acct.account_id, "samwise-gamgee", cap_usd=0.25,
                                                    models=["gpt-5.4-mini"], purpose="replay", authorized_by="op")

    def spend(self, run_id, usd):
        row, why = self.ledger.reserve(self.acct.account_id, self.jid, run_id, "preparation", usd, phase_cap=None,
                                       model="gpt-5.4-mini")
        self.assertIsNotNone(row, why)
        self.ledger.settle(row, "known", usd)

    def budget(self, run_id, run_cap, spent):
        from aiapply.ledger import make_budget
        b = make_budget(self.ledger, account_id=self.acct.account_id, journey_id=self.jid, run_id=run_id,
                        phase="preparation", phase_cap=None, mode="live", model="gpt-5.4-mini", run_cap=run_cap)
        b.known_usd = spent  # what this attempt had already spent when its Judge request was refused
        return b

    def test_the_per_attempt_split_reproduces_both_refusals_and_the_shared_cap_admits_them(self):
        from aiapply.scout.budget import Estimate
        judge1, judge2 = Estimate(0, 4000, 0.0645), Estimate(0, 4000, 0.0661)  # the saved reservation bounds
        b1 = self.budget("a1", 0.125, 0.084808)  # attempt 1 as it ran ($0.125 split)
        self.assertFalse(b1.authorize(judge1))
        self.assertIn("$0.0402", b1.refusal)
        shared1 = self.budget("a1-shared", None, 0.084808)
        self.assertTrue(shared1.authorize(judge1))  # $0.25 - $0.084808 = $0.165192 left
        shared1.release(judge1, "replay only")
        self.spend("a1", 0.084808)
        b2 = self.budget("a2", 0.125, 0.064918)  # attempt 2 as it ran
        self.assertFalse(b2.authorize(judge2))
        self.assertIn("$0.0601", b2.refusal)
        self.spend("a2", 0.064918)
        from aiapply.ledger import make_budget
        shared2 = make_budget(self.ledger, account_id=self.acct.account_id, journey_id=self.jid, run_id="a2-shared",
                              phase="preparation", phase_cap=None, mode="live", model="gpt-5.4-mini")
        self.assertAlmostEqual(shared2.limit_usd, 0.25 - 0.149727, places=5)  # if attempt 1 had stopped there
        self.assertTrue(shared2.authorize(judge2))
        shared2.release(judge2, "replay only")
        # This shows only that those two Judge requests could have been reserved; the cost of finishing either
        # attempt (further reviews and revisions) is unknown.

    def test_the_harness_has_no_per_attempt_split(self):
        text = (REPO_ROOT / "evals/samwise_live/run_live_preparations.py").read_text(encoding="utf-8")
        self.assertNotIn("PER_ATTEMPT_USD", text)
        self.assertNotIn("run_cap=", text)


def world(tmp: Path, require_plan=True):
    from aiapply.preparer.render import ReportLabRenderer
    from aiapply.preparer.tools import PreparerWorld
    post = Posting("greenhouse:fixture-larkmoor:2002", "Production Engineer, Bottling Operations",
                   "Larkmoor Group (fixture)", "Dallas, TX", "Full-time", "2026-11-20", "fixture", "FICTIONAL posting.")
    calls = []
    w = PreparerWorld(profile=SAM, posting=post, brief={}, renderer=ReportLabRenderer(), out_dir=tmp,
                      as_of="2026-11-28", run_label="SCRIPTED", workflow_run_id="t", require_plan=require_plan)
    w.reviewer = lambda *a, **k: calls.append(1) or SimpleNamespace(review=None, detail="stub reviewer",
                                                                    stop_reason=None)
    return w, calls


RESUME = {"summary": {"text": "Production engineer.", "evidence_refs": [f"{PV}:job-02.9"]},
          "sections": [{"heading": "Experience", "entries": [{"heading": "Pinecrest", "subheading": "",
                        "source_ref": f"{PV}:job-02", "bullets": [
                            {"text": "Designed the bottling line layout.", "evidence_refs": [f"{PV}:job-02.9"]}]}]}]}
LETTER = {"paragraphs": [{"text": "I designed a bottling line layout.", "evidence_refs": [f"{PV}:job-02.9"]}]}


class TestChecksBeforeAPaidReview(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aiapply-review-gate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def call(self, w, tool, **args):
        return w.execute(tool, json.dumps(args))

    def test_no_review_is_bought_for_a_pair_that_fails_the_release_checks(self):
        w, calls = world(self.tmp)
        self.assertTrue(self.call(w, "save_resume_draft", **RESUME).ok)
        self.assertTrue(self.call(w, "save_cover_letter_draft", **LETTER).ok)
        whole = [{"evidence_ref": f"{PV}:job-02", "decision": "omit", "priority": 5, "reason": "Not for this job."}]
        self.assertTrue(self.call(w, "record_evidence_plan", items=whole).ok)
        out = self.call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1")
        self.assertFalse(out.ok)
        self.assertIn("no review was purchased", json.dumps(out.output))
        self.assertIn("marks omit", json.dumps(out.output))
        self.assertEqual((calls, w.review_calls), ([], 0))
        whole = [{"evidence_ref": f"{PV}:job-02", "decision": "include", "priority": 1, "reason": "Line work."}]
        partial = whole + [{"evidence_ref": f"{PV}:job-02.9", "decision": "include", "priority": 1,
                            "reason": "Line layout is the core duty."}]
        # closeout 2026-11-30: undecided lines of a line-planned record are recorded as left out (never refused)
        saved = self.call(w, "record_evidence_plan", items=partial)
        self.assertTrue(saved.ok)
        self.assertEqual(saved.output["recorded_as_left_out"]["refs"], [f"{PV}:job-02.{n}" for n in (3, 4, 5, 6, 7, 8, 10)])
        from aiapply.preparer.tools import UNDECIDED_LINE_REASON
        plan = {x["evidence_ref"]: x for x in w.evidence_plans[-1]["items"]}
        self.assertEqual((plan[f"{PV}:job-02.3"]["decision"], plan[f"{PV}:job-02.3"]["reason"]), ("omit", UNDECIDED_LINE_REASON))
        self.call(w, "request_review", resume_version="resume-v1", cover_letter_version="cover_letter-v1")
        self.assertEqual(calls, [1])  # now the review is requested

    def test_a_whole_record_may_still_be_left_out_with_one_entry(self):
        from aiapply.preparer.tools import line_decision_problems
        self.assertEqual(line_decision_problems(SAM, [{"evidence_ref": f"{PV}:job-03", "decision": "omit"}]), [])

    def test_citation_changes_reach_the_judge_so_a_fresh_review_stays_required(self):
        from aiapply.judge import _payload_passages
        out = _payload_passages([{"location": "p", "text": "x", "cited_refs": [f"{PV}:job-02.9"]}])
        self.assertEqual(out[0]["writer_cited_refs"], [f"{PV}:job-02.9"])  # refs are Judge-visible input


class TestPostingAndJudgeInput(unittest.TestCase):
    def test_the_posting_and_its_listing_metadata_come_with_the_handoff(self):
        from aiapply.preparer.agent import _opening_message
        tmp = Path(tempfile.mkdtemp(prefix="aiapply-handoff-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        w, _ = world(tmp)
        obs = w.execute("read_posting", json.dumps({"posting_id": w.posting.posting_id})).output
        text = _opening_message(w, [], obs)
        self.assertIn('"location": "Dallas, TX"', text)
        self.assertIn("listing's own fields", text)
        self.assertTrue(w.posting_read)

    def test_the_dallas_case_replayed(self):
        from aiapply.judge import build_request
        from tests import samwise_fixture as fx
        t = json.loads((EV / "production/trace.json").read_text(encoding="utf-8"))
        rv = next(e for e in t["timeline"] if e.get("kind") == "review" and e.get("status") == "invalid")
        # structurally invalid: the Judge listed one passage's coverage twice (code validation), so no finding counts
        self.assertIn("listed twice", rv["code_validation"]["problems"][0])
        self.assertEqual(rv["findings"], [])
        self.assertEqual(rv["unaccepted_findings"][0]["excerpt"], "in Dallas")
        # factually mistaken: the posting's listing location is Dallas, TX; the Judge's input lacked it then
        title, loc, text = fx.POSTINGS["2002"]
        self.assertEqual(loc, "Dallas, TX")
        self.assertNotIn("Dallas", text)
        req = build_request("gpt-5.4-mini", Posting(fx.PRODUCTION, title, fx.BOARD["employer"], loc, "", "", "fixture",
                                                    text), SAM, {}, 100)
        payload = json.dumps(req["input"], ensure_ascii=False)
        self.assertIn('\\"location\\": \\"Dallas, TX\\"', payload)
        self.assertIn("authoritative", payload)


class TestQualifications(unittest.TestCase):
    def test_the_baseline_keeps_expected_2026(self):
        from aiapply.additional_evidence import Snapshot
        from aiapply.baseline import build
        from tests import samwise_fixture as fx
        title, loc, text = fx.POSTINGS["2001"]
        resume, letter, _sel = build(SAM, Snapshot([]), Posting(fx.ANALYTICS, title, fx.BOARD["employer"], loc, "",
                                                                "", "fixture", text))
        edu = next(s for s in resume["sections"] if s["heading"] == "Education")
        ms = next(e for e in edu["entries"] if e["heading"].startswith("M.S. in Business Analytics"))
        self.assertIn("expected 2026", ms["subheading"])
        self.assertNotIn("expected 2026", " ".join(b["text"] for b in ms["bullets"]))

    def test_baseline_project_entries_keep_their_data_provenance(self):
        from aiapply.additional_evidence import Snapshot
        from aiapply.baseline import build
        from tests import samwise_fixture as fx
        for pid, key in ((fx.ANALYTICS, "2001"), (fx.PRODUCTION, "2002")):
            title, loc, text = fx.POSTINGS[key]
            resume, _l, _s = build(SAM, Snapshot([]), Posting(pid, title, fx.BOARD["employer"], loc, "", "", "fixture",
                                                               text))
            for sec in resume["sections"]:
                for e in sec["entries"] if sec["heading"] == "Projects" else []:
                    src = SAM.get(e["source_ref"].split(":")[1]).text
                    if "Generated" in src or "Created" in src:
                        self.assertTrue(any(b["text"].startswith(("Generated", "Created")) for b in e["bullets"]),
                                        (key, e["heading"]))

    def test_saved_misleading_passages_and_truthful_contrasts_are_recorded_exactly(self):
        cases = json.loads((REPO_ROOT / "evals/samwise_live/qualification_cases_2026-11-28.json")
                           .read_text(encoding="utf-8"))["cases"]
        corpus = ""
        for f in EV.rglob("preparer-1/drafts/*.json"):
            corpus += json.dumps(json.loads(f.read_text(encoding="utf-8"))["content"], ensure_ascii=False)
        for c in cases:
            self.assertIn(c["excerpt"], corpus, c["id"])  # exact saved spans, not reconstructions
        kinds = {c["kind"] for c in cases}
        self.assertTrue({"misleading", "truthful contrast"} <= kinds)

    def test_both_agents_are_told_the_four_qualifications(self):
        from aiapply.judge import JUDGE_INSTRUCTIONS
        from aiapply.preparer.agent import INSTRUCTIONS
        for text in (INSTRUCTIONS, JUDGE_INSTRUCTIONS):
            for phrase in ("degree still in progress", "generated, simulated, or created dataset",
                           "workplace implementation", "realized result"):
                self.assertIn(phrase, text)
        self.assertIn("nearby", INSTRUCTIONS)  # not mechanically in every bullet
        self.assertIn("ordinary professional phrasing is fine", JUDGE_INSTRUCTIONS)


class TestReplayOfSavedRuns(unittest.TestCase):
    def test_the_saved_plans_and_pairs_now_fail_before_any_review_is_bought(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("replay_checks", REPO_ROOT / "evals/samwise_live/replay_checks.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        a, p = mod.replay("analytics"), mod.replay("production")
        self.assertIn("also decide lines [3, 4, 5, 8, 9]", a["plans"][1]["now_refused_for"][0])  # analytics plan-v2
        first = a["review_requests"][0]  # the $0.017806 review of a pair citing unplanned Pinecrest lines
        self.assertEqual(first["historical_review"], "clear")
        self.assertTrue(any("does not list" in x for x in first["now_refused_before_review"]))
        prod = p["review_requests"][0]  # the $0.022031 review; the résumé cites skill-08, absent from the plan
        self.assertTrue(any("skill-08" in x for x in prod["now_refused_before_review"]))
        # closeout 2026-11-30: the granularity-only refusals ("does not decide") were removed; the substantive ones
        # above (unplanned lines, skill-08 absent from the plan) still stop these historical pairs before a review


if __name__ == "__main__":
    unittest.main()


class TestMixedCitationsFromTheDanaRun(unittest.TestCase):
    """2026-11-29 live Dana preparation: drafts cited records both whole and by line; the two refusals each named one
    rule, the model fixed one at a time, and five steps went on the gate. Now one message names both, and the check
    is reported when a draft is saved (information; the draft is saved either way)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="aiapply-mixed-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def call(self, w, tool, **args):
        return w.execute(tool, json.dumps(args))

    def test_a_whole_record_and_its_lines_may_both_be_cited(self):
        # closeout 2026-11-30: granularity alone is not refused; planned-and-not-omitted is what release requires
        w, calls = world(self.tmp)
        whole = [{"evidence_ref": f"{PV}:job-02", "decision": "include", "priority": 1, "reason": "Line work."}]
        self.assertTrue(self.call(w, "record_evidence_plan", items=whole).ok)
        mixed = json.loads(json.dumps(RESUME))
        mixed["sections"][0]["entries"][0]["bullets"].append({"text": "Ran the line.", "evidence_refs": [f"{PV}:job-02"]})
        saved = self.call(w, "save_resume_draft", **mixed)
        self.assertEqual(saved.output["plan_and_citation_check"], "consistent with your latest plan")
        omit = [{"evidence_ref": f"{PV}:job-02", "decision": "omit", "priority": 5, "reason": "Not for this job."}]
        self.assertTrue(self.call(w, "record_evidence_plan", items=omit).ok)
        again = self.call(w, "save_resume_draft", **mixed)
        self.assertNotEqual(again.output["plan_and_citation_check"], "consistent with your latest plan")