"""Rechecking answered jobs end to end through the account service (Workspace.find_jobs -> answer -> resume_job),
replaying the shapes of the 2026-11-29 live failures with SCRIPTED model outputs (tests/recheck_fixture.py).

What this proves: the software opens the exact job, supplies its saved text and the full question and answer, refuses a
decision for a different posting, accepts a supported "No" cited for an unmet requirement, saves the decision to the
intended job, shows it consistently, leaves unrelated jobs alone, keeps spending in the same session, and stops paying
for a repeated identical refusal. It does not show how a real model decides."""

import json
import os
from pathlib import Path
from unittest import mock

from aiapply.ledger import Ledger
from aiapply.live import is_active_match
from tests import recheck_fixture as fx
from tests.test_live_service import Base

SAM = "samwise-gamgee"
ENV = {"AIAPPLY_PROVIDER_FACTORY": "tests.recheck_fixture:provider",
       "AIAPPLY_SOURCES_FACTORY": "tests.recheck_fixture:sources"}
A_NO = "No. My high-rate production years were in packaging, not building complex assemblies; I designed that line."
A_YES = "Yes. I used Python at work and in school to analyze data."


class Recheck(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, ENV)
        p.start()
        self.addCleanup(p.stop)
        fx.CALLS.clear()
        self.w.find_jobs(SAM)
        mem = {m["posting_id"]: m for m in self.w.memory(SAM)}
        self.w.answer(SAM, mem[fx.ident("3001")]["clar_id"], A_NO)
        self.w.answer(SAM, mem[fx.ident("3003")]["clar_id"], A_YES)
        self.ledger = Ledger(self.app)

    def row(self, num):
        return next((r for r in self.w.rows(SAM)["rows"] if r["posting_id"] == fx.ident(num)), None)

    def recheck(self, num, plan):
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({num: plan})}):
            return self.w.resume_job(SAM, fx.ident(num))

    def trace(self, run_id):
        return json.loads((Path(self.w.run(run_id)[1]) / "trace.json").read_text(encoding="utf-8"))["timeline"]

    def requests(self, run_id):
        return [e for e in self.trace(run_id) if e.get("kind") == "tool_call"]


class TestRecheckEndToEnd(Recheck):
    def test_both_answered_jobs_start_as_ready_to_recheck_not_as_matches(self):
        for num in ("3001", "3003"):
            r = self.row(num)
            self.assertEqual(r["current_disposition"], "needs_answer")
            self.assertFalse(is_active_match(r))
            self.assertEqual({m["status"] for m in r["memory"]}, {"answered"})

    def test_the_shortest_path_opens_the_saved_job_with_its_question_and_answer_and_saves_a_supported_no(self):
        before = self.row("3004")
        spend_before = len(self.ledger.stale_reservations())
        r = self.recheck("3001", "shortest_skip")
        self.assertEqual((r["status"], r["stop_category"]), ("search_finished", "reassessed"))
        calls = self.requests(r["run_id"])
        self.assertEqual([c["tool"] for c in calls], ["get_candidate_evidence", "skip_posting"])  # 2 requests
        opening = next(e for e in self.trace(r["run_id"]) if e.get("kind") == "model_input")["content"]
        self.assertIn(fx.Q_ASSEMBLY, opening)  # the full question ...
        self.assertIn(A_NO, opening)  # ... the full answer, with its "No" ...
        self.assertIn("SAVED POSTING TEXT", opening)  # ... and the exact job's saved text
        self.assertIn(fx.R_ASSEMBLY, opening)
        # saved to the intended job, shown the same in Jobs (rows), Scout (the run's results) and History (runs)
        self.assertEqual(self.row("3001")["current_disposition"], "skipped")
        res = json.loads((Path(self.w.run(r["run_id"])[1]) / "results.json").read_text(encoding="utf-8"))
        self.assertEqual([(x["posting_id"], x["disposition"]) for x in res["results"]], [(fx.ident("3001"), "skipped")])
        hist = {h["run_id"]: h for h in self.w.history(SAM)}
        self.assertEqual(hist[r["run_id"]]["kind"], "reassessment")
        skip = next(e for e in self.trace(r["run_id"]) if e.get("tool") == "skip_posting" and e.get("kind") == "tool_call")
        cited = [ref for q in skip["arguments"]["requirements"] for ref in q["evidence_refs"]]
        self.assertTrue(any(ref.startswith("ae:") for ref in cited))  # the "No" answer is the cited evidence
        # unrelated jobs unchanged; the other answered job still waits; same session, nothing left reserved
        self.assertEqual(self.row("3004")["current_disposition"], before["current_disposition"])
        self.assertEqual(self.row("3003")["current_disposition"], "needs_answer")
        self.assertIsNone(self.row("3002"))
        self.assertEqual(len(self.ledger.stale_reservations()), spend_before)
        journeys = {x["journey_id"] for x in self.w._space().runs(SAM)}
        self.assertEqual(len(journeys), 1)

    def test_a_decision_for_a_similar_posting_is_refused_and_the_right_job_is_saved(self):
        r = self.recheck("3001", "wrong_posting_then_right")
        tl = self.trace(r["run_id"])
        refused = [e for e in tl if e.get("kind") == "observation" and e.get("tool") == "skip_posting" and not e["ok"]]
        self.assertEqual(len(refused), 1)
        self.assertIn("targeted recheck", json.dumps(refused[0]["result"]))
        self.assertIn(fx.ident("3002"), json.dumps(refused[0]["result"]))
        self.assertEqual(r["stop_category"], "reassessed")
        self.assertEqual(self.row("3001")["current_disposition"], "skipped")
        self.assertIsNone(self.row("3002"))  # nothing was persisted against the similar posting
        self.assertLessEqual(len(self.requests(r["run_id"])), 8)

    def test_a_long_exact_quote_is_accepted_and_the_recheck_decides_at_once(self):
        # 2026-12-01: an exact long excerpt is accepted (a 300-character refusal cost a full re-sent assessment), and
        # a qualifier the cited records do not show is recorded as a disclosed gap, so the first decision is recorded
        r = self.recheck("3003", "oscar_long_quote_then_fixed")
        tl = self.trace(r["run_id"])
        first = next(e for e in tl if e.get("kind") == "observation" and e.get("tool") == "recommend_posting")
        self.assertTrue(first["ok"], first["result"])
        self.assertEqual(r["stop_category"], "reassessed")
        self.assertLessEqual(len(self.requests(r["run_id"])), 3)  # well inside the 8-step limit
        row = self.row("3003")
        self.assertEqual(row["current_disposition"], "recommended")
        self.assertTrue(is_active_match(row))
        self.assertEqual(self.w.active_match_count(SAM), 1)

    def test_a_repeated_identical_refusal_stops_after_the_second_request(self):
        r = self.recheck("3001", "repeat_identical")
        self.assertEqual(r["stop_reason"], "repeated_invalid_action")
        self.assertEqual(len(self.requests(r["run_id"])), 3)  # evidence + the refused action twice; no third
        self.assertEqual(self.row("3001")["current_disposition"], "needs_answer")  # nothing saved

    def test_a_multi_stage_recheck_halts_after_a_stage_that_recorded_nothing(self):
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "repeat_identical"})}):
            out = self.w.recheck_answered_jobs(SAM, [fx.ident("3001"), fx.ident("3003")])
        self.assertTrue(out[-1].get("halted"))
        self.assertEqual(out[-1]["remaining_not_started"], [fx.ident("3003")])
        self.assertEqual([c["focus_posting"] for c in fx.CALLS if c["focus_posting"]], [fx.ident("3001")])

    def test_a_rejection_does_not_halt_the_next_recheck(self):
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "shortest_skip",
                                                                              "3003": "oscar_long_quote_then_fixed"})}):
            out = self.w.recheck_answered_jobs(SAM, [fx.ident("3001"), fx.ident("3003")])
        self.assertEqual([o.get("decision_recorded") for o in out], [True, True])
        self.assertEqual(self.row("3003")["current_disposition"], "recommended")

    def test_ordinary_discovery_may_still_inspect_and_decide_several_jobs(self):
        decided = {(r["posting_id"], r["current_disposition"]) for r in self.w.rows(SAM)["rows"]}
        self.assertIn((fx.ident("3004"), "skipped"), decided)  # the first search decided three different jobs
        self.assertEqual(len(decided), 3)


class TestEvidenceRequestForms(Recheck):
    def test_a_blank_or_the_profile_version_returns_all_records(self):
        from aiapply.candidates import get_candidate
        from aiapply.scout.tools import ScoutWorld
        prof = get_candidate(SAM).profile
        w = ScoutWorld(profile=prof, postings={}, employers=[], history={}, discovery=True)
        for ids in ([""], [prof.version], []):
            out = w.execute("get_candidate_evidence", json.dumps({"evidence_ids": ids}))
            self.assertTrue(out.ok, ids)
            self.assertEqual(len(out.output["records"]), len(prof.records))
        self.assertFalse(w.execute("get_candidate_evidence", json.dumps({"evidence_ids": ["job-99"]})).ok)
