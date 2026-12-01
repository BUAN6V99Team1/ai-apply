"""Fit policy, targeted rechecks and avoidable refusals (2026-12-01), offline.

Built from recorded live cases in Sathya's Samwise searches (the runs themselves stay in the gitignored account
workspace; the postings here are FICTIONAL restatements with the same structure):

- Zipline "Mechanical Engineer, Production Test" was skipped after the candidate's travel answer. The recheck ran
  under an older strict instruction text ("Skip clear minimum-qualification mismatches") and rebuilt the assessment
  from 3 of its 9 items. A skip whose own assessment shows a credible connection now gets one reminder, the recheck
  keeps the saved items it does not restate, and every Scout session uses one fit policy.
- 36% of six runs' spend went to refused or repeated actions: exact quotes over 300 characters, qualifiers shown
  by the cited record outside the quoted part, a "met" label on an answer, a "strong" label with a gap, and accepted
  recommendations submitted again. Corrections now restate only the changed items.
SCRIPTED submissions, real tools. They check mechanics, not that a live model decides better.
"""

from __future__ import annotations

import json
import unittest

from aiapply.candidates import get_candidate
from aiapply.postings import Posting
from aiapply.scout import support
from aiapply.scout.tools import ScoutWorld

SAM = get_candidate("samwise-gamgee").profile
PV = SAM.version
TEST_REQS = [
    "2+ years building production test systems, automated test equipment, or end-of-line testers for "
    "electro-mechanical products.",
    "BS in Electrical, Mechatronics, Mechanical, Computer Engineering, or equivalent experience.",
    "Proficiency with embedded interfaces (CAN, UART, Ethernet, I2C, SPI, USB).",
    "Track record of delivering measurable production improvements and owning metrics reporting.",
    "Travel to other sites or vendor locations may be required for launches and validations.",
]


def world(bullets=TEST_REQS, pid="fx:z", focus=False, prior=None):
    text = "FICTIONAL posting.\n\nWhat You'll Need\n" + "".join(f"- {b}\n" for b in bullets)
    w = ScoutWorld(profile=SAM, postings={pid: Posting(pid, "Mechanical Engineer, Production Test", "Fixture Co",
                                                       "South San Francisco, CA", "", "", "fixture", text)},
                   employers=["Fixture Co"], history={}, discovery=True, search_preferences={"us_wide": True},
                   focus={pid} if focus else set(), targeted=focus,
                   prior_assessments={pid: prior} if prior else {})
    w.execute("read_posting", json.dumps({"posting_id": pid}))
    return w


def req(text, status="not_established", refs=(), sup=None, required=True):
    out = {"requirement": text, "required": required, "status": status, "evidence_refs": [f"{PV}:{r}" for r in refs]}
    if sup is not None:
        out.update(support=[{"ref": f"{PV}:{r}", "passage": p} for r, p in sup], explanation="SCRIPTED.",
                   posting_alternative=None)
    return out


DEGREE = req(TEST_REQS[1], "met", ["edu-03"], [("edu-03", "B.S. in Mechanical Engineering")])
RESULTS = req(TEST_REQS[3], "met", ["job-02"], [("job-02", "Pinecrest Beverage Systems — IT Administrator & "
                                                           "Production Engineer")])
SAVED = [req(TEST_REQS[0]), DEGREE, req(TEST_REQS[2]), RESULTS, req(TEST_REQS[4])]


def call(w, tool, pid="fx:z", **args):
    base = {"posting_id": pid}
    if tool == "recommend_posting":
        base.update(unresolved_gaps=[], fit_reason="SCRIPTED: production engineering background.", material_gap="",
                    fit_strength=args.pop("fit_strength", "stretch"))
    if tool == "skip_posting":
        base.update(reason=args.pop("reason", "SCRIPTED: the core test-system requirement is not established."))
    base.update(args)
    return w.execute(tool, json.dumps(base))


class TestZiplineRecheck(unittest.TestCase):
    """The recorded case: a saved assessment with four items met and three ordinary gaps, rechecked after the answer."""

    def prior(self):
        return {"disposition": "needs_answer", "question": {"requirements": SAVED}, "recorded_in_run": "search-x"}

    def test_the_recheck_keeps_saved_items_it_does_not_restate(self):
        w = world(focus=True, prior=self.prior())
        out = call(w, "skip_posting", requirements=[req(TEST_REQS[0])])  # the live recheck restated only a few items
        self.assertFalse(out.ok)
        msg = json.dumps(out.output)
        self.assertIn("records 2 required item(s) as met", msg)  # the merged assessment, not just the restated item
        self.assertIn("stretch recommendation", msg)
        self.assertEqual(len(w.drafts["fx:z"]), 5)

    def test_after_the_reminder_a_stretch_recommendation_reuses_the_saved_items(self):
        w = world(focus=True, prior=self.prior())
        call(w, "skip_posting", requirements=[])
        out = call(w, "recommend_posting", requirements=[])  # nothing restated: every saved item is kept
        self.assertTrue(out.ok, out.output)
        brief = w.dispositions["fx:z"]["brief"]
        self.assertEqual(brief["fit_strength"], "stretch")
        self.assertEqual(len(brief["requirements"]), 5)
        self.assertIn(TEST_REQS[0], brief["gaps"])  # ordinary gaps disclosed, never marked met
        self.assertIn(TEST_REQS[4], brief["to_confirm"])  # travel stays to confirm

    def test_the_scouts_second_skip_stands(self):
        w = world(focus=True, prior=self.prior())
        call(w, "skip_posting", requirements=[])
        out = call(w, "skip_posting", requirements=[], reason="SCRIPTED: no test-system background at all.")
        self.assertTrue(out.ok, out.output)
        self.assertEqual(w.dispositions["fx:z"]["disposition"], "skipped")

    def test_a_skip_without_a_credible_connection_is_not_reminded(self):
        w = world()
        out = call(w, "skip_posting", requirements=[req(t) for t in TEST_REQS])
        self.assertTrue(out.ok, out.output)

    def test_a_contradicted_requirement_skip_is_not_reminded(self):
        w = world()
        reqs = [dict(SAVED[0], status="contradicted", evidence_refs=[f"{PV}:job-02"])] + SAVED[1:]
        self.assertTrue(call(w, "skip_posting", requirements=reqs).ok)


class TestQuestionsAndTravel(unittest.TestCase):
    def test_a_travel_question_is_asked_unless_a_saved_answer_covers_its_scope(self):
        # 2026-12-01 (later the same day): the blanket "travel needs no question" rule was reversed at Sathya's request
        w = world()
        out = call(w, "ask_candidate", question="Are you willing to travel up to 15%?",
                   blocking_requirement=TEST_REQS[4], requirements=SAVED)
        self.assertTrue(out.ok, out.output)
        w2 = world()
        w2.answer_items["ae:m1@v1"] = {"question": "Are you willing to travel to other sites as needed?",
                                       "answer": "Yes", "ref": "ae:m1@v1", "status": "answered"}
        again = call(w2, "ask_candidate", question="Are you willing to travel?", blocking_requirement=TEST_REQS[4],
                     requirements=SAVED)
        self.assertFalse(again.ok)
        self.assertIn("already covers this travel condition", json.dumps(again.output))


class TestCheaperCorrections(unittest.TestCase):
    def test_a_correction_restates_only_the_changed_item(self):
        w = world()
        bad = dict(DEGREE, support=[{"ref": f"{PV}:edu-03", "passage": "Bachelor of Science, mechanical"}])
        first = call(w, "recommend_posting", requirements=[req(TEST_REQS[0]), bad] + SAVED[2:])
        self.assertFalse(first.ok)
        self.assertIn("restate just the items you change", json.dumps(first.output))
        second = call(w, "recommend_posting", requirements=[DEGREE])  # only the fixed item
        self.assertTrue(second.ok, second.output)
        self.assertEqual(len(w.dispositions["fx:z"]["brief"]["requirements"]), 5)

    def test_a_second_contract_problem_records_the_item_as_a_gap_instead_of_refusing_again(self):
        w = world()
        bad = dict(DEGREE, support=[{"ref": f"{PV}:edu-03", "passage": "Bachelor of Science, mechanical"}])
        call(w, "recommend_posting", requirements=[req(TEST_REQS[0]), bad] + SAVED[2:])
        out = call(w, "recommend_posting", requirements=[bad])
        self.assertTrue(out.ok, out.output)
        item = w.dispositions["fx:z"]["brief"]["requirements"][1]
        self.assertEqual((item["status"], item["support_not_shown"]), ("not_established", True))  # never met

    def test_an_exact_long_passage_is_accepted(self):
        line = SAM.resolve(f"{PV}:skill-01").text.strip()
        self.assertGreater(len(line), 300)
        sql = "Proficiency in SQL and Python for analysis."
        w = world([sql])
        out = call(w, "recommend_posting", fit_strength="strong",
                   requirements=[req(sql, "met", ["skill-01"], [("skill-01", line)])])
        self.assertTrue(out.ok, out.output)

    def test_a_qualifier_shown_by_the_cited_record_outside_the_quote_counts(self):
        # the degree heading quoted; "manufacturing" appears in the same cited record's coursework line
        reqs = [{"requirement": "Engineering degree with manufacturing coursework.", "required": True,
                 "status": "met", "evidence_refs": [f"{PV}:edu-03"],
                 "support": [{"ref": f"{PV}:edu-03", "passage": "B.S. in Mechanical Engineering"}],
                 "explanation": "SCRIPTED.", "posting_alternative": None}]
        problems, flagged = support.check(reqs, "", SAM.resolve)
        self.assertEqual((problems, flagged), ([], []))

    def test_extensive_years_need_dates_that_cover_them(self):
        r = ("Extensive years of hands-on industry data science experience.")
        reqs = [{"requirement": r, "required": True, "status": "met", "evidence_refs": [f"{PV}:job-01"],
                 "support": [{"ref": f"{PV}:job-01", "passage": "Conduct observational analyses using Python, R, SAS, "
                                                               "and SQL"}],
                 "explanation": "SCRIPTED.", "posting_alternative": None}]
        _, flagged = support.check(reqs, "", SAM.resolve)
        self.assertTrue(flagged and "5+ years" in flagged[0]["not_shown"][0], flagged)  # a 2026 role is not "extensive"

    def test_a_met_label_on_an_answer_is_relabelled_not_refused(self):
        w = world()
        w.answered_memory.update({"ae:mem-1@v1"})
        w._merged("fx:z", [req(TEST_REQS[4], "met", ())])
        r = w._merged("fx:z", [{"requirement": TEST_REQS[4], "required": True, "status": "met",
                                "evidence_refs": ["ae:mem-1@v1"]}])
        self.assertEqual([x["status"] for x in r], ["candidate_confirmed"])  # merged by wording, relabelled

    def test_strong_with_a_gap_is_recorded_as_reasonable(self):
        w = world()
        out = call(w, "recommend_posting", fit_strength="strong", requirements=SAVED)
        self.assertTrue(out.ok, out.output)
        self.assertEqual(w.dispositions["fx:z"]["brief"]["fit_strength"], "reasonable")

    def test_an_accepted_recommendation_sent_again_changes_nothing(self):
        w = world()
        self.assertTrue(call(w, "recommend_posting", requirements=SAVED).ok)
        again = call(w, "recommend_posting", requirements=SAVED, fit_strength="strong")
        self.assertTrue(again.ok)
        self.assertEqual(again.output["recorded"], "already recommended (unchanged)")
        self.assertEqual(w.dispositions["fx:z"]["brief"]["fit_strength"], "stretch")


class TestFirstFreshStartRun(unittest.TestCase):
    """The first fresh-start verification search (2026-12-01, search-20261201T020134Z-199c47): six refused or repeated
    requests out of 24, and a Zipline match lost after a false 'assemblies' industry signal."""

    def test_a_near_exact_quote_is_repaired_to_the_records_own_wording(self):
        line = SAM.resolve(f"{PV}:job-02").text.splitlines()
        target = next(x for x in line if "Microsoft 365" in x).lstrip("- ").strip()
        near = target.replace(", handling", " handling")  # one punctuation difference
        req_ = {"requirement": "IT administration experience.", "required": True, "status": "met",
                "evidence_refs": [f"{PV}:job-02"], "support": [{"ref": f"{PV}:job-02", "passage": near}],
                "explanation": "SCRIPTED.", "posting_alternative": None}
        problems, _ = support.check([req_], "", SAM.resolve)
        self.assertEqual(problems, [])
        self.assertEqual(req_["support"][0]["passage"], target)  # the record's wording, not the model's
        self.assertTrue(req_["support_repaired"])
        far = dict(req_, support=[{"ref": f"{PV}:job-02", "passage": "Ran a global data center fleet"}])
        self.assertTrue(support.check([far], "", SAM.resolve)[0])  # a different statement is still refused

    def test_an_alternative_not_copied_from_the_requirement_is_dropped_not_refused(self):
        r = "Proficiency in 3D CAD; Siemens NX preferred."
        req_ = {"requirement": r, "required": True, "status": "met", "evidence_refs": [f"{PV}:edu-03"],
                "support": [{"ref": f"{PV}:edu-03", "passage": "B.S. in Mechanical Engineering"}],
                "explanation": "SCRIPTED.", "posting_alternative": "SolidWorks experience acceptable"}
        problems, _ = support.check([req_], "", SAM.resolve)
        self.assertEqual(problems, [])
        self.assertIsNone(req_["posting_alternative"])

    def test_an_industry_signal_alone_becomes_a_gap_without_a_refusal(self):
        cad = "Strong CAD and documentation skills: able to own 3D assemblies and 2D detail drawings."
        w = world([cad, TEST_REQS[1]])
        # a cited record that never mentions assemblies (job-01, the data-science role)
        item = req(cad, "met", ["job-01"], [("job-01", "Translate analytical results into visualizations, reports, and "
                                                       "presentations")])
        out = call(w, "recommend_posting", requirements=[item, DEGREE])
        self.assertTrue(out.ok, out.output)  # no paid refusal; the job is a match
        brief = w.dispositions["fx:z"]["brief"]
        self.assertEqual(brief["requirements"][0]["status"], "not_established")  # never recorded as met
        self.assertIn(cad, brief["gaps"])

    def test_review_assessment_returns_the_refused_draft(self):
        w = world()
        bad = dict(DEGREE, support=[{"ref": f"{PV}:edu-03", "passage": "A doctorate in fluid dynamics"}])
        self.assertFalse(call(w, "recommend_posting", requirements=[bad] + SAVED[2:]).ok)
        out = w.execute("review_assessment", json.dumps({"posting_id": "fx:z"}))
        self.assertTrue(out.ok)
        self.assertGreaterEqual(len(out.output["last_attempt_requirements"]), 4)  # plus any added as not assessed


class TestClearanceAnswerScope(unittest.TestCase):
    """Live recheck 2026-12-01 (demo-test, search-20261201T022120Z-fbde05): a FICTIONAL labelled test answer "eligible to
    obtain and maintain a Secret clearance" was cited for "Currently possesses ... an active Secret clearance"."""
    REQ = "Currently possesses and is able to maintain an active U.S. Secret security clearance"

    def signals(self, question, answer, requirement=REQ):
        from types import SimpleNamespace
        rec = SimpleNamespace(text=f"Question: {question}\nAnswer: {answer}", title=question, answer=answer)
        item = {"requirement": requirement, "required": True, "status": "candidate_confirmed",
                "evidence_refs": ["ae:m@v1"], "support": None}
        out = support._answer_signals(0, item, lambda _r: rec, {"ae:m@v1"}, None, [])
        return out["not_shown"] if out else []

    def test_eligibility_to_obtain_does_not_show_a_clearance_held_now(self):
        q = "Do you currently have, or are you able to obtain and maintain, an active U.S. Secret security clearance?"
        self.assertIn("current clearance: the answer states eligibility, not a clearance held now",
                      self.signals(q, "Yes, I am eligible to obtain and maintain a U.S. Secret security clearance."))
        self.assertTrue(self.signals(q, "Yes."))  # a plain yes to an either-or question shows neither alone

    def test_a_yes_to_a_question_about_a_current_clearance_counts(self):
        self.assertEqual(self.signals("Do you currently hold an active U.S. Secret security clearance?", "Yes."), [])

    def test_an_eligibility_requirement_is_met_by_eligibility(self):
        self.assertEqual(self.signals("Are you able to obtain a U.S. Secret clearance?", "Yes.",
                                      "Eligible to obtain and maintain an active U.S. Secret security clearance"), [])


class TestOnePolicy(unittest.TestCase):
    def test_every_live_scout_text_uses_the_same_fit_rules(self):
        from aiapply.scout import agent
        for text in (agent.LIVE_DISCOVERY_INSTRUCTIONS, agent.POOL_DISCOVERY_INSTRUCTIONS):
            self.assertIn(agent.FIT_AND_EVIDENCE_RULES, text)
            self.assertNotIn("Skip clear minimum-qualification mismatches", text)
            self.assertNotIn("never cite them as refs", text)
        self.assertIn("not a reason to skip", agent.FIT_AND_EVIDENCE_RULES)
        self.assertIn("ask a clear travel question that states the frequency or percentage", agent.FIT_AND_EVIDENCE_RULES)
        self.assertIn("expected, never as completed", agent.FIT_AND_EVIDENCE_RULES)

    def test_a_targeted_recheck_without_a_pool_gets_the_live_text(self):
        from aiapply.scout.agent import FIT_AND_EVIDENCE_RULES, instructions_for
        w = world(focus=True)
        w.us_only = True
        text, _ = instructions_for(w)
        self.assertIn(FIT_AND_EVIDENCE_RULES, text)


class TestRecheckExplanation(unittest.TestCase):
    def test_the_explanation_names_what_the_answer_confirmed_and_what_still_stands(self):
        from aiapply.live import recheck_explanation
        recs = [{"clar_id": "mem-1", "status": "answered"}]
        confirmed = req(TEST_REQS[4], "candidate_confirmed", ())
        confirmed["evidence_refs"] = ["ae:mem-1@v1"]
        disp = {"disposition": "recommended", "held": False,
                "brief": {"fit_strength": "stretch", "requirements": SAVED[:4] + [confirmed]}}
        text = recheck_explanation(disp, recs, {"question": {"requirements": SAVED}})
        self.assertTrue(text.startswith("Your answer confirmed: Travel to other sites"), text)
        self.assertIn("now a stretch match", text)
        self.assertIn("gaps disclosed: 2+ years building production test systems", text)
        skipped = {"disposition": "skipped", "skip": {"reason": "no test background", "requirements": SAVED}}
        self.assertIn("was not recommended because: no test background", recheck_explanation(skipped, recs, None))
        self.assertIn("did not cite it", recheck_explanation(skipped, recs, None))


class TestPreferredClauseScope(unittest.TestCase):
    def test_a_preferred_clause_inside_a_required_item_does_not_mark_the_item_preferred(self):
        from aiapply import story as sy
        line = ("3+ years of experience working with large-scale ETL systems (implementation, strategy, and "
                "maintenance), building clean, maintainable code and systems (Python preferred) in a production "
                "environment.")
        text = "FICTIONAL.\n\nQualifications\n- " + line + "\n"
        recorded = {"requirement": line, "required": True, "status": "not_established"}
        src = sy.requirement_source(line, sy.posting_sections(text))
        self.assertFalse(src["wording_preferred"])
        self.assertIsNone(sy.requirement_review(recorded, src))


if __name__ == "__main__":
    unittest.main()
