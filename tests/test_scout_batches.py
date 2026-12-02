"""The Scout page shows batched discovery decisions per job (2026-12-01).

One model request decides several jobs (record_decisions); software retrieves the postings (next_prospects). The page
must show each job's own recorded information, decision and outcome, label automatic steps as automatic, never invent
a missing detail, and keep the historical decision apart from the job's current status. Offline only: fixture boards,
scripted model, no key, no model call.
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply import story as sy
from aiapply.accounts import AppStore
from aiapply.evidence import REPO_ROOT
from tests import light_fixture

PW = "correct horse battery"


def call(seq, step, tool, args):
    return {"seq": seq, "kind": "tool_call", "actor": "scout model", "selected_by": "LIVE model", "session": "scout-1",
            "agent_step": step, "tool": tool, "arguments": args}


def obs(seq, step, tool, result, ok=True):
    return {"seq": seq, "kind": "observation", "actor": "deterministic tool", "agent": "scout", "session": "scout-1",
            "agent_step": step, "tool": tool, "ok": ok, "result": result}


def prospect(pid, title):
    return {"posting_id": pid, "title": title, "employer": "Acme", "location": "Remote", "required": ["SQL"],
            "why_ranked": ["occupation: data analysis"]}


def dec(pid, decision="recommend", **kw):
    return {"posting_id": pid, "decision": decision, "fit_strength": kw.get("fit", "reasonable"),
            "reason": kw.get("reason", f"reason for {pid}"), "evidence_ids": kw.get("ev", ["job-01"]),
            "apparent_gaps": kw.get("gaps", []), "to_confirm": [], "question": None, "condition": None,
            "other_blockers": []}


EVENTS = [
    {"seq": 1, "kind": "handoff"},
    call(2, 1, "next_prospects", {"why": "x"}),
    {"seq": 3, "kind": "source_fetch_posting", "actor": "provider response", "posting_id": "a"},  # automatic, not a choice
    obs(4, 1, "next_prospects", {"prospects": [prospect("a", "Analyst"), prospect("b", "Welder"),
                                               prospect("c", "Planner"), prospect("d", "Buyer"),
                                               prospect("e", "Never decided")]}),
    call(5, 2, "record_decisions", {"decisions": [dec("a", fit="strong", gaps=["Tableau"]), dec("b", "skip", fit=None),
                                                  dec("c"), dec("d", reason="", ev=[])]}),
    obs(6, 2, "record_decisions", {"results": [
        {"posting_id": "a", "accepted": True, "recorded": "recommended", "fit_strength": "reasonable"},
        {"posting_id": "b", "accepted": True, "recorded": "skipped"},
        {"posting_id": "c", "accepted": False, "problems": ["evidence_ids: unknown evidence id job-99"]},
        {"posting_id": "d", "accepted": True, "recorded": "needs_answer", "questions": ["Are you a U.S. person?"],
         "note": "asked by the software from the posting's required lines"}]}),
    call(7, 3, "record_decisions", {"decisions": [dec("c", reason="corrected reason for c")]}),
    obs(8, 3, "record_decisions", {"results": [{"posting_id": "c", "accepted": True, "recorded": "recommended",
                                                "fit_strength": "reasonable"}]}),
    call(9, 4, "next_prospects", {"why": "x"}),
    obs(10, 4, "next_prospects", {"prospects": [prospect("f", "Late"), prospect("g", "Late 2")]}),
    call(11, 5, "record_decisions", {"decisions": [dec("f"), dec("g")]}),
    obs(12, 5, "record_decisions", {"results": [
        {"posting_id": "f", "accepted": True, "recorded": "recommended", "fit_strength": "reasonable"},
        {"posting_id": "g", "accepted": False, "kept_for_later": True, "problems": ["the target of 10 is already reached"]}]}),
]


class TestMapping(unittest.TestCase):
    def setUp(self):
        self.b = sy.discovery_batches(EVENTS)

    def test_each_job_gets_its_own_part_of_the_shared_request(self):
        self.assertEqual(len(self.b), 2)
        b1 = self.b[0]
        self.assertEqual(b1["order"], ["a", "b", "c", "d", "e"])
        self.assertEqual(len(b1["decide"]), 2)  # two model requests in this batch (the first, then a correction)
        a, b = sy.job_story(b1["jobs"]["a"]), sy.job_story(b1["jobs"]["b"])
        self.assertEqual((a["decision"], a["reason"], a["gaps"]), ("Recommend", "reason for a", ["Tableau"]))
        self.assertEqual((b["decision"], b["final"]["state"]), ("Skip", "skipped"))
        self.assertEqual(a["shared_with"], 4)  # decided together with three others in one request
        self.assertEqual(b1["jobs"]["a"]["prospect"]["title"], "Analyst")

    def test_a_refused_decision_and_its_correction_stay_with_their_job(self):
        c = sy.job_story(self.b[0]["jobs"]["c"])
        self.assertEqual(c["final"]["state"], "recommended")
        self.assertEqual(c["reason"], "corrected reason for c")
        self.assertEqual(len(c["earlier_refusals"]), 1)
        self.assertIn("job-99", c["earlier_refusals"][0]["text"])

    def test_automatic_steps_are_attributed_to_software(self):
        a = sy.job_story(self.b[0]["jobs"]["a"])
        self.assertIn("automatic rule", a["fit_note"])  # strong -> reasonable was not the model's label
        d = sy.job_story(self.b[0]["jobs"]["d"])
        self.assertEqual((d["asked_by"], d["model_question"]), ("software", None))
        g = sy.job_story(self.b[1]["jobs"]["g"])
        self.assertEqual(g["final"]["state"], "kept_for_later")
        self.assertIn("automatic rule", g["final"]["text"])
        # only model-selected tool calls form steps; a provider fetch is not a model choice
        self.assertTrue(all(c["call"]["actor"] == "scout model" for b in self.b for c in b["decide"]))

    def test_missing_details_are_reported_as_not_recorded_never_invented(self):
        d = sy.job_story(self.b[0]["jobs"]["d"])
        self.assertEqual((d["reason"], d["evidence_ids"]), ("", []))
        e = sy.job_story(self.b[0]["jobs"]["e"])
        self.assertIsNone(e["decision"])
        self.assertIn("no decision about it was recorded", e["final"]["text"])

    def test_batch_titles_count_one_request_for_several_jobs(self):
        self.assertEqual(sy.batch_title(self.b[1]),
                         "Batch 2: 2 jobs retrieved automatically · decided in 1 model request: 1 recommended, "
                         "1 kept for later")

    def test_a_recheck_has_no_retrieval_and_says_so(self):
        ev = [call(1, 1, "record_decisions", {"decisions": [dec("a", reason="your answer covers the travel line")]}),
              obs(2, 1, "record_decisions", {"results": [{"posting_id": "a", "accepted": True,
                                                         "recorded": "recommended", "fit_strength": "reasonable"}],
                                            "search_finished": True})]
        b = sy.discovery_batches(ev)
        self.assertEqual(len(b), 1)
        self.assertIsNone(b[0]["fetch_call"])
        self.assertIn("supplied for a recheck", sy.batch_title(b[0]))
        self.assertEqual(sy.job_story(b[0]["jobs"]["a"])["reason"], "your answer covers the travel line")

    def test_runs_without_batches_keep_the_step_view(self):
        self.assertEqual(sy.discovery_batches([call(1, 1, "recommend_posting", {"posting_id": "a"})]), [])

    def test_readable_names_say_who_picks_the_postings(self):
        self.assertIn("software picks them", sy.ACTIONS["next_prospects"])
        self.assertIn("one request", sy.ACTIONS["record_decisions"])


class TestScoutPage(unittest.TestCase):
    """The real page in Streamlit's AppTest after a scripted light search (no model call)."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-scoutb-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_DATA_ROOT=str(self.root), AIAPPLY_NO_DOTENV="1",
                   AIAPPLY_PROVIDER_FACTORY="tests.light_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.light_fixture:sources")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.set_setting("paid_enabled", True)
        light_fixture.CALLS.clear()
        saved = dict(light_fixture.PLAN)
        self.addCleanup(lambda: (light_fixture.PLAN.clear(), light_fixture.PLAN.update(saved)))
        from tests.pool_fixture import TITLES
        light_fixture.PLAN["skip_titles"] = [t for t in TITLES if t not in ("Inventory Analyst", "Operations Analyst")]
        from aiapply.live import Workspace
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        self.w.find_more("dana-whitcombe", request_id="r1")
        self.rows = self.w.rows("dana-whitcombe")["rows"]

    def page(self):
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(str(REPO_ROOT / "streamlit_app.py"), default_timeout=240)
        at.query_params["candidate"] = "dana-whitcombe"  # the recorded fixture run is Dana's
        at.run()
        at.text_input(key="si_user").input("alice")
        at.text_input(key="si_pw").input(PW)
        next(b for b in at.button if b.label == "Sign in").click().run()
        return at

    @staticmethod
    def text(at):
        return "\n".join(m.value for m in at.markdown)

    def open_why(self, at, row):
        at.session_state["scout_job"] = row["posting_id"]
        at.session_state["view_run"] = row["row_run_id"]
        at.session_state["page"] = "Scout"
        return at.run()

    def test_why_this_result_opens_that_jobs_own_decision_and_switching_jobs_changes_it(self):
        rec = next(r for r in self.rows if r["current_disposition"] == "recommended")
        skip = next(r for r in self.rows if r["current_disposition"] == "skipped")
        at = self.open_why(self.page(), rec)
        self.assertFalse(at.exception, [str(e.value)[:300] for e in at.exception])
        t = self.text(at)
        self.assertIn(f"for {rec['title']}.", t)  # that job's own reason
        self.assertIn("decided in 1 model request", t)
        self.assertIn("The Scout asked for the next postings.", t)
        self.assertIn("Software picked", t)  # retrieval labelled automatic
        b = next(x for x in at.button if x.label.startswith(f"{skip['title']} · {skip['employer']}"))
        b.click().run()
        t2 = self.text(at)
        self.assertIn(f"a different occupation ({skip['title']})", t2)
        self.assertIn("In this run: ", t2)

    def test_historical_decision_stays_apart_from_the_current_status(self):
        light_fixture.PLAN["skip_titles"] = []
        job = next(r for r in self.rows if r["current_disposition"] == "recommended")
        self.w.dismiss("dana-whitcombe", job)
        row = next(r for r in self.w.rows("dana-whitcombe")["rows"] if r["posting_id"] == job["posting_id"])
        at = self.open_why(self.page(), {**row, "row_run_id": job["row_run_id"]})
        t = self.text(at)
        self.assertIn("In this run: ", t)
        self.assertIn("Status now: ", t)


if __name__ == "__main__":
    unittest.main()
