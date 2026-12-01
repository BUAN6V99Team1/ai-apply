"""Light discovery (discovery-2026-12-01), offline: decisions without per-requirement audits, travel and eligibility
conditions asked in the posting's own words, saved answers reused only at the same scope, unambiguous answers applied
without a model call, and the hand-over to preparation. SCRIPTED doubles with the real tools; no model, no network."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.candidates import get_candidate
from aiapply.live import Workspace, is_active_match
from aiapply.postings import Posting
from aiapply.scout import light
from aiapply.scout.tools import ScoutWorld
from tests import light_fixture

PW = "correct horse battery"
DANA = get_candidate("dana-whitcombe")
TRAVEL = "Ability to travel up to 25% of the time to distribution centers."
CURRENT = "Must currently hold an active U.S. Secret security clearance."


def world(text, pid="fx:1"):
    w = ScoutWorld(profile=DANA.profile, postings={pid: Posting(pid, "Operations Analyst", "Fixture Co", "Columbus, OH",
                                                                "", "", "fixture", text)},
                   employers=["Fixture Co"], history={}, discovery=True, light=True)
    w.posting_snapshots[pid] = {"posting_id": pid, "title": "Operations Analyst", "employer": "Fixture Co", "text": text}
    w.light_shown.add(pid)
    return w


def rec(w, pid="fx:1", **kw):
    d = {"posting_id": pid, "decision": "recommend", "fit_strength": "reasonable",
         "reason": "Operations analytics with SQL (job-01).", "evidence_ids": ["job-01"],
         "apparent_gaps": ["Green Belt"], "to_confirm": [], "question": None, "condition": None,
         "other_blockers": [], **kw}
    return w.execute("record_decisions", json.dumps({"decisions": [d], "why": "x"}))


POSTING = "FICTIONAL.\n\nRequirements:\n- 2+ years of operations analytics.\n- SQL.\n"


class TestDecisions(unittest.TestCase):
    def test_a_recommendation_is_a_labelled_discovery_estimate_without_requirement_audits(self):
        w = world(POSTING)
        out = rec(w)
        self.assertTrue(out.ok, out.output)
        b = w.dispositions["fx:1"]["brief"]
        self.assertEqual((b["assessment_level"], b["requirements"], b["fit_strength"]), ("discovery", [], "reasonable"))
        self.assertIn("Requirements were not checked one by one", b["assessment_note"])
        self.assertEqual(b["gaps"], ["Green Belt"])

    def test_strong_with_apparent_gaps_is_recorded_as_reasonable(self):
        w = world(POSTING)
        rec(w, fit_strength="strong")  # the default decision lists one apparent gap
        self.assertEqual(w.dispositions["fx:1"]["brief"]["fit_strength"], "reasonable")
        w2 = world(POSTING)
        rec(w2, fit_strength="strong", apparent_gaps=[])
        self.assertEqual(w2.dispositions["fx:1"]["brief"]["fit_strength"], "strong")

    def test_a_refused_decision_does_not_block_the_others(self):
        w = world(POSTING)
        w.posting_snapshots["fx:2"] = {"posting_id": "fx:2", "title": "T", "employer": "E", "text": POSTING}
        w.light_shown.add("fx:2")
        bad = {"posting_id": "fx:2", "decision": "recommend", "fit_strength": "reasonable", "reason": "x",
               "evidence_ids": [], "apparent_gaps": [], "to_confirm": [], "question": None, "condition": None,
               "other_blockers": []}
        good = {**bad, "posting_id": "fx:1", "evidence_ids": ["job-01"]}
        out = w.execute("record_decisions", json.dumps({"decisions": [bad, good], "why": "x"}))
        self.assertTrue(out.ok)
        self.assertEqual([r["accepted"] for r in out.output["results"]], [False, True])
        self.assertIn("record ID", out.output["results"][0]["problems"][0])

    def test_a_posting_not_shown_cannot_be_decided(self):
        w = world(POSTING)
        self.assertFalse(rec(w, pid="fx:9").ok)


class TestConditions(unittest.TestCase):
    def test_a_required_travel_line_becomes_a_question_with_its_scope(self):
        w = world(POSTING + f"- {TRAVEL}\n")
        out = rec(w)
        self.assertEqual(out.output["results"][0]["recorded"], "needs_answer")
        q = w.dispositions["fx:1"]["question"]["question"]
        self.assertIn("25%", q)
        self.assertEqual(w.dispositions["fx:1"]["brief"]["fit_strength"], "reasonable")  # kept for the answer

    def test_travel_in_a_duty_or_preferred_line_is_not_asked(self):
        w = world(POSTING + f"\nPreferred:\n- {TRAVEL}\n")
        self.assertEqual(rec(w).output["results"][0]["recorded"], "recommended")

    def test_a_saved_yes_at_the_same_or_a_higher_scope_is_reused(self):
        w = world(POSTING + f"- {TRAVEL}\n")
        w.answer_items["ae:m1@v1"] = {"question": "Are you willing to travel up to 30% of the time?", "answer": "Yes",
                                      "ref": "ae:m1@v1", "status": "answered"}
        out = rec(w)
        self.assertEqual(out.output["results"][0]["recorded"], "recommended")
        self.assertEqual(w.dispositions["fx:1"]["brief"]["conditions_resolved"][0]["kind"], "travel")

    def test_a_yes_at_a_lower_scope_or_a_licence_does_not_cover_travel(self):
        for q, a in (("Are you willing to travel up to 10% of the time?", "Yes"),
                     ("Do you have a valid driver's license?", "Yes")):
            w = world(POSTING + f"- {TRAVEL}\n")
            w.answer_items["ae:m1@v1"] = {"question": q, "answer": a, "ref": "ae:m1@v1", "status": "answered"}
            self.assertEqual(rec(w).output["results"][0]["recorded"], "needs_answer", q)

    def test_eligibility_to_obtain_does_not_cover_a_clearance_held_now(self):
        cond = {"kind": "legal", "line": CURRENT}
        self.assertFalse(light.answer_covers(cond, "Are you eligible to obtain a Secret clearance?", "Yes"))
        self.assertTrue(light.answer_covers(cond, "Do you currently hold an active Secret clearance?", "Yes"))
        self.assertTrue(light.answer_covers(cond, light.question_for(cond), "Yes."))

    def test_unambiguous_yes(self):
        for a in ("Yes", "Yes, I am willing to travel.", "TEST ANSWER (synthetic): Yes", "I can."):
            self.assertTrue(light.unambiguous_yes(a), a)
        for a in ("Yes, but only 10%", "No", "Maybe", "Yes, occasionally", ""):
            self.assertFalse(light.unambiguous_yes(a), a)
        self.assertFalse(light.unambiguous_yes("Yes", restriction="only within Ohio"))


class TestVariety(unittest.TestCase):
    def test_prospects_rotate_across_the_candidates_fields_with_rank_inside_each(self):
        from aiapply.sources.pool import Candidate
        cands = [Candidate(f"p{i}", f"E{i % 5}", f"T{i}", "", "us", 100 - i, [], {"occupation": [g]})
                 for i, g in enumerate(["ds"] * 8 + ["it", "ops", "it"])]
        picked = light.varied(cands, 4)
        self.assertEqual([c.identity for c in picked], ["p0", "p8", "p9", "p1"])  # ds, it, ops, then ds by rank
        self.assertLessEqual(max(sum(1 for c in picked if c.employer == e) for e in {c.employer for c in picked}), 2)


class TestInstructions(unittest.TestCase):
    def test_light_sessions_get_the_light_tools(self):
        from aiapply.scout.agent import instructions_for
        w = world(POSTING)
        w.pool = object()
        text, tools = instructions_for(w)
        names = [t["name"] for t in tools]
        self.assertIn("DISCOVERY", text)
        self.assertEqual(set(names), {"next_prospects", "record_decisions", "get_candidate_evidence", "read_posting",
                                      "finish_search"})
        self.assertNotIn("recommend_posting", names)


class TestService(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.light_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.light_fixture:sources", AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-light-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.set_setting("paid_enabled", True)
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        light_fixture.CALLS.clear()
        saved = dict(light_fixture.PLAN)
        self.addCleanup(lambda: (light_fixture.PLAN.clear(), light_fixture.PLAN.update(saved)))

    def only_inventory(self):  # the scripted Scout skips everything but the travel posting's title
        from tests.pool_fixture import TITLES
        light_fixture.PLAN["skip_titles"] = [t for t in TITLES if t != "Inventory Analyst"]

    def search(self):
        return self.w.find_more("dana-whitcombe", request_id=os.urandom(4).hex())

    def test_a_click_shows_plausible_jobs_as_discovery_matches_and_asks_about_travel(self):
        r = self.search()
        self.assertNotEqual(r.get("status"), "refused", r)
        rows = self.w.rows("dana-whitcombe")["rows"]
        matches = [x for x in rows if is_active_match(x)]
        self.assertGreaterEqual(len(matches), 3)
        self.assertTrue(all(x["assessment_level"] == "discovery" for x in rows))
        self.assertTrue(all(x["current_disposition"] != "held" for x in rows))  # nothing held for missing audits
        self.assertLessEqual(len(matches), 10)  # never past the target; the rest stays in the backlog
        n_requests = len(light_fixture.CALLS[0]["provider"].requests)
        self.assertLessEqual(n_requests, 6)  # several decisions per request
        self.only_inventory()
        self.w.dismiss("dana-whitcombe", matches[0])
        self.search()
        rows = self.w.rows("dana-whitcombe")["rows"]
        travel = [x for x in rows if x["posting_id"].endswith(f":{light_fixture.TRAVEL_ID}")]
        self.assertEqual(travel[0]["current_disposition"], "needs_answer")
        self.assertIn("25%", travel[0]["question"])
        self.assertTrue([x for x in rows if x["current_disposition"] == "skipped"])

    def test_a_plain_yes_resolves_the_travel_job_without_a_model_call_and_it_can_be_prepared(self):
        self.only_inventory()
        self.search()
        rows = self.w.rows("dana-whitcombe")["rows"]
        job = next(x for x in rows if x["posting_id"].endswith(f":{light_fixture.TRAVEL_ID}"))
        mem = next(m for m in job["memory"] if m["status"] == "pending")
        self.w.answer("dana-whitcombe", mem["clar_id"], "TEST ANSWER (synthetic): Yes")
        calls = len(light_fixture.CALLS)
        r = self.w.resume_job("dana-whitcombe", job["posting_id"])
        self.assertEqual((r["status"], r["requests"], r["mechanism"]),
                         ("resolved", 0, "answer applied without a model call"))
        self.assertEqual(len(light_fixture.CALLS), calls)  # no provider was even built
        self.assertIn("25%", r["explanation"])
        now = next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["posting_id"] == job["posting_id"])
        self.assertEqual(now["current_disposition"], "recommended")
        self.assertTrue(is_active_match(now))
        self.assertEqual(now["corrections"][-1]["source"], "answer applied (no model call)")
        prep = self.w.prepare("dana-whitcombe", now["search_dir"], job["posting_id"])
        self.assertEqual(prep.get("status"), "queued", prep.get("detail"))  # preparation runs from the light brief
        handoff = next(e for e in json.loads((Path(self.w.run(prep["run_id"])[1]) / "trace.json").read_text(
            encoding="utf-8"))["timeline"] if e.get("kind") == "handoff")
        self.assertEqual(handoff["brief"]["assessment_level"], "discovery")
        self.assertIn("Requirements were not checked one by one", handoff["brief"]["assessment_note"])
        self.assertEqual(handoff["brief"]["unresolved_gaps"], ["Lean Six Sigma Green Belt (preferred)"])

    def test_a_hedged_answer_goes_to_a_light_model_recheck(self):
        self.only_inventory()
        self.search()
        rows = self.w.rows("dana-whitcombe")["rows"]
        job = next(x for x in rows if x["posting_id"].endswith(f":{light_fixture.TRAVEL_ID}"))
        mem = next(m for m in job["memory"] if m["status"] == "pending")
        self.w.answer("dana-whitcombe", mem["clar_id"], "Yes, but only within Ohio")
        r = self.w.resume_job("dana-whitcombe", job["posting_id"])
        self.assertNotEqual(r.get("mechanism"), "answer applied without a model call")
        self.assertEqual(light_fixture.CALLS[-1]["focus"], job["posting_id"])  # the Scout decided it
        now = next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["posting_id"] == job["posting_id"])
        self.assertEqual(now["current_disposition"], "recommended")  # the answered question is not asked again
        self.assertTrue(any("only within Ohio" in c for c in now["to_confirm"]))

    def test_the_scout_page_explains_a_light_decision(self):
        from aiapply import story as sy
        r = self.search()
        d = Path(self.w.run(r["run_id"])[1])
        trace = json.loads((d / "trace.json").read_text(encoding="utf-8"))
        rows = self.w.rows("dana-whitcombe")["rows"]
        job = sy.job_decision(trace["timeline"], rows[0]["posting_id"])
        self.assertEqual(job["verb"], "recommended")
        self.assertIn("discovery decision", sy.scout_basis(job, []))
        stages = " ".join(sy.search_stages(trace["outcome"]) or [])
        self.assertIn("Ranked against your whole profile", stages)
        self.assertNotIn("requirement-by-requirement", stages)

    def test_a_second_click_adds_different_jobs_and_never_repeats(self):
        self.search()
        first = {x["posting_id"] for x in self.w.rows("dana-whitcombe")["rows"]}
        self.search()
        ids = [x["posting_id"] for x in self.w.rows("dana-whitcombe")["rows"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(first <= set(ids))


if __name__ == "__main__":
    unittest.main()


class TestRuleBasedDocumentsKeepConditionsOut(unittest.TestCase):
    """Live 2026-12-01 (prep-20261201T055958Z-f77730): a labelled synthetic "Yes" to a travel question was printed as
    a line of the rule-based résumé. Condition answers and labels never become résumé content."""

    def test_a_labelled_bare_yes_is_not_a_statement(self):
        from aiapply.baseline import answer_verdict
        stmt, why = answer_verdict("TEST ANSWER (synthetic, written for verification only): Yes")
        self.assertIsNone(stmt)
        self.assertIn("bare answer", why)

    def test_answers_to_travel_and_eligibility_questions_are_conditions(self):
        from aiapply.baseline import _CONDITION_Q
        for q in ("This job states: “Ability to travel up to 10% of the time.” Are you willing and able to travel as stated?",
                  "Are you a U.S. person?", "Can you obtain a Secret clearance?"):
            self.assertTrue(_CONDITION_Q.search(q), q)
        self.assertFalse(_CONDITION_Q.search("Have you used NetSuite for inventory reconciliation?"))
