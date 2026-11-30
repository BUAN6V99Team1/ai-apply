"""What a saved answer establishes (memory scope, 2026-11-30), offline.

Live 2026-11-30 (Jordan, a fictional profile): the answer "Yes. I have a valid U.S. driver's license and reliable
personal transportation." to "Do you have a valid driver's license and reliable transportation?" was cited as
candidate_confirmed for "Ability to work independently in the field and travel between sites." The license answer
establishes the license; it does not establish willingness or availability to travel.

SCRIPTED submissions and real tools. The answers below are fictional test input. These tests show what the software
does with a citation (reminds once, then records the item as unknown: a point to confirm for travel, a blocker only for
a legal prerequisite); they do not show how a real model decides.
"""

from __future__ import annotations

import json
import unittest

from aiapply.additional_evidence import Snapshot, item_text, make_ref
from aiapply.candidates import get_candidate
from aiapply.postings import Posting
from aiapply.scout import support
from aiapply.scout.requirements import current_state
from aiapply.scout.tools import ScoutWorld

REN = get_candidate("renata-okafor").profile
PV = REN.version
Q_LIC = "Do you have a valid driver's license and reliable transportation?"
A_LIC = "Yes. I have a valid U.S. driver's license and reliable personal transportation."
Q_TRAVEL = "Are you able to travel between sites in the Houston area during a shift?"
A_TRAVEL = "Yes."
R_LIC = "A valid driver's license and reliable transportation."
R_TRAVEL = "Ability to work independently in the field and travel between sites."
R_LEGAL = "Must hold a valid commercial driver's license (CDL Class A)."


def answer(mid, q, a, posting="fx:1"):
    return {"ref": make_ref(mid, 1), "memory_id": mid, "version": 1, "status": "active", "topic": q, "question": q,
            "answer": a, "restriction": "", "text": item_text(q, a, None),
            "asked_for": {"posting_id": posting, "title": "", "employer": "", "this_job": True}}


def world(answers, *bullets):
    text = "FICTIONAL posting.\n\nRequirements:\n" + "".join(f"- {b}\n" for b in bullets)
    w = ScoutWorld(profile=REN, postings={"fx:1": Posting("fx:1", "Field Supervisor", "Fixture Co", "Houston, TX", "",
                                                          "", "fixture", text)},
                   employers=["Fixture Co"], history={}, discovery=True, search_preferences={"us_wide": True},
                   additional_evidence=lambda pid, txt: Snapshot(list(answers)))
    w.execute("read_posting", json.dumps({"posting_id": "fx:1"}))
    w.execute("check_history", json.dumps({"posting_id": "fx:1"}))
    return w


def confirmed(text, ref, passage=None):
    return {"requirement": text, "required": True, "status": "candidate_confirmed", "evidence_refs": [ref],
            "support": [{"ref": ref, "passage": passage}] if passage else None,
            "explanation": "SCRIPTED: the saved answer.", "posting_alternative": None}


def recommend(w, reqs):
    return w.execute("recommend_posting", json.dumps({
        "posting_id": "fx:1", "requirements": reqs, "unresolved_gaps": [], "fit_reason": "SCRIPTED fit reason.",
        "material_gap": "", "fit_strength": "reasonable"}))


LIC = answer("mem-aaaaaaaaaa", Q_LIC, A_LIC)
TRAVEL = answer("mem-bbbbbbbbbb", Q_TRAVEL, A_TRAVEL)


class TestWhatAnAnswerShows(unittest.TestCase):
    def check(self, req, ans, passage=None):
        rec = lambda ref: type("R", (), {"text": f"Question: {ans['question']}\nAnswer: {ans['answer']}",  # noqa: E731
                                          "title": ans["question"], "answer": ans["answer"]})()
        return support.check([confirmed(req, ans["ref"], passage)], "", rec, answers={ans["ref"]})

    def test_a_license_answer_shows_the_license_but_not_travel(self):
        self.assertEqual(self.check(R_LIC, LIC), ([], []))
        problems, flagged = self.check(R_TRAVEL, LIC, "Answer: Yes. I have a valid U.S. driver's license")
        self.assertEqual(problems, [])
        self.assertEqual(flagged[0]["not_shown"], ["travel: travel"])

    def test_a_short_yes_counts_with_the_question_it_answers(self):
        self.assertEqual(self.check(R_TRAVEL, TRAVEL), ([], []))

    def test_years_are_not_read_into_an_answer_that_states_none(self):
        _, flagged = self.check("3+ years supervising field teams", LIC)
        self.assertIn("3+ years", flagged[0]["not_shown"][0])

    def test_a_passage_must_come_from_the_cited_answer(self):
        problems, _ = self.check(R_LIC, LIC, "Yes, I will travel anywhere.")
        self.assertIn("not an exact excerpt of the answer", problems[0])


class TestRecordedDecision(unittest.TestCase):
    def test_the_live_case_reminds_once_then_keeps_the_license_and_leaves_travel_to_confirm(self):
        w = world([LIC], R_LIC, R_TRAVEL)
        reqs = [confirmed(R_LIC, LIC["ref"]), confirmed(R_TRAVEL, LIC["ref"])]
        first = recommend(w, reqs)
        self.assertFalse(first.ok)
        msg = json.dumps(first.output)
        self.assertIn("travel", msg)
        self.assertIn("establishes only what its question and answer state", msg)
        second = recommend(w, reqs)  # the model insists: recorded, the job not held for travel
        self.assertTrue(second.ok, second.output)
        self.assertEqual(second.output["recorded"], "recommended")
        self.assertIn("not_established_by_the_cited_answer", second.output)
        brief = w.dispositions["fx:1"]["brief"]
        state = current_state("recommended", brief["requirements"], [], [])
        by = {r["requirement"]: r for r in state["requirements"]}
        self.assertEqual(by[R_LIC]["status"], "candidate_confirmed")  # the license stays confirmed
        self.assertEqual(by[R_TRAVEL]["status"], "not_established")  # unknown, not a "no"
        self.assertEqual(state["to_confirm"], [R_TRAVEL])
        self.assertEqual(state["current_disposition"], "recommended")  # a worthwhile job is not hidden

    def test_an_answer_that_states_travel_is_accepted_at_once(self):
        w = world([LIC, TRAVEL], R_LIC, R_TRAVEL)
        out = recommend(w, [confirmed(R_LIC, LIC["ref"]), confirmed(R_TRAVEL, TRAVEL["ref"])])
        self.assertTrue(out.ok, out.output)
        self.assertNotIn("not_established_by_the_cited_answer", out.output)

    def test_a_legal_license_the_answer_does_not_state_holds_the_job(self):
        w = world([LIC], R_LEGAL)
        reqs = [confirmed(R_LEGAL, LIC["ref"])]
        self.assertFalse(recommend(w, reqs).ok)
        out = recommend(w, reqs)
        self.assertEqual(out.output["recorded"], "held")
        state = current_state("recommended", w.dispositions["fx:1"]["brief"]["requirements"], [], [])
        self.assertEqual(state["current_disposition"], "held")  # unknown legal prerequisite: pending, not a no


if __name__ == "__main__":
    unittest.main()
