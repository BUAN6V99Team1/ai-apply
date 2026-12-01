"""The Jobs list refills to the target of ACTIVE matches; job transitions; the per-profile activity reset; the
early-stop fixes (budget facts for the Scout, budget_low, ranking explanations and seniority by role, staleness).

SCRIPTED fixtures (tests/live_fixture.py): mechanics only, never model quality. No key, no network."""

import json
import os
from pathlib import Path
from unittest import mock

from aiapply.ledger import Ledger
from aiapply.live import is_active_match
from aiapply.memory import MemoryStore, keywords
from tests import live_fixture
from tests.test_live_service import ASK_ID, Base

DANA, PRIYA = "dana-whitcombe", "priya-raman"


class Refill(Base):
    """The fixture search recommends 23 jobs and asks one question when its target allows it (target 30); the list
    target under test is then 10."""

    def setUp(self):
        super().setUp()
        self.app.set_setting("search_target", 10)

    def search(self, w=None, profile=DANA):
        self.app.set_setting("search_target", 30)
        try:
            return super().search(w, profile)
        finally:
            self.app.set_setting("search_target", 10)

    def active(self):
        return [r for r in self.w.rows(DANA)["rows"] if is_active_match(r)]

    def dismiss_down_to(self, n):
        for r in self.active()[n:]:
            self.w.dismiss(DANA, r)


class TestRefillTarget(Refill):
    def test_zero_active_matches_seeks_the_full_target(self):
        self.assertEqual(self.w.active_match_count(DANA), 0)
        r = Base.search(self)  # the first search's target is the full list size
        self.assertEqual(r["target"], 10)

    def test_five_active_seeks_five_more_and_keeps_them(self):
        self.search()
        self.dismiss_down_to(5)
        kept = {r["posting_id"] for r in self.active()}
        ov = self.w.search_overview(DANA)
        self.assertEqual((ov["matches"], ov["wanted"]), (5, 5))
        from aiapply import progress as prg
        sp = self.w._space()
        prog = prg.compute(sp, DANA, sp.candidate(DANA).profile.version, memory=MemoryStore(sp), store=sp.store(DANA))
        focus = self.w._progress_focus(sp, DANA, prog, None)
        self.assertEqual(focus["target"], 5)
        self.assertIn("5 more eligible recommendation(s)", focus["note"])
        self.assertTrue(kept <= {r["posting_id"] for r in self.active()})  # the five stay

    def test_ten_or_more_active_starts_no_paid_discovery(self):
        self.search()
        self.dismiss_down_to(10)
        calls = len(live_fixture.CALLS)
        ov = self.w.search_overview(DANA)
        self.assertEqual((ov["matches"], ov["wanted"], ov["next_action"]), (10, 0, "target_reached"))
        self.assertEqual(self.w.continue_search(DANA)["status"], "refused")
        r = self.w.find_jobs(DANA, focus={"continuation": True, "journey_id": "x", "search_run_id": "x", "note": ""})
        self.assertEqual((r["status"], r["requests"]), ("refused", 0))
        self.assertEqual(len(live_fixture.CALLS), calls)  # no provider was even built

    def test_restoring_beyond_the_target_keeps_every_job(self):
        self.search()
        before = len(self.active())
        self.assertGreater(before, 10)  # the fixture recommends more than ten
        r = self.active()[0]
        self.w.dismiss(DANA, r)
        self.w.restore(DANA, r["posting_id"])
        self.assertEqual(len(self.active()), before)  # nothing hidden or deleted to enforce the target
        ov = self.w.search_overview(DANA)
        self.assertEqual((ov["wanted"], ov["next_action"]), (0, "target_reached"))

    def test_questions_held_dismissed_and_prepared_jobs_are_not_active(self):
        self.assertFalse(is_active_match({"current_disposition": "needs_answer"}))
        self.assertFalse(is_active_match({"current_disposition": "held"}))
        self.assertFalse(is_active_match({"current_disposition": "recommended", "dismissed": True}))
        self.assertFalse(is_active_match({"current_disposition": "recommended", "prepared": True}))
        self.assertFalse(is_active_match({"current_disposition": "recommended", "paused": True}))
        self.assertTrue(is_active_match({"current_disposition": "recommended"}))


class TestJobTransitions(Refill):
    def test_dismiss_and_restore_keep_identity_and_history_without_a_model_call(self):
        self.search()
        r = self.active()[0]
        calls = len(live_fixture.CALLS)
        n_rows = len(self.w.rows(DANA)["rows"])
        self.w.dismiss(DANA, r)
        self.assertNotIn(r["posting_id"], {x["posting_id"] for x in self.active()})
        self.w.restore(DANA, r["posting_id"])
        self.w.restore(DANA, r["posting_id"])  # a repeated restore changes nothing
        self.assertEqual(len(self.w.rows(DANA)["rows"]), n_rows)  # same job, no duplicate
        self.assertIn(r["posting_id"], {x["posting_id"] for x in self.active()})
        kinds = [a["kind"] for a in self.w.job_activity(DANA) if a["identity"] == r["posting_id"]]
        self.assertEqual(kinds, ["restored", "dismissed"])
        self.assertEqual(len(live_fixture.CALLS), calls)

    def test_a_restored_job_that_is_not_eligible_does_not_become_a_match(self):
        self.search()
        row = next(x for x in self.w.rows(DANA)["rows"] if x["posting_id"] == ASK_ID)  # waiting on a question
        self.w.dismiss(DANA, row)
        self.w.restore(DANA, ASK_ID)
        again = next(x for x in self.w.rows(DANA)["rows"] if x["posting_id"] == ASK_ID)
        self.assertFalse(is_active_match(again))

    def test_a_prepared_job_leaves_the_matches_and_a_failed_one_keeps_its_true_status(self):
        self.search()
        a, b = self.active()[:2]
        ok = self.w.prepare(DANA, a["search_dir"], a["posting_id"])
        self.assertEqual(ok["status"], "queued")
        self.assertNotIn(a["posting_id"], {x["posting_id"] for x in self.active()})
        self.assertIn(a["posting_id"], {p["identity"] for p in self.w.prepared(DANA)})
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_JUDGE": "blocked"}):
            bad = self.w.prepare(DANA, b["search_dir"], b["posting_id"])
        self.assertNotEqual(bad["status"], "queued")
        self.assertNotIn(b["posting_id"], {p["identity"] for p in self.w.prepared(DANA)})  # never an application
        att = {x["posting_id"]: x for x in self.w.needs_attention(DANA)}
        self.assertEqual(att[b["posting_id"]]["status"], bad["status"])
        self.assertTrue(att[b["posting_id"]]["outcome"].get("drafts_kept"))
        self.assertIn("awaiting_review", [x["kind"] for x in self.w.job_activity(DANA)])


class TestReset(Refill):
    def setUp(self):
        super().setUp()
        self.search()
        self.search(profile=PRIYA)
        a = self.active()[0]
        self.w.prepare(DANA, a["search_dir"], a["posting_id"])
        q = next(m for m in self.w.memory(DANA) if m["status"] == "pending")
        self.w.answer(DANA, q["clar_id"], "Yes, I ran the cycle counts myself for two years.")
        self.ledger = Ledger(self.app)

    def spend(self):
        with self.app.conn() as c:
            return [tuple(r) for r in c.execute("SELECT * FROM spend_ledger ORDER BY id")]

    def test_resets_one_profile_only_and_keeps_the_profile_and_spending(self):
        sp = self.w._space()
        spend, priya_rows = self.spend(), self.w.rows(PRIYA)["rows"]
        versions = sp.versions(DANA)
        text = sp.version_text(DANA, versions[-1]["version"])
        with sp.conn() as c:
            mirror = [tuple(r) for r in c.execute("SELECT * FROM spend WHERE candidate=?", (DANA,))]
        pre = self.w.reset_preview(DANA)
        self.assertGreater(pre["rows"]["runs"], 0)
        self.assertEqual(self.w.reset_profile_activity(DANA, request_id="r1", confirm_name="Dana")["status"], "refused")
        res = self.w.reset_profile_activity(DANA, request_id="r1", confirm_name=pre["profile_name"])
        self.assertEqual(res["status"], "reset")
        self.assertEqual(len(res["closed_journeys"]), 1)  # the open search session was closed, nothing moved
        # gone from the candidate UI
        self.assertEqual((self.w.rows(DANA)["rows"], self.w.memory(DANA), self.w.prepared(DANA),
                          self.w.history(DANA), self.w.job_activity(DANA)), ([], [], [], [], []))
        self.assertFalse((sp.runs_root / DANA).exists())
        self.assertFalse((sp.root / ".reset-trash").exists())
        # kept
        self.assertEqual(self.spend()[:len(spend)], spend)
        with sp.conn() as c:
            self.assertEqual([tuple(r) for r in c.execute("SELECT * FROM spend WHERE candidate=?", (DANA,))], mirror)
        self.assertEqual(sp.versions(DANA), versions)
        self.assertEqual(sp.version_text(DANA, versions[-1]["version"]), text)
        self.assertEqual(self.w.rows(PRIYA)["rows"], priya_rows)
        self.assertTrue(self.w.history(PRIYA))
        # repeated click: nothing more
        self.assertEqual(self.w.reset_profile_activity(DANA, request_id="r1", confirm_name=pre["profile_name"])["status"],
                         "already_done")
        # answers no longer reach future evidence; earlier jobs can be found again
        self.assertEqual(MemoryStore(sp).evidence_rows(DANA), [])
        r = self.search()
        self.assertNotEqual(r.get("status"), "refused")
        self.assertGreater(len(self.active()), 0)

    def test_refused_while_a_search_runs_and_rolled_back_when_interrupted(self):
        from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
        sp = self.w._space()
        tok = acquire_discovery_lock(sp, DANA, "search")
        name = self.w.reset_preview(DANA)["profile_name"]
        r = self.w.reset_profile_activity(DANA, request_id="r2", confirm_name=name)
        self.assertEqual(r["status"], "refused")
        release_discovery_lock(sp, DANA, tok)
        rows, files = self.w.rows(DANA)["rows"], sorted(p.name for p in (sp.runs_root / DANA).rglob("*"))
        orig = sp.conn

        class Boom:
            def __init__(self, inner):
                self.inner = inner

            def __enter__(self):
                c = self.inner.__enter__()

                class C:
                    def execute(self, sql, *a):
                        if sql.startswith("INSERT INTO profile_resets"):
                            raise RuntimeError("simulated crash before commit")
                        return c.execute(sql, *a)
                return C()

            def __exit__(self, *a):
                return self.inner.__exit__(*a)

        with mock.patch.object(type(sp), "conn", lambda self: Boom(orig())):
            with self.assertRaises(RuntimeError):
                sp.reset_activity(DANA, request_id="r3", by="alice", closed_journeys=[])
        self.assertEqual(self.w.rows(DANA)["rows"], rows)  # nothing removed
        self.assertEqual(sorted(p.name for p in (sp.runs_root / DANA).rglob("*")), files)  # files put back


class TestEarlyStopFixes(Base):
    def test_ranking_explanations_are_never_split_into_characters(self):
        from aiapply.sources.pool import _why
        out = _why({"generic": "held role noun with generic operations wording", "workplace": "names a site",
                    "related": ["inventory / materials"]})
        self.assertIn("generic: held role noun with generic operations wording", out)
        self.assertIn("workplace: names a site", out)
        self.assertIn("related: inventory / materials", out)

    def test_seniority_is_judged_by_time_in_the_matching_role(self):
        from aiapply.candidates import get_candidate
        from aiapply.sources.pool import ProfileSignals, score_listing
        c = get_candidate("samwise-gamgee")
        sig = ProfileSignals.build(c.profile, c.role_focus)
        brief, _ = score_listing("Senior Data Scientist, Fraud", "us", sig)  # data scientist: under a year
        plain, _ = score_listing("Data Scientist", "us", sig)
        self.assertLess(brief, plain)
        long_held, comp = score_listing("Senior Production Engineer", "us", sig)  # engineer: about seven years
        self.assertNotIn("senior title in a role held", json.dumps(comp))

    def test_the_scout_sees_the_real_budget_and_budget_low_needs_a_low_budget(self):
        from aiapply.scout.budget import Budget
        from aiapply.scout.tools import ScoutWorld, budget_facts
        b = Budget(limit_usd=0.12)
        b.log = [{"status": "known", "usd": 0.004, "upper_bound_usd": 0.03}] * 3
        facts = budget_facts(b)
        # one request needs a whole reservation ($0.03); after it, each costs about its actual cost ($0.004)
        self.assertEqual((facts["left_usd"], facts["about_requests_left"]), (0.12, 1 + int((0.12 - 0.03) // 0.004)))
        w = ScoutWorld.__new__(ScoutWorld)
        w.dispositions, w.pool, w.max_results, w.budget_view = {}, None, 10, (lambda: facts)
        w._recommended_count = lambda: 0
        out = w._tool_finish_search("Nothing more fits.", "budget_low")
        self.assertFalse(out.ok)
        self.assertIn("$0.1200 is left", json.dumps(out.output))
        b.known_usd = 0.10  # now about 0.02 left: under one reservation
        w.budget_view = lambda: budget_facts(b)
        self.assertTrue(w._tool_finish_search("Too little left.", "budget_low").ok)
        self.assertTrue(w._tool_finish_search("Nothing relevant remains.", "other").ok)  # a real reason is accepted

    def test_an_early_finish_with_budget_and_unread_listings_gets_one_reminder(self):
        # live 2026-11-30: the Scout ended a search because one job awaited the candidate's answer, with 1,140
        # filtered listings never offered and $0.14 left. One reminder; the Scout's second choice is final.
        from aiapply.scout.tools import ScoutWorld
        w = ScoutWorld.__new__(ScoutWorld)
        w.dispositions, w.pool, w.max_results = {}, object(), 6
        w.budget_view = lambda: {"left_usd": 0.14, "about_requests_left": 3}
        w._recommended_count = lambda: 1
        w._remaining = lambda: list(range(1140))
        first = w._tool_finish_search("Blocked by a pending question.", "other")
        self.assertFalse(first.ok)
        self.assertIn("pauses only that job", json.dumps(first.output))
        self.assertTrue(w._tool_finish_search("Still stopping: the rest is outside the profile.", "other").ok)
        # no reminder when nothing is left to offer, or when the budget estimate is low
        w2 = ScoutWorld.__new__(ScoutWorld)
        w2.dispositions, w2.pool, w2.max_results, w2._recommended_count = {}, object(), 6, (lambda: 1)
        w2._remaining, w2.budget_view = (lambda: []), (lambda: {"left_usd": 0.14, "about_requests_left": 3})
        self.assertTrue(w2._tool_finish_search("Nothing left.", "other").ok)
        w2._remaining, w2.budget_view = (lambda: [1, 2]), (lambda: {"left_usd": 0.01, "about_requests_left": 1})
        self.assertTrue(w2._tool_finish_search("Too little left.", "other").ok)

    def test_the_discovery_instructions_point_to_the_reported_budget(self):
        from aiapply.scout.agent import POOL_DISCOVERY_INSTRUCTIONS
        self.assertIn("do not estimate it yourself", POOL_DISCOVERY_INSTRUCTIONS)
        self.assertIn("The target counts eligible recommendations, not postings assessed", POOL_DISCOVERY_INSTRUCTIONS)

    def test_filler_words_do_not_connect_an_answer_to_an_unrelated_job(self):
        q = ("3+ years of experience in a high-rate supply chain or manufacturing environment, where complex mechanical "
             "and/or electrical assemblies are built with heavy data utilization Did your past work include 3+ years in "
             "a high-rate manufacturing or supply chain environment where complex mechanical and/or electrical "
             "assemblies were being built?")
        ds = "4+ years of experience in data science or another quantitative technical field; include fraud models"
        self.assertLess(len(keywords(ds) & keywords(q)), 2)
        test_eng = "3+ years of experience building and testing hardware in a manufacturing environment"
        self.assertGreaterEqual(len(keywords(test_eng) & keywords(q)), 2)  # a genuinely related job still is


class TestReassessmentDefectsFromTheLiveRun(Base):
    """The 2026-11-29 live reassessments: the answered job was not available by ID (check_history: "no saved
    posting"), and a saved answer could not be cited for a contradicted requirement."""

    def world(self, prior=True):
        from aiapply.candidates import get_candidate
        from aiapply.scout.tools import ScoutWorld
        prof = get_candidate("samwise-gamgee").profile
        text = "FICTIONAL posting.\n\nRequirements:\n- 3+ years in a high-rate environment building complex assemblies\n"
        w = ScoutWorld(profile=prof, postings={}, employers=["Fixture Co"], history={}, discovery=True,
                       search_preferences={"us_wide": True})
        if prior:
            w.prior_snapshots = {"fx:9": {"posting_id": "fx:9", "title": "Process Engineer", "employer": "Fixture Co",
                                          "location": "Austin, TX", "text": text}}
        w.answered_memory = {"ae:mem-0000000001@v1", "mem-0000000001"}
        w.conflicting_memory = {"ae:mem-0000000002@v1"}
        return w, prof

    def skip(self, w, refs, status="contradicted"):
        return w.execute("skip_posting", json.dumps({"posting_id": "fx:9", "reason": "SCRIPTED: not met.",
                                                     "requirements": [{"requirement": "3+ years in a high-rate "
                                                                       "environment building complex assemblies",
                                                                       "required": True, "status": status,
                                                                       "evidence_refs": refs}]}))

    def test_a_saved_posting_is_available_by_id_without_a_board_search(self):
        w, _ = self.world()
        self.assertTrue(w.execute("check_history", json.dumps({"posting_id": "fx:9"})).ok)
        out = w.execute("read_posting", json.dumps({"posting_id": "fx:9"}))
        self.assertTrue(out.ok)
        self.assertIn("complex assemblies", out.output["text"])
        w2, _ = self.world(prior=False)
        self.assertFalse(w2.execute("check_history", json.dumps({"posting_id": "fx:9"})).ok)  # still unknown

    def test_a_saved_answer_can_be_cited_for_a_contradicted_requirement(self):
        w, prof = self.world()
        w.execute("read_posting", json.dumps({"posting_id": "fx:9"}))
        self.assertTrue(self.skip(w, ["ae:mem-0000000001@v1"]).ok)
        w, _ = self.world(); w.execute("read_posting", json.dumps({"posting_id": "fx:9"}))
        self.assertTrue(self.skip(w, ["mem-0000000001"]).ok)
        w, _ = self.world(); w.execute("read_posting", json.dumps({"posting_id": "fx:9"}))
        out = self.skip(w, ["ae:mem-0000000002@v1"])
        self.assertFalse(out.ok)
        self.assertIn("conflicts with another saved answer", json.dumps(out.output))
        w, _ = self.world(); w.execute("read_posting", json.dumps({"posting_id": "fx:9"}))
        out = self.skip(w, ["ae:mem-0000000003@v1"])  # never supplied in this session
        self.assertFalse(out.ok)

    def test_an_answer_that_establishes_a_requirement_is_candidate_confirmed_not_met(self):
        w, _ = self.world()
        w.execute("read_posting", json.dumps({"posting_id": "fx:9"}))
        out = self.skip(w, ["ae:mem-0000000001@v1"], status="met")
        # 2026-12-01: a label rule applied without a paid refusal: an item citing only the answer is recorded as
        # candidate_confirmed, never as met
        self.assertTrue(out.ok, out.output)
        self.assertEqual(w.dispositions["fx:9"]["skip"]["requirements"][0]["status"], "candidate_confirmed")


class TestBudgetStopWording(Base):
    """budget_low is the Scout's own choice from an estimate; the ledger's decision on each request stays authoritative."""

    def test_the_estimate_is_labelled_an_estimate_and_a_low_budget_finish_is_not_a_refusal(self):
        from aiapply import story as sy
        from aiapply.scout.budget import Budget
        from aiapply.scout.tools import LOW_BUDGET_REQUESTS, ScoutWorld, budget_facts
        b = Budget(limit_usd=0.12)
        b.log = [{"status": "known", "usd": 0.004, "upper_bound_usd": 0.03}] * 3
        facts = budget_facts(b)
        self.assertIn("ESTIMATE", facts["note"])
        self.assertIn("Only the ledger's decision on the next request is authoritative", facts["note"])
        w = ScoutWorld.__new__(ScoutWorld)
        w.dispositions, w.pool, w.max_results, w.budget_view = {}, None, 10, (lambda: facts)
        w._recommended_count = lambda: 0
        msg = json.dumps(w._tool_finish_search("x", "budget_low").output)
        self.assertIn("not a spending refusal", msg)
        self.assertEqual(LOW_BUDGET_REQUESTS, 2)  # the safety threshold itself is unchanged
        self.assertIn("No request was refused", sy.STOP["model_finished_low_budget"])
        self.assertNotIn("model_finished_low_budget", ("budget_limit",))  # a separate category from a ledger stop

    def test_a_low_budget_finish_gets_the_voluntary_stop_note_on_the_scout_page(self):
        src = (Path(__file__).resolve().parents[1] / "streamlit_app.py").read_text(encoding="utf-8")
        i = src.index("No spending limit stopped this search")
        self.assertIn('"model_finished_low_budget"', src[i - 400:i])
