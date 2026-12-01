"""Screening with candidate context (screening-2026-11-30), offline. SCRIPTED outputs only: these are software tests
of the screening path, never a model decision.

* The opening message carries a source-linked CANDIDATE SUMMARY before any title verdict.
* Replay of the real session-2 title screen (evals/discovery_coverage/session2_screen_replay.json): its "different
  occupation" exclusions of titles in fields the profile includes are refused, while unrelated contrast titles can
  still be set aside, and in-field titles can be set aside on a stated level or specialty basis.
* The Formlabs-type screening skip ('not relevant' for an in-field title) is refused now and flagged for a full
  assessment when it was recorded earlier.
* Earlier title exclusions made without context are screened again; current ones are reused.
* Mixed required/preferred clauses, alternatives, unfamiliar headings, and review routing for postings whose
  requirements the software cannot identify."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from aiapply.candidates import get_candidate
from aiapply.progress import screening_skip_needs_review, split_title_exclusions
from aiapply.scout.requirements import item_preferred, posting_items, stated_hard_requirements
from aiapply.scout.tools import ScoutWorld
from aiapply.sources.pool import SCREENING_VERSION, candidate_context, candidate_groups
from tests.test_discovery_screening import Screening, world_with

REPO = Path(__file__).resolve().parents[1]
REPLAY = json.loads((REPO / "evals/discovery_coverage/session2_screen_replay.json").read_text(encoding="utf-8"))
SAM = get_candidate("samwise-gamgee")


def replay_world(rows: list[dict]) -> ScoutWorld:
    """A discovery world whose current batch is exactly these rows (titles from the frozen session)."""
    w = ScoutWorld(profile=SAM.profile, postings={}, employers=[], history={}, discovery=True)
    w.sources = SimpleNamespace(postings={r["posting_id"]: SimpleNamespace(title=r["title"], employer=r["employer"])
                                          for r in rows})
    w.pool = SimpleNamespace(batches=[{"postings": [r["posting_id"] for r in rows]}])
    w.shown_rows = {r["posting_id"]: [r["posting_id"]] for r in rows}
    w.current_rows = [r["posting_id"] for r in rows]
    return w


def screen(w, verdicts):
    return w.execute("screen_listings", json.dumps({"verdicts": verdicts, "next_batch": False}))


class TestCandidateContextComesFirst(Screening):
    def test_the_opening_message_carries_a_source_linked_summary(self):
        r = self.w.find_jobs("samwise-gamgee")
        tl = self.timeline(r["run_id"])
        opening = next(e for e in tl if e.get("kind") == "model_input")["content"]
        first_verdict = next(e["seq"] for e in tl if e.get("kind") == "tool_call" and e["tool"] == "screen_listings")
        self.assertLess(next(e["seq"] for e in tl if e.get("kind") == "model_input"), first_verdict)
        self.assertIn("CANDIDATE SUMMARY", opening)
        for needle in ("[job-01]", "Data Scientist", "[job-02]", "IT Administrator", "bottling", "[skill-01]", "Python",
                       "[edu-03] B.S. in Mechanical Engineering", "about 7 year(s)"):
            self.assertIn(needle, opening)

    def test_summary_states_years_by_occupation_not_total_career(self):
        c = candidate_context(SAM.profile)
        self.assertIn("data science / machine learning about 0 year(s)", c)
        self.assertIn("projects and coursework are not years of experience", c)


class TestReplayOfTheSession2Screen(unittest.TestCase):
    def test_original_in_field_exclusions_are_refused_and_unrelated_ones_still_allowed(self):
        rows = REPLAY["title_screen_rows"]
        set_aside = [r for r in rows if r["original_verdict"] == "set_aside"]
        w = replay_world(rows)
        out = screen(w, [{"posting_id": r["posting_id"], "verdict": "clearly_outside_scope",
                          "basis": "different_occupation", "reason": r["original_reason"]} for r in set_aside]).output
        refused = {p for p in [r["posting_id"] for r in set_aside] if p not in w.listing_verdicts}
        fields = candidate_groups(SAM.profile)
        from aiapply.sources.pool import occupation_groups
        in_field = {r["posting_id"] for r in set_aside if set(occupation_groups(r["title"])) & set(fields)}
        self.assertEqual(refused, in_field)  # exactly the titles in fields the record includes
        titles = {r["posting_id"]: r["title"] for r in rows}
        for kw in ("Data Scientist", "Analytics Engineer", "IT Engineer", "Machine Learning Engineer"):
            self.assertTrue(any(kw in titles[p] for p in refused), kw)
        self.assertGreaterEqual(len(refused), 20)
        self.assertIn("not a different occupation", json.dumps(out))

    def test_contrast_titles_outside_the_record_can_still_be_set_aside(self):
        rows = [{"posting_id": f"x:{i}", "title": t, "employer": "Contrast Co"}
                for i, t in enumerate(REPLAY["contrast_unrelated_titles"])]
        w = replay_world(rows)
        screen(w, [{"posting_id": r["posting_id"], "verdict": "clearly_outside_scope", "basis": "different_occupation",
                    "reason": "sales, recruiting, marketing or software work"} for r in rows])
        self.assertEqual(len(w.listing_verdicts), len(rows))  # not everything is retained

    def test_in_field_titles_may_be_set_aside_on_a_stated_level_or_specialty(self):
        rows = [r for r in REPLAY["title_screen_rows"] if "Staff" in r["title"] or "Principal" in r["title"]][:2] or \
            [{"posting_id": "x:1", "title": "Principal Data Scientist", "employer": "C"}]
        w = replay_world(rows)
        screen(w, [{"posting_id": r["posting_id"], "verdict": "clearly_outside_scope", "basis": "level_far_above_record",
                    "reason": "staff/principal level; data science held under a year"} for r in rows])
        self.assertEqual(len(w.listing_verdicts), len(rows))

    def test_a_repeated_broad_exclusion_stops_the_session(self):
        rows = [r for r in REPLAY["title_screen_rows"] if r["original_verdict"] == "set_aside"]
        w = replay_world(rows)
        bad = [{"posting_id": r["posting_id"], "verdict": "clearly_outside_scope", "basis": "different_occupation",
                "reason": r["original_reason"]} for r in rows]
        self.assertIsNone(screen(w, bad).terminal)  # first time: refused rows, the session continues
        out = screen(w, bad)
        self.assertEqual(out.terminal, "screening_scope_failure")

    def test_the_formlabs_type_screening_skip_is_refused_and_earlier_ones_are_reopened(self):
        skip = REPLAY["screening_skips"][0]
        w = world_with({"p1": "Requirements:\n- Bachelor's degree in mechanical engineering\n"})
        w.posting_snapshots["p1"]["title"] = skip["title"]
        out = w.execute("screen_postings", json.dumps({"decisions": [{
            "posting_id": "p1", "verdict": "not_relevant", "requirement_quote": None, "evidence_status": None,
            "evidence_refs": [], "reason": skip["original_reason"]}]})).output
        self.assertFalse(out["results"][0]["accepted"])
        self.assertIn("mechanical engineering", json.dumps(out))
        why = screening_skip_needs_review(skip["title"], {"skip": {"screening": "not_relevant"}},
                                          set(candidate_groups(SAM.profile)))
        self.assertIn("full assessment is needed", why)
        self.assertIsNone(screening_skip_needs_review("Account Executive", {"skip": {"screening": "not_relevant"}},
                                                      set(candidate_groups(SAM.profile))))
        self.assertIsNone(screening_skip_needs_review(skip["title"], {"skip": {"screening": "clear_gap"}},
                                                      set(candidate_groups(SAM.profile))))


class TestTitleExclusionReuse(unittest.TestCase):
    def test_only_exclusions_made_with_context_are_reused(self):
        screened = {"a": {"verdict": "set_aside", "run_id": "r1"},
                    "b": {"verdict": "clearly_outside_scope", "run_id": "r2", "screening_version": SCREENING_VERSION},
                    "c": {"verdict": "potentially_relevant", "run_id": "r2", "screening_version": SCREENING_VERSION}}
        keep, reopened = split_title_exclusions(screened, SCREENING_VERSION)
        self.assertEqual(keep, {"b"})
        self.assertEqual(set(reopened), {"a"})
        self.assertIn("before the candidate summary", reopened["a"])


class TestMixedClausesAndReview(unittest.TestCase):
    POSTING = ("About the team\nWe build tools.\n\nWhat You’ll Do\n- Own fixture design\n\nWhat You’ll Bring\n"
               "- Proficiency in 3D CAD; Siemens NX preferred (SolidWorks/Creo experience acceptable).\n"
               "- Bachelor’s degree in Mechanical Engineering or equivalent practical experience.\n"
               "- Python experience (pandas preferred).\n- Six Sigma Green Belt preferred.\n\n"
               "Things that help\n- Experience with MES rollouts\n\nBenefits\n- Health insurance\n")

    def test_the_complete_posting_is_interpreted_item_by_item(self):
        got = [(k, i) for k, _, i in posting_items(self.POSTING)]
        self.assertEqual(got, [
            ("duty", "Own fixture design"),
            ("required", "Proficiency in 3D CAD; Siemens NX preferred (SolidWorks/Creo experience acceptable)."),
            ("required", "Bachelor’s degree in Mechanical Engineering or equivalent practical experience."),
            ("required", "Python experience (pandas preferred)."),
            ("required", "Six Sigma Green Belt preferred."),
            ("review", "Experience with MES rollouts"),  # unfamiliar heading after requirements: review, not invented
            (None, "Health insurance")])
        hard = stated_hard_requirements(self.POSTING)
        self.assertIn("Proficiency in 3D CAD; Siemens NX preferred (SolidWorks/Creo experience acceptable).", hard)
        self.assertNotIn("Six Sigma Green Belt preferred.", hard)  # a wholly preferred item
        self.assertFalse(item_preferred("Proficiency in 3D CAD; Siemens NX preferred"))
        self.assertTrue(item_preferred("Siemens NX preferred; SolidWorks acceptable"))

    def _recommend(self, text):
        w = world_with({"p1": text})
        pv = SAM.profile.version
        reqs = [{"requirement": "Interest in tools", "required": False, "status": "met", "evidence_refs": [f"{pv}:job-02"],
                 "support": None, "explanation": None, "posting_alternative": None}]
        out = w.execute("recommend_posting", json.dumps({"posting_id": "p1", "requirements": reqs, "unresolved_gaps": [],
                                                         "fit_reason": "SCRIPTED.", "material_gap": "",
                                                         "fit_strength": "moderate"}))
        return out, w

    def test_no_required_items_refused_when_the_posting_states_some(self):
        out, w = self._recommend(self.POSTING)
        self.assertFalse(out.ok)
        self.assertIn("posting states requirements", json.dumps(out.output))

    def test_no_identifiable_requirements_routes_the_recommendation_to_review(self):
        out, w = self._recommend("We are hiring a fixture engineer to build tools in our plant. Join us.")
        self.assertTrue(out.ok)
        d = w.dispositions["p1"]
        self.assertTrue(d["held"])  # recorded, not eligible: a person reviews it; no requirement is invented
        self.assertTrue(d["brief"]["requirements_not_identified"])


if __name__ == "__main__":
    unittest.main()


class TestApplicationInstructions(unittest.TestCase):
    """Live 2026-11-30 (search-20261130T004042Z-408ca1): an entry-level mechanical role was skipped because the
    posting says "Include a portfolio with your application". That is what to send, not a qualification."""
    PORTFOLIO = "Include a portfolio with your application to show us what you can do."

    def test_recognised_and_kept_out_of_hard_requirements(self):
        from aiapply.scout.requirements import is_application_instruction, unresolved_mandatory
        self.assertTrue(is_application_instruction(self.PORTFOLIO))
        self.assertTrue(is_application_instruction("Please submit a cover letter and work samples."))
        self.assertFalse(is_application_instruction("Experience with SolidWorks or Onshape"))
        self.assertFalse(is_application_instruction("Portfolio management experience in fixed income"))
        text = f"Requirements:\n- 3D CAD (SolidWorks/Onshape)\n- {self.PORTFOLIO}\n"
        self.assertEqual(stated_hard_requirements(text), ["3D CAD (SolidWorks/Onshape)"])
        reqs = [{"requirement": self.PORTFOLIO, "required": True, "status": "not_established"}]
        self.assertEqual(unresolved_mandatory(reqs), [])

    def test_a_skip_or_clear_gap_resting_only_on_it_is_refused(self):
        w = world_with({"p1": f"Requirements:\n- 3D CAD (SolidWorks/Onshape)\n- {self.PORTFOLIO}\n"})
        out = w.execute("skip_posting", json.dumps({"posting_id": "p1", "reason": "no portfolio", "requirements": [
            {"requirement": self.PORTFOLIO, "required": True, "status": "not_established", "evidence_refs": []}]}))
        self.assertFalse(out.ok)
        self.assertIn("application instructions", json.dumps(out.output))
        out = w.execute("screen_postings", json.dumps({"decisions": [{
            "posting_id": "p1", "verdict": "clear_gap", "requirement_quote": self.PORTFOLIO,
            "evidence_status": "not_established", "evidence_refs": [], "reason": "no portfolio"}]})).output
        self.assertFalse(out["results"][0]["accepted"])
        self.assertNotIn("p1", w.dispositions)

    def test_an_earlier_skip_on_it_is_reopened(self):
        from aiapply.progress import application_instruction_skip
        disp = {"skip": {"requirements": [{"requirement": self.PORTFOLIO, "required": True, "status": "not_established"}]}}
        self.assertIn("application instruction", application_instruction_skip(disp))
        disp["skip"]["requirements"].append({"requirement": "2+ years of machining", "required": True,
                                             "status": "not_established"})
        self.assertIsNone(application_instruction_skip(disp))  # a real unmet qualification stays decisive


class TestSavedProspects(unittest.TestCase):
    def cand(self, pid, title, score, comp):
        return SimpleNamespace(identity=pid, title=title, employer="E", score=score, components=comp)

    def test_ranked_by_relevant_years_then_score_and_never_new_batches_first(self):
        from aiapply.progress import saved_prospects
        pool = SimpleNamespace(candidates=[
            self.cand("ds", "Data Scientist", 11.0, {"occupation": ["data science / machine learning"]}),
            self.cand("it", "IT Engineer", 6.0, {"occupation": ["it / business systems"]}),
            self.cand("qe", "Quality Engineer", 6.0, {"adjacent": ["quality / reliability"]}),
            self.cand("sr", "Senior Data Scientist", 7.0, {"occupation": ["data science / machine learning"],
                                                           "seniority": "senior title in an occupation held about 0"}),
            self.cand("ae", "Account Executive", 3.0, {}),
            self.cand("done", "IT Associate", 6.0, {"occupation": ["it / business systems"]})])
        screened = {p: {"verdict": "potentially_relevant"} for p in ("ds", "it", "qe", "sr", "ae", "done")}
        years = {"data science / machine learning": 0, "it / business systems": 7, "quality / reliability": 7}
        out = saved_prospects(screened, pool, {"done"}, set(years), years=years)
        self.assertEqual([c.identity for c in out], ["it", "qe", "ds"])  # field years first; penalties/out-of-field/decided out

    def test_new_title_batches_wait_for_saved_prospects(self):
        w = ScoutWorld(profile=SAM.profile, postings={}, employers=[], history={}, discovery=True)
        w.pool = SimpleNamespace(batches=[])
        w.saved_prospects = ["a", "b"]
        out = w.execute("next_candidates", "{}")
        # 2026-12-01: answered with the waiting prospects (it was a refusal); still no new title batch
        self.assertTrue(out.ok)
        self.assertEqual([r["posting_id"] for r in out.output["saved_prospects_to_read_first"]], ["a", "b"])
        self.assertNotIn("candidates", out.output)


class TestSavedProspectsThroughTheService(Screening):
    def test_the_next_session_opens_with_the_shortlist_and_waits_on_new_batches(self):
        from tests import screening_fixture as fx
        fx.PLAN.update(investigate_max=2, recommend=False, finish="other")  # most rows stay potentially relevant
        r1 = self.w.find_jobs("samwise-gamgee")
        r2 = self.w.start_new_session("samwise-gamgee", request_id="sp1", expected_journey_id=r1["journey_id"])
        tl = self.timeline(r2["run_id"])
        opening = next(e for e in tl if e.get("kind") == "model_input")["content"]
        self.assertIn("SAVED PROSPECTS", opening)
        nxt = next(e for e in tl if e.get("kind") == "observation" and e.get("tool") == "next_candidates")
        self.assertTrue(nxt["ok"])  # the waiting prospects are returned; no new title batch (2026-12-01)
        self.assertIn("saved_prospects_to_read_first", nxt["result"])


class TestThirdSessionDefects(unittest.TestCase):
    """Live 2026-11-30 (search-20261130T013321Z-219c66): a 374-character quote of a one-line skills record was resent
    unchanged after the same refusal; and 'Proficient in GD&T' was marked met with passages that never name GD&T."""

    def test_an_exact_long_excerpt_is_accepted(self):
        # support-2026-12-01: the 300-character refusal (with its suggested shorter excerpt) cost a full re-sent
        # assessment each time; an exact excerpt is now accepted at any length up to MAX_PASSAGE
        from aiapply.scout import support as sup
        rec = SAM.profile.resolve(f"{SAM.profile.version}:skill-02")
        long = rec.text.split("\n")[0].lstrip("- ").strip()
        self.assertGreater(len(long), 300)
        req = [{"requirement": "Proficient in CAD", "required": True, "status": "met",
                "evidence_refs": [f"{SAM.profile.version}:skill-02"],
                "support": [{"ref": f"{SAM.profile.version}:skill-02", "passage": long}], "explanation": "x",
                "posting_alternative": None}]
        problems, _ = sup.check(req, "Requirements:\n- Proficient in CAD\n", SAM.profile.resolve)
        self.assertEqual(problems, [])

    def test_gdt_is_a_named_qualifier_the_support_must_show(self):
        from aiapply.scout import support as sup
        self.assertTrue(sup.qualifier_groups("Proficient in GD&T, CAD, and basic design or test analysis"))
        pv = SAM.profile.version
        req = [{"requirement": "Proficient in GD&T, CAD, and basic design or test analysis", "required": True,
                "status": "met", "evidence_refs": [f"{pv}:edu-03"],
                "support": [{"ref": f"{pv}:edu-03", "passage": "Introduction to Engineering Design and Solid Modeling"}],
                "explanation": "CAD coursework.", "posting_alternative": None}]
        problems, flagged = sup.check(req, "Requirements:\n- Proficient in GD&T, CAD, and basic design or test "
                                           "analysis\n", SAM.profile.resolve)
        self.assertEqual(problems, [])
        self.assertTrue(any("GD&T" in "; ".join(f["not_shown"]) for f in flagged))


class TestCredentialHeading(unittest.TestCase):
    """Live 2026-11-30 (search-20261130T014242Z-6340fc): "You have a completed Bachelor's Degree." was held because the
    quoted line ("University of New Hampshire; completed 2015.") sits under the record heading that names the degree."""

    def test_the_cited_records_heading_shows_a_credential_but_not_other_qualifiers(self):
        from aiapply.scout import support as sup
        pv = SAM.profile.version
        req = [{"requirement": "You have a completed Bachelor’s Degree.", "required": True, "status": "met",
                "evidence_refs": [f"{pv}:edu-03"],
                "support": [{"ref": f"{pv}:edu-03", "passage": "University of New Hampshire; completed 2015."}],
                "explanation": "Completed B.S.", "posting_alternative": None}]
        problems, flagged = sup.check(req, "Requirements:\n- You have a completed Bachelor’s Degree.\n",
                                      SAM.profile.resolve)
        self.assertEqual((problems, flagged), ([], []))
        req[0]["requirement"] = "Proficient in GD&T and CAD"  # a heading never shows a method or system
        _, flagged = sup.check(req, "Requirements:\n- Proficient in GD&T and CAD\n", SAM.profile.resolve)
        self.assertTrue(flagged)
