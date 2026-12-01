"""Job fit separated from document truthfulness (fit-2026-11-30), offline through the account path where possible.
SCRIPTED outputs only (tests/live_fixture.py); these are software checks, not model decisions.

* strong, reasonable and stretch matches can be shown and prepared; ordinary gaps are disclosed, never marked met;
* "strong" with a recorded gap is refused; an unsupported "met" claim still blocks;
* legal or licensing prerequisites stay separate (unknown -> ask, contradicted -> no recommendation);
* unknown travel or legal status is pending, not a skip reason;
* the Judge validator accepts a truthful gap statement; the degree heading and its date are read together;
* current fit and preparation state agree; historical records are unchanged."""

import json
import os
import unittest
from pathlib import Path
from unittest import mock

from aiapply.candidates import get_candidate
from aiapply.scout.requirements import current_state, fit_gaps, is_legal_prerequisite, to_confirm, unresolved_mandatory
from tests.test_discovery_screening import world_with
from tests.test_live_service import Base

SAM = get_candidate("samwise-gamgee")
PV = SAM.profile.version
POSTING = ("Requirements:\n- Bachelor’s degree in engineering\n- 3+ years administering SAP S/4HANA\n"
           "- Must be a U.S. Person due to export-controlled information\n- Ability to travel up to 25%\n")
DEGREE = {"requirement": "Bachelor’s degree in engineering", "required": True, "status": "met",
          "evidence_refs": [f"{PV}:edu-03"],
          "support": [{"ref": f"{PV}:edu-03", "passage": "University of New Hampshire; completed 2015."}],
          "explanation": "B.S. in Mechanical Engineering, completed 2015.", "posting_alternative": None}


def item(text, status="not_established", refs=()):
    return {"requirement": text, "required": True, "status": status, "evidence_refs": list(refs), "support": None,
            "explanation": None, "posting_alternative": None}


SAP = item("3+ years administering SAP S/4HANA")
PERSON = item("Must be a U.S. Person due to export-controlled information")
TRAVEL = item("Ability to travel up to 25%")


def rec(w, reqs, strength):
    return w.execute("recommend_posting", json.dumps({"posting_id": "p1", "requirements": reqs, "unresolved_gaps": [],
                                                      "fit_reason": "SCRIPTED.", "material_gap": "",
                                                      "fit_strength": strength}))


class TestScoutGates(unittest.TestCase):
    def test_a_stretch_with_a_disclosed_gap_is_recorded_and_never_marked_met(self):
        text = "Requirements:\n- Bachelor’s degree in engineering\n- 3+ years administering SAP S/4HANA\n"
        w = world_with({"p1": text})
        strong = rec(w, [DEGREE, SAP], "strong")  # strong with a gap: recorded as reasonable (2026-12-01)
        self.assertTrue(strong.ok, strong.output)
        self.assertEqual(w.dispositions["p1"]["brief"]["fit_strength"], "reasonable")
        w = world_with({"p1": text})
        out = rec(w, [DEGREE, SAP], "stretch")
        self.assertTrue(out.ok, out.output)
        d = w.dispositions["p1"]
        self.assertFalse(d["held"])
        self.assertEqual(d["brief"]["gaps"], [SAP["requirement"]])
        self.assertEqual([r["status"] for r in d["brief"]["requirements"]], ["met", "not_established"])
        self.assertIn(SAP["requirement"], d["brief"]["unresolved_gaps"])

    def test_legal_prerequisites_stay_separate(self):
        self.assertTrue(is_legal_prerequisite(PERSON["requirement"]))
        self.assertFalse(is_legal_prerequisite("Six Sigma Green Belt certification"))
        out = rec(world_with({"p1": POSTING}), [DEGREE, PERSON], "stretch")
        self.assertFalse(out.ok)
        self.assertIn("ask_candidate", json.dumps(out.output))
        contradicted = item(PERSON["requirement"], "contradicted", [f"{PV}:job-01"])
        out = rec(world_with({"p1": POSTING}), [DEGREE, contradicted], "stretch")
        self.assertIn("contradicted", json.dumps(out.output))
        self.assertFalse(out.ok)

    def test_unknown_legal_status_or_travel_is_not_a_skip_reason(self):
        w = world_with({"p1": POSTING})
        for it in (PERSON, TRAVEL):
            req = {k: it[k] for k in ("requirement", "required", "status", "evidence_refs")}
            out = w.execute("skip_posting", json.dumps({"posting_id": "p1", "reason": "SCRIPTED", "requirements": [req]}))
            self.assertFalse(out.ok)
            self.assertIn("pending, not absent", json.dumps(out.output))
        self.assertEqual(to_confirm([TRAVEL]), [TRAVEL["requirement"]])
        self.assertEqual(fit_gaps([TRAVEL]), [])

    def test_an_unsupported_met_claim_is_rejected_as_a_claim_and_shown_as_a_gap(self):
        claimed = dict(SAP, status="met", support_shown=False)
        st = current_state("recommended", [claimed], [], [])
        self.assertEqual(st["requirements"][0]["status"], "not_established")  # never treated as met
        self.assertEqual((st["current_disposition"], st["gaps"]), ("recommended", [SAP["requirement"]]))
        st = current_state("recommended", [SAP], [], [])
        self.assertEqual((st["current_disposition"], st["gaps"]), ("recommended", [SAP["requirement"]]))

    def test_degree_heading_and_date_are_read_together(self):
        from aiapply.scout import support as sup
        problems, flagged = sup.check([DEGREE], "Requirements:\n- Bachelor’s degree in engineering\n",
                                      SAM.profile.resolve)
        self.assertEqual((problems, flagged), ([], []))


class TestJudgeAcceptsTruthfulGapFraming(unittest.TestCase):
    def test_gap_statement_supported_by_its_record_is_clear(self):
        from aiapply.judge import JUDGE_INSTRUCTIONS
        from tests.test_material_policy import PV as JPV, docs, out, status
        self.assertIn("My experience is with X rather than Y", JUDGE_INSTRUCTIONS)
        text = ("My experience is with warehouse reporting rather than transportation planning; in that work I built "
                "SQL reports.")
        s, problems = status(docs(text, [f"{JPV}:job-01"]), out("supported", [f"{JPV}:job-01"]))
        self.assertEqual((s, problems), ("clear", []))


class TestStretchThroughTheAccount(Base):
    def test_stretch_matches_are_listed_with_gaps_and_can_be_prepared(self):
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_STRETCH": "1"}):
            self.search()
        rows = self.w.rows("dana-whitcombe")["rows"]
        stretch = [r for r in rows if r.get("fit_strength") == "stretch"]
        self.assertTrue(stretch)
        r = stretch[0]
        self.assertEqual(r["current_disposition"], "recommended")
        self.assertIn("Experience with Kinaxis (required)", r["fit_gaps"])
        from aiapply.live import is_active_match
        self.assertTrue(is_active_match(r))
        brief_path = Path(r["search_dir"]) / r["brief_file"]
        before = brief_path.read_text(encoding="utf-8")
        res = self.w.prepare("dana-whitcombe", r["search_dir"], r["posting_id"])
        self.assertEqual(res["status"], "queued", res)  # current fit and preparation state agree
        self.assertEqual(brief_path.read_text(encoding="utf-8"), before)  # the historical record is unchanged


if __name__ == "__main__":
    unittest.main()



from tests.test_recheck_answered import Recheck, fx as _rfx  # noqa: E402


class TestTargetedReassessment(Recheck):
    def test_reasons_and_sessions_are_required_and_the_reason_is_recorded(self):
        self.assertEqual(self.w.recheck_job("samwise-gamgee", _rfx.ident("3001"), "")["status"], "refused")
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "shortest_skip"})}):
            r = self.w.recheck_job("samwise-gamgee", _rfx.ident("3001"), "fit policy fit-2026-11-30")
        self.assertEqual(r["stop_category"], "reassessed")
        res = json.loads((Path(self.w.run(r["run_id"])[1]) / "results.json").read_text(encoding="utf-8"))
        self.assertEqual([x["posting_id"] for x in res["results"]], [_rfx.ident("3001")])
        self.assertEqual(res["results"][0]["reassessed_after_change"], ["fit policy fit-2026-11-30"])
        self.w.close_discovery_session("samwise-gamgee", request_id="c9",
                                       expected_journey_id=self.w.session_summary("samwise-gamgee")["journey_id"])
        closed = self.w.session_summary("samwise-gamgee")["journey_id"]
        with mock.patch.dict(os.environ, {"AIAPPLY_RECHECK_PLAN": json.dumps({"3001": "shortest_skip"})}):
            again = self.w.recheck_job("samwise-gamgee", _rfx.ident("3001"), "again")
        self.assertNotEqual(again.get("journey_id"), closed)  # a new normal session, never the closed one


class TestRecommendationProblemsAtOnce(unittest.TestCase):
    """Live 2026-11-30 (search-20261130T024651Z-27628e): three refusals, one problem class each, ended the recheck."""

    def test_the_support_reminder_comes_with_other_problems_and_ellipses_are_named(self):
        # a qualifier the cited record does not show anywhere (2026-12-01: the cited record is read in full, so a
        # duration its dates show is no longer reminded about)
        text = ("Requirements:\n- You have 2+ years experience solving problems in SAP.\n"
                "- Bachelor’s degree in engineering\n")
        w = world_with({"p1": text})
        years = {"requirement": "You have 2+ years experience solving problems in SAP.",
                 "required": True, "status": "met", "evidence_refs": [f"{PV}:job-02"],
                 "support": [{"ref": f"{PV}:job-02", "passage": "Designed the production facility layout"}],
                 "explanation": "Production work.", "posting_alternative": None}
        bad = dict(DEGREE, support=[{"ref": f"{PV}:edu-03", "passage": "University of New Hampshire... 2015."}])
        out = json.dumps(rec(w, [years, bad], "reasonable").output)
        self.assertIn("an ellipsis is not part of the record", out)  # the one correction asked for
        # support-2026-12-01: a qualifier the cited records do not show is no longer a reminder; it becomes a gap
        self.assertNotIn("support does not show these qualifiers", out)
        self.assertIn("restate just the items you change", out)


class TestRecheckBriefSource(unittest.TestCase):
    """Live 2026-11-30: a recommendation recorded in a targeted recheck had no brief source, so preparation looked for a
    fixture posting file. The saved snapshot's own source identifies the job-board posting."""

    def test_snapshot_source_is_enough(self):
        from aiapply.workspace import _posting_for
        snap = {"posting_id": "greenhouse:x:1", "title": "Analyst", "employer": "X", "location": "Dallas, TX",
                "text": "Requirements:\n- SQL\n", "source": {"identity": "greenhouse:x:1", "provider": "greenhouse"},
                "source_label": "greenhouse job board (LIVE)"}
        posting, problem = _posting_for({"brief": {"posting_id": "greenhouse:x:1"}, "posting_snapshot": snap})
        self.assertIsNone(problem)
        self.assertEqual((posting.posting_id, posting.text), ("greenhouse:x:1", snap["text"]))


class TestPlanRevisionsBuildOnTheLatestPlan(unittest.TestCase):
    """Live 2026-11-30 (prep-20261130T031524Z-84428e): plan revisions listed only new line decisions and each one
    replaced the whole plan, so the plan was never line-complete and the preparation stopped after three refusals."""

    def test_a_revision_adds_to_the_previous_plan(self):
        import shutil, tempfile
        from tests.test_saved_run_fixes import world as prep_world, PV as SPV
        tmp = Path(tempfile.mkdtemp(prefix="aiapply-plan-merge-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        w, _ = prep_world(tmp)
        line = lambda n, d="omit": {"evidence_ref": f"{SPV}:job-02.{n}", "decision": d, "priority": 3,  # noqa: E731
                                    "reason": "SCRIPTED."}
        lines = [n for n in range(3, 11)]
        first = w.execute("record_evidence_plan", json.dumps({"items": [line(n) for n in lines[:4]]}))
        self.assertTrue(first.ok)  # closeout 2026-11-30: undecided lines are recorded as left out, with that reason
        self.assertEqual(len(first.output["recorded_as_left_out"]["refs"]), len(lines) - 4)
        ok = w.execute("record_evidence_plan", json.dumps({"items": [line(n) for n in lines]}))
        self.assertTrue(ok.ok, ok.output)
        more = w.execute("record_evidence_plan", json.dumps({"items": [line(9, "include")], "change_note": "SCRIPTED"}))
        self.assertTrue(more.ok, more.output)  # only the changed line is listed; the rest is kept
        latest = {x["evidence_ref"]: x["decision"] for x in w.evidence_plans[-1]["items"]}
        self.assertEqual(latest[f"{SPV}:job-02.9"], "include")
        self.assertEqual(latest[f"{SPV}:job-02.3"], "omit")
        self.assertEqual(len(latest), len(lines))


class TestUsefulListGates(unittest.TestCase):
    def test_a_near_miss_on_years_can_be_a_stretch(self):
        text = "Requirements:\n- 8+ years of experience in a relevant field\n- Bachelor’s degree in engineering\n"
        w = world_with({"p1": text})
        years = item("8+ years of experience in a relevant field")
        out = rec(w, [DEGREE, years], "stretch")
        self.assertTrue(out.ok, out.output)
        self.assertEqual(w.dispositions["p1"]["brief"]["gaps"], [years["requirement"]])

    def test_a_clearly_unrelated_specialist_role_can_still_be_skipped(self):
        w = world_with({"p1": "Requirements:\n- 5+ years writing production Go microservices on Kubernetes\n"})
        req = {"requirement": "5+ years writing production Go microservices on Kubernetes", "required": True,
               "status": "not_established", "evidence_refs": []}
        out = w.execute("skip_posting", json.dumps({"posting_id": "p1", "reason": "a different specialist field",
                                                    "requirements": [req]}))
        self.assertTrue(out.ok, out.output)

    def test_older_near_miss_skips_are_offered_for_reconsideration_only_when_relevant(self):
        from aiapply.progress import policy_reconsideration
        fields = {"manufacturing / production", "it / business systems"}
        skip = lambda *items: {"skip": {"requirements": [  # noqa: E731
            {"requirement": x, "required": True, "status": "not_established"} for x in items]}}
        row = {"disposition": "skipped", "title": "Manufacturing Engineer II", "scout_policy": "scout-policy-2026-11-28-support"}
        self.assertIn("earlier policy", policy_reconsideration(row, skip("2+ years of machining"), fields))
        self.assertIsNotNone(policy_reconsideration(row, skip("a", "b", "c"), fields))  # a count is not a gate
        self.assertIsNone(policy_reconsideration(row, skip("Must be a U.S. Person"), fields))  # legal: a question
        self.assertIsNone(policy_reconsideration({**row, "title": "Account Executive"}, skip("x"), fields))
        self.assertIsNone(policy_reconsideration({**row, "scout_policy": "scout-policy-2026-11-30-fit"},
                                                 skip("2+ years of machining"), fields))  # decided under this policy


class TestUsefulListWorkflow(Base):
    """Offline (SCRIPTED fixture with stretch recommendations): the list, dismissal, refill target, no rediscovery,
    restore above ten, and preparation availability for stretch matches."""

    def test_dismiss_refill_restore_and_prepare_a_stretch(self):
        from aiapply import progress as prg
        from aiapply.live import is_active_match
        from aiapply.memory import MemoryStore
        self.app.set_setting("search_target", 30)
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_STRETCH": "1"}):
            self.search()
        self.app.set_setting("search_target", 10)
        P = "dana-whitcombe"
        active = [r for r in self.w.rows(P)["rows"] if is_active_match(r)]
        self.assertGreater(len(active), 10)
        self.assertEqual({r["fit_strength"] for r in active} >= {"strong", "stretch"}, True)
        active.sort(key=lambda r: r["fit_strength"] != "stretch")  # keep one stretch among the five
        for r in active[5:]:
            self.w.dismiss(P, r)
        dismissed = {r["posting_id"] for r in active[5:]}
        self.assertEqual(self.w.active_match_count(P), 5)
        sp = self.w._space()
        prog = prg.compute(sp, P, sp.candidate(P).profile.version, memory=MemoryStore(sp), store=sp.store(P))
        focus = self.w._progress_focus(sp, P, prog, None)
        self.assertEqual(focus["target"], 5)  # another search looks for five more
        self.assertTrue(dismissed <= set(focus["decided"]))  # dismissed and assessed jobs are not rediscovered
        back = active[6]
        self.w.restore(P, back["posting_id"])
        self.assertEqual(self.w.active_match_count(P), 6)
        hist = [h for h in self.w.job_activity(P) if back["posting_id"] in json.dumps(h)]
        self.assertTrue(any("dismiss" in json.dumps(h).lower() for h in hist))  # restored with its history
        self.assertTrue(any("restore" in json.dumps(h).lower() for h in hist))
        stretch = next(r for r in self.w.rows(P)["rows"] if is_active_match(r) and r["fit_strength"] == "stretch")
        self.assertEqual(self.w.prepare(P, stretch["search_dir"], stretch["posting_id"])["status"], "queued")


class TestRequirementsNotIdentifiedStaysHeld(Base):
    def test_a_review_flag_holds_the_job_in_jobs_and_in_the_preparation_gate(self):
        self.search()
        r = next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["current_disposition"] == "recommended")
        path = Path(r["search_dir"]) / r["brief_file"]
        entry = json.loads(path.read_text(encoding="utf-8"))
        entry["brief"]["requirements_not_identified"] = True  # as recorded by the Scout for such a posting
        path.write_text(json.dumps(entry), encoding="utf-8")
        row = next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["posting_id"] == r["posting_id"])
        self.assertEqual(row["current_disposition"], "held")
        self.assertIn("needs your review", "; ".join(row["unresolved_mandatory"]))
        self.assertNotEqual(self.w.prepare("dana-whitcombe", r["search_dir"], r["posting_id"])["status"], "queued")
