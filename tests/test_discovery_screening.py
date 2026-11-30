"""Staged discovery screening (discovery-screening-2026-11-29), offline: rule ranking by occupation, listing screening,
batched reads, screening skips that must be consistent with their own posting, finalists that still need the full
assessment, persistence across sessions, and the frozen development checks (evals/discovery_coverage/).

The contrast cases' expected outcomes were written before the implementation (contrast_cases.json). SCRIPTED plans
(tests/screening_fixture.py) exercise the mechanics through the account service; they are not model decisions."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest import mock
import unittest

from aiapply.candidates import get_candidate
from aiapply.scout.tools import ScoutWorld
from aiapply.sources.pool import ProfileSignals, score_listing
from tests import screening_fixture as fx
from tests.test_live_service import Base

REPO = Path(__file__).resolve().parents[1]
CASES = {c["id"]: c for c in json.loads((REPO / "evals/discovery_coverage/contrast_cases.json").read_text(encoding="utf-8"))["cases"]}
SAM = get_candidate("samwise-gamgee")
ENV = {"AIAPPLY_PROVIDER_FACTORY": "tests.screening_fixture:provider",
       "AIAPPLY_SOURCES_FACTORY": "tests.screening_fixture:sources"}


def world_with(texts: dict[str, str]) -> ScoutWorld:
    """A discovery world with postings already read (their saved text supplied)."""
    from aiapply.postings import Posting as P
    postings = {pid: P(pid, "Fixture role", "Fixture Co", "Dallas, TX", "Full-time", "2026-11-29", "fixture", t)
                for pid, t in texts.items()}
    w = ScoutWorld(profile=SAM.profile, postings=postings, employers=[], history={}, discovery=True)
    for pid, t in texts.items():
        w.read_postings.add(pid)
        w.posting_snapshots[pid] = {"posting_id": pid, "text": t}
    return w


def gap(pid: str, quote: str, status: str = "not_established", refs=None) -> dict:
    return {"posting_id": pid, "verdict": "clear_gap", "requirement_quote": quote, "evidence_status": status,
            "evidence_refs": refs or [], "reason": "SCRIPTED test."}


def screen(w: ScoutWorld, decisions: list) -> dict:
    return w.execute("screen_postings", json.dumps({"decisions": decisions})).output


class TestContrastCases(unittest.TestCase):
    def test_c1_seniority_by_occupation_not_total_career(self):
        sig = ProfileSignals.build(SAM.profile, SAM.role_focus)
        comp = {t: score_listing(t, "us", sig)[1] for t in CASES["c1-senior-by-occupation"]["input"]["titles"]}
        self.assertNotIn("seniority", comp["Senior Production Engineer"])
        self.assertIn("seniority", comp["Senior Data Scientist"])
        self.assertIn("seniority", comp["Senior Mechanical Engineer"])

    def _one(self, case_id: str) -> dict:
        c = CASES[case_id]
        w = world_with({"p1": c["posting"]})
        return screen(w, [gap("p1", c["gap_quote"])])["results"][0], w

    def test_c2_a_named_mandatory_system_is_a_clear_gap(self):
        r, w = self._one("c2-named-mandatory-tool")
        self.assertTrue(r["accepted"], r)
        rec = w.dispositions["p1"]
        self.assertEqual((rec["disposition"], rec["skip"]["screening"]), ("skipped", "clear_gap"))
        self.assertEqual(rec["skip"]["requirements"][0]["requirement"], CASES["c2-named-mandatory-tool"]["gap_quote"])

    def test_c3_a_preferred_item_is_not_a_clear_gap(self):
        r, w = self._one("c3-preferred-not-a-gap")
        self.assertFalse(r["accepted"])
        self.assertIn("preferred", json.dumps(r))
        self.assertNotIn("p1", w.dispositions)

    def test_c4_a_duty_is_not_a_required_qualification(self):
        r, _ = self._one("c4-duty-not-a-gap")
        self.assertFalse(r["accepted"])
        self.assertIn("job duty", json.dumps(r))

    def test_c5_a_quote_that_drops_the_alternative_is_refused(self):
        r, _ = self._one("c5-alternative-kept")
        self.assertFalse(r["accepted"])
        self.assertIn("alternative", json.dumps(r))
        whole = "Bachelor's degree in Industrial Engineering or equivalent practical experience"
        w = world_with({"p1": CASES["c5-alternative-kept"]["posting"]})
        self.assertTrue(screen(w, [gap("p1", whole)])["results"][0]["accepted"])

    def test_c7_one_postings_quote_cannot_decide_another(self):
        w = world_with({"a": CASES["c2-named-mandatory-tool"]["posting"], "b": CASES["c4-duty-not-a-gap"]["posting"]})
        out = screen(w, [gap("b", CASES["c2-named-mandatory-tool"]["gap_quote"]),  # a's requirement, cited for b
                         {"posting_id": "a", "verdict": "finalist", "requirement_quote": None, "evidence_status": None,
                          "evidence_refs": [], "reason": "worth checking"}])
        res = {r["posting_id"]: r for r in out["results"]}
        self.assertFalse(res["b"]["accepted"])
        self.assertIn("is not in the text of b", json.dumps(res["b"]))
        self.assertTrue(res["a"]["accepted"])
        self.assertEqual(w.dispositions, {})  # a finalist is not a decision; nothing leaked to b
        self.assertEqual(out["finalists_not_yet_decided"], ["a"])

    def test_unread_postings_and_contradicted_without_refs_are_refused(self):
        w = world_with({"p1": CASES["c2-named-mandatory-tool"]["posting"]})
        out = screen(w, [gap("zz", "anything at all here")])
        self.assertIn("has not been read", json.dumps(out))
        out = screen(w, [gap("p1", CASES["c2-named-mandatory-tool"]["gap_quote"], status="contradicted")])
        self.assertIn("must cite", json.dumps(out))


class Screening(Base):
    def setUp(self):
        super().setUp()
        p = mock.patch.dict(os.environ, ENV)
        p.start()
        self.addCleanup(p.stop)
        fx.CALLS.clear()
        fx.PLAN.update(investigate_max=8, recommend=True, finish="no_relevant_candidates_remain")

    def run_dir(self, run_id):
        return Path(self.w.run(run_id)[1])

    def outcome(self, run_id):
        return json.loads((self.run_dir(run_id) / "results.json").read_text(encoding="utf-8"))["outcome"]

    def timeline(self, run_id):
        return json.loads((self.run_dir(run_id) / "trace.json").read_text(encoding="utf-8"))["timeline"]


class TestStagedFlowThroughTheService(Screening):
    def test_counts_dispositions_and_compaction(self):
        r = self.w.find_jobs("samwise-gamgee")
        o = self.outcome(r["run_id"])
        sc = o["screening"]
        self.assertEqual(sc["fetched"], 60)
        self.assertEqual(sc["rule_screened"], 58)  # two listings outside the U.S.
        self.assertGreaterEqual(sc["rule_passed"], sc["shown_to_model"])
        self.assertLess(sc["rule_passed"], sc["rule_screened"])  # plainly unrelated titles never reach the model
        self.assertEqual(sc["model_screened"], sc["shown_to_model"])  # every shown row got an explicit verdict
        self.assertEqual(sc["read_in_full"], 8)
        self.assertGreaterEqual(sc["model_verdicts"]["investigate_first"], 8)  # 8 rows; a row's same-title openings share it
        self.assertGreater(sc["model_verdicts"]["clearly_outside_scope"], 0)
        self.assertEqual(sc["assessed"], 8)
        self.assertGreater(sc["screening_skips"]["clear_gap"], 0)
        self.assertEqual(sc["full_assessments"], 8 - sc["screening_skips"]["clear_gap"])
        self.assertEqual(sc["employers_screened"], 3)
        rows = {x["posting_id"]: x for x in self.w.rows("samwise-gamgee")["rows"]}
        for pid, x in rows.items():  # each decision is saved to its own job
            self.assertEqual(x["current_disposition"], "skipped" if fx.shape_of(pid) == "gap" else "recommended", pid)
        self.assertEqual(len(rows), 8)  # set-aside and possible listings are not job decisions
        tl = self.timeline(r["run_id"])
        self.assertTrue(any(e.get("kind") == "context_compaction" and "screen_characters_before" in e for e in tl))
        self.assertTrue(any(e.get("kind") == "context_compaction" and "read_characters_before" in e for e in tl))
        calls = [e["tool"] for e in tl if e.get("kind") == "tool_call"]
        self.assertNotIn("next_candidates", calls[2:])  # later batches came with screen_listings (no extra request)
        self.assertEqual(calls.count("read_postings"), 2)  # eight postings in two requests

    def test_set_aside_listings_are_not_offered_again_and_investigate_comes_first(self):
        fx.PLAN.update(investigate_max=12, recommend=False, finish="other")
        r1 = self.w.find_jobs("samwise-gamgee")
        data = json.loads((self.run_dir(r1["run_id"]) / "listing_screening.json").read_text(encoding="utf-8"))
        set_aside = {p for p, v in data["verdicts"].items() if v["verdict"] == "clearly_outside_scope"}
        self.assertTrue(set_aside)
        self.assertEqual(data["profile_version"], SAM.profile.version)
        self.w.start_new_session("samwise-gamgee", request_id="n1", expected_journey_id=r1["journey_id"])
        pool = fx.CALLS[-1]["pool"]
        ids = {c.identity for c in pool.candidates}
        self.assertFalse(ids & set_aside)  # not shown again while the profile is unchanged

    def test_a_verdict_for_a_row_not_shown_is_refused(self):
        w = ScoutWorld(profile=SAM.profile, postings={}, employers=[], history={}, discovery=True)
        reg, _ = fx.sources([])
        from aiapply.sources.pool import CandidatePool, prefetch
        import tempfile
        prefetch(reg, Path(tempfile.mkdtemp()))
        w.pool, w.sources = CandidatePool.build(reg, SAM.profile, SAM.role_focus), reg
        out = w.execute("screen_listings", json.dumps({"verdicts": [{"posting_id": "greenhouse:fixture-northfield:5000",
                                                                     "verdict": "set_aside", "reason": "x"}],
                                                       "next_batch": False})).output
        self.assertIn("was not shown", json.dumps(out))
        self.assertEqual(w.listing_verdicts, {})


class TestFrozenDevelopmentChecks(unittest.TestCase):
    def test_sample_rule_pass_and_order(self):
        from evals.discovery_coverage.measure_sample import measure
        m = measure()
        self.assertGreaterEqual(m["sample_rule_pass"], 0.90)
        self.assertLess(m["plausible"]["mean_rank_among_passed"], m["not_plausible"]["mean_rank_among_passed"])


if __name__ == "__main__":
    unittest.main()


class TestFirstLiveVerificationDefects(unittest.TestCase):
    """2026-11-29 live Samwise session (search-20261129T233821Z-da7065): 176 rows shown, 25 judged, because a new
    batch could be requested while most rows of the current one had no verdict; and office-attendance requirements
    were refused as accepted_by_preference."""

    def pool_world(self):
        import tempfile
        from aiapply.sources.pool import CandidatePool, prefetch
        reg, _ = fx.sources([])
        prefetch(reg, Path(tempfile.mkdtemp()))
        w = ScoutWorld(profile=SAM.profile, postings={}, employers=[], history={}, discovery=True)
        w.pool, w.sources = CandidatePool.build(reg, SAM.profile, SAM.role_focus), reg
        w.pool.screen_size, w.pool.screen_per_employer = 10, 4
        return w

    def test_the_next_batch_waits_until_every_row_has_a_verdict(self):
        w = self.pool_world()
        first = w.execute("next_candidates", "{}").output
        rows = [r["posting_id"] for r in first["candidates"]]
        self.assertFalse(w.execute("next_candidates", "{}").ok)  # nothing judged yet
        part = [{"posting_id": p, "verdict": "possible", "reason": ""} for p in rows[:3]]
        out = w.execute("screen_listings", json.dumps({"verdicts": part, "next_batch": True})).output
        self.assertNotIn("next_batch", out)
        self.assertIn("next_batch_not_returned", out)
        self.assertEqual(len(out["rows_in_current_batch_without_verdict"]), len(rows) - 3)
        rest = [{"posting_id": p, "verdict": "possible", "reason": ""} for p in rows[3:]]
        out = w.execute("screen_listings", json.dumps({"verdicts": rest, "next_batch": True})).output
        self.assertIn("candidates", out["next_batch"])
        self.assertEqual(len(w.listing_verdicts), sum(len(w.shown_rows[p]) for p in rows))

    def test_office_attendance_wording_is_a_location_condition(self):
        w = world_with({"p1": "Requirements:\n- SQL\n"})
        w.search_preferences = {"us_wide": True}
        for text in ("This role will need to be in the office for in-person collaboration 1–2 times per month and "
                     "therefore can be situated anywhere in the country.",
                     "We let the type of work you do guide the collaboration style. That means we’re not always "
                     "working in an office, but we continue to gather for key moments of collaboration and connection"):
            problems = w._check_terminal("p1", [{"requirement": text, "required": True,
                                                 "status": "accepted_by_preference", "evidence_refs": []}])
            self.assertEqual(problems, [], text)
        travel = w._check_terminal("p1", [{"requirement": "Up to 25% travel", "required": True,
                                           "status": "accepted_by_preference", "evidence_refs": []}])
        self.assertTrue(travel)  # travel is still never covered by the location preference


class TestSecondLiveVerificationDefects(unittest.TestCase):
    """2026-11-29 live Samwise session (search-20261129T234902Z-8f3b99): a recommendation recorded only preferred
    items because the posting's hard requirements sat under "What You'll Bring" (an unrecognised heading); and the
    Scout was told "about 5 requests left" with $0.2457 left, then 14 requests cost $0.109."""

    POSTING = ("What You’ll Do\n- Lead mechanical equipment design reviews\n\nWhat You’ll Bring\n"
               "- Demonstrated mastery of GD&T, tolerance analysis, mechanism design, material selection, and "
               "failure-mode thinking for assembly tooling.\n- Proficiency in 3D CAD; Siemens NX preferred.\n\n"
               "Nice to Have\n- 5–7 years of relevant experience preferred.\n")

    def test_what_youll_bring_items_are_stated_hard_requirements(self):
        from aiapply.scout.requirements import stated_hard_requirements
        hard = stated_hard_requirements(self.POSTING)
        self.assertTrue(hard and hard[0].startswith("Demonstrated mastery of GD&T"))
        # Known limitation (existing whole-item rule, unchanged here): "Proficiency in 3D CAD; Siemens NX preferred."
        # carries a preferred marker in its first sentence, so the whole item is treated as preferred.

    def test_a_recommendation_with_no_hard_requirement_is_refused(self):
        w = world_with({"p1": self.POSTING})
        pv = SAM.profile.version
        only_preferred = [{"requirement": "5–7 years of relevant experience preferred.", "required": False,
                           "status": "met", "evidence_refs": [f"{pv}:job-02"], "support": None, "explanation": None,
                           "posting_alternative": None}]
        out = w.execute("recommend_posting", json.dumps({"posting_id": "p1", "requirements": only_preferred,
                                                         "unresolved_gaps": [], "fit_reason": "SCRIPTED.",
                                                         "material_gap": "", "fit_strength": "strong"}))
        self.assertFalse(out.ok)
        self.assertIn("no hard requirement", json.dumps(out.output))
        self.assertNotIn("p1", w.dispositions)

    def test_the_budget_estimate_counts_released_reservations(self):
        from types import SimpleNamespace as N
        from aiapply.scout.tools import budget_facts
        log = [{"status": "known", "usd": u, "upper_bound_usd": b} for u, b in ((0.0027, 0.0416), (0.0016, 0.0242),
                                                                               (0.0119, 0.0350))]
        f = budget_facts(N(remaining_usd=0.2457, log=log))
        self.assertEqual(f["about_requests_left"], 1 + int((0.2457 - 0.0416) // 0.0119))  # 18, not 5
        self.assertEqual(budget_facts(N(remaining_usd=0.03, log=log))["about_requests_left"], 0)  # reservation won't fit

    def test_detached_bullet_marks_and_what_we_look_for(self):
        from aiapply.scout.requirements import posting_items, stated_hard_requirements
        figure = ("Responsibilities: \n\n- \nReview first article inspection reports.\n\nRequirements: \n\n- \n"
                  "Expert at GD&T.\n\n- \nAbility to travel up to 20% of the time.\n\nBonus Qualifications:\n\n- \n"
                  "CATIA V6 experience.\n")
        self.assertEqual(stated_hard_requirements(figure), ["Expert at GD&T.", "Ability to travel up to 20% of the time."])
        self.assertEqual([i for k, _, i in posting_items(figure) if k == "preferred"], ["CATIA V6 experience."])
        self.assertEqual([i for k, _, i in posting_items(figure) if k == "duty"], ["Review first article inspection reports."])
        databricks = "The impact you will have:\n- Build GenAI apps\n\nWhat we look for:\n- Graduate degree in a quantitative discipline\n"
        self.assertEqual(stated_hard_requirements(databricks), ["Graduate degree in a quantitative discipline"])
        self.assertEqual([k for k, _, _ in posting_items(databricks)], ["duty", "required"])


class TestThirdLiveFinding(unittest.TestCase):
    """2026-11-29 live (search-20261129T234902Z-8f3b99): both batches were screened before any evidence was loaded,
    and every data-science, analytics and IT title was set aside as 'a different occupation' although the candidate
    is a data scientist and was an IT administrator for seven years. Each batch now states the candidate's roles."""

    def test_each_batch_states_every_role_and_degree(self):
        w = TestFirstLiveVerificationDefects().pool_world()
        out = w.execute("next_candidates", "{}").output
        roles = out["screen_against_candidate_roles"]
        self.assertTrue(any(r.startswith("Data Scientist (2026") for r in roles), roles)
        self.assertTrue(any("IT Administrator" in r and "it / business systems" in r for r in roles), roles)
        self.assertTrue(any(r.startswith("B.S. in Mechanical Engineering") for r in roles), roles)
        self.assertLess(len(json.dumps(roles)), 900)  # a short fact line, not the evidence
