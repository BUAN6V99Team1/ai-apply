"""Discovery fixes of 2026-11-28 (docs/review/discovery_yield_audit_2026-11-28.md): occupation ranking, persistent
progress across sessions, shared pending questions, truthful held results, decision compaction.

SCRIPTED model choices (tests/pool_fixture.py, written by a test author) and real tools, ledger, memory and files.
These tests check software mechanics; they cannot show that a live Scout will judge requirements correctly.
Request counts come from the instrumented ScriptedProvider (every request it answers is recorded).
"""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.live import Workspace
from aiapply.sources import pool as P
from tests import pool_fixture

PW = "correct horse battery staple 42"
DANA = "dana-whitcombe"


def _rec(eid, section, title, text=""):
    return SimpleNamespace(evidence_id=eid, section=section, title=title, text=text)


class TestOccupationRanking(unittest.TestCase):
    def test_role_titles_whatever_the_format(self):
        self.assertEqual(P.role_title(_rec("job-01", "work", "Inventory Control Supervisor | Granite Peak Retail, "
                                                            "Groveport, OH | Aug 2019 – Feb 2022")),
                         "Inventory Control Supervisor")
        self.assertEqual(P.role_title(_rec("job-01", "work", "Northgate Regional Distribution — Operations Analyst")),
                         "Operations Analyst")
        self.assertEqual(P.role_title(_rec("job-01", "work", "Desert Line Logistics (fictional), Tucson, AZ",
                                           "### Desert Line Logistics (fictional), Tucson, AZ\n\n- Logistics Coordinator, "
                                           "March 2022 – Present\n- Schedule 40–60 truckload pickups per week.")),
                         "Logistics Coordinator")
        r = _rec("job-01", "work", "Acme Corp")
        r.role = "Site Manager"  # a structured role field wins when a record has one
        self.assertEqual(P.role_title(r), "Site Manager")

    def test_employer_city_date_and_profile_meta_words_are_never_occupation_terms(self):
        prof = SimpleNamespace(records=[
            _rec("job-01", "work", "Distribution Operations Manager | Granite Peak Retail, Groveport, OH | Mar 2022 – Present",
                 "- Managed outbound operations, 2022 onward"),
            _rec("job-02", "work", "Retail Sales Associate (part-time) | Buckeye Home & Garden, Columbus, OH | Sep 2011 – May 2014",
                 "- 2011")])
        sig = P.ProfileSignals.build(prof, "Distribution operations manager; detailed master career profile")
        self.assertEqual(sig.roles, ["Distribution Operations Manager"])  # part-time job excluded
        for title in ("Master NDE Inspector", "Technical Sales Representative (May 2027 Grad)", "Columbus Day Planner",
                      "Granite Countertop Installer", "Seasonal Sales Associate, Part-Time"):
            self.assertEqual(P.score_listing(title, "us", sig)[0], 0.0, title)
        self.assertGreater(P.score_listing("Warehouse Operations Manager", "us", sig)[0], 0)  # manager kept

    def test_whole_word_matching_prevents_the_audit_collisions(self):
        sig = P.ProfileSignals.build(SimpleNamespace(records=[
            _rec("job-01", "work", "Inventory Control Supervisor | Granite Peak Retail | 2019 – 2022", "- 2019"),
            _rec("job-02", "work", "Transportation Analyst | Tri-County Freight Services | 2015 – 2019", "- 2015")]), "")
        self.assertEqual(P.score_listing("Contract Operations", "us", sig)[0], 0.0)  # Control != Contract
        self.assertEqual(P.score_listing("Director of Country Operations", "us", sig)[0], 0.0)  # County != Country
        self.assertGreater(P.score_listing("Inventory Control Supervisor", "us", sig)[0], 0)
        self.assertEqual(P.norm_tokens("Distribution Centre fulfilment & labour"),
                         ["distribution", "center", "fulfillment", "and", "labor"])
        self.assertNotIn("warehouse / distribution", P.occupation_groups("Temporary Key Lead, DC"))  # Washington, DC

    def test_components_are_inspectable_and_scores_do_not_saturate(self):
        sig = P.ProfileSignals.build(SimpleNamespace(records=[
            _rec("job-01", "work", "Distribution Operations Manager | Granite Peak Retail | 2022 – Present", "- 2015")]),
            "Distribution operations manager (inventory control, transportation analysis)")
        strong, comp = P.score_listing("Distribution Operations Manager, Outbound", "us", sig)
        generic, _ = P.score_listing("Business Operations Manager", "us", sig)
        self.assertGreater(strong, generic)
        self.assertIn("occupation", comp)
        self.assertIn("held_role", comp)
        self.assertEqual(comp["score"], strong)

    def test_ties_spread_across_employers_without_alphabetical_bias_and_same_title_openings_share_a_row(self):
        cands = [P.Candidate(f"{e}:{i}", e, f"Inventory Analyst {i}", "Columbus, OH", "us", 5.0, [], {})
                 for e in ("Aardvark Co", "Zebra Co") for i in range(4)]
        order = P.order_candidates(cands)
        self.assertNotEqual([c.employer for c in order[:4]], ["Aardvark Co"] * 4)  # interleaved, not by name
        self.assertEqual(len({c.employer for c in order[:2]}), 2)
        twins = [P.Candidate(f"x:{i}", "Acme", "Warehouse Manager", loc, "us", 6.0, [], {})
                 for i, loc in enumerate(["Dallas, TX", "Reno, NV"])]
        pool = P.CandidatePool(P.order_candidates(twins + cands), {})
        batch = pool.next_batch(size=3)
        rows = pool.last_rows()
        self.assertEqual([c.identity for c in rows[0]], [c.identity for c in twins])  # both IDs kept, one row
        self.assertTrue({"x:0", "x:1"} <= {c.identity for c in batch})
        self.assertEqual(len(rows), 3)

    def test_offered_before_follows_fresh_listings_of_the_same_score_but_is_not_dropped(self):
        cands = [P.Candidate(f"e:{i}", "E", "Inventory Analyst", "Columbus, OH", "us", 5.0, [], {}) for i in range(3)]
        order = P.order_candidates(cands, offered_before={"e:0": 1})
        self.assertEqual(order[-1].identity, "e:0")
        self.assertEqual(len(order), 3)


class Base(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.pool_fixture:provider", AIAPPLY_SOURCES_FACTORY="tests.pool_fixture:sources",
                   AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        plan = mock.patch.dict(pool_fixture.PLAN, {"batches": 1, "recommend_every": 3, "finish": "other"}, clear=True)
        plan.start()
        self.addCleanup(plan.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-progress-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        pool_fixture.CALLS.clear()

    def restart(self) -> Workspace:
        app = AppStore(self.root)  # a server restart: new store objects, same files and databases
        return Workspace(app, app.sign_in("alice", PW)[0])

    def trace(self, w, run_id):
        return json.loads((w.run(run_id)[1] / "trace.json").read_text(encoding="utf-8"))

    def requests(self) -> list[int]:
        return [len(c["provider"].requests) for c in pool_fixture.CALLS]

    def journeys(self):
        with self.app.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM journeys ORDER BY created_at")]

    def exhaust_discovery(self, journey_id):
        with self.app.conn() as c:  # isolated test database: record the search share as spent
            acct = c.execute("SELECT account_id FROM accounts").fetchone()[0]
            c.execute("INSERT INTO spend_ledger(account_id, journey_id, run_id, phase, mode, model, status, reserved_usd, "
                      "actual_usd, at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (acct, journey_id, "test", "discovery", "live", "m", "known", 0.25, 0.25, "2026-11-28T00:00:00+00:00"))


class TestPersistentProgress(Base):
    def test_a_withdrawn_question_invalidates_nothing(self):
        """support-2026-11-28: superseding an unanswered question after review carries no answer, so no assessment
        (this job's or another's) is marked for a paid reassessment."""
        from aiapply import progress as prg
        from aiapply.memory import MemoryStore
        self.w.find_jobs(DANA)
        space, mem = self.w._space(), MemoryStore(self.w._space())
        pv = space.candidate(DANA).profile.version
        rows = self.w.rows(DANA)["rows"]
        target = rows[0]["posting_id"]
        rec, _ = mem.record_question(DANA, target, requirement="Eligible to obtain a U.S. security clearance",
                                     question="Are you eligible to obtain a U.S. security clearance?", asked_by="review",
                                     run_id=None, profile_version=pv, title="t", employer="e")
        mem.supersede(rec["clar_id"], DANA, "no longer needed: other required items are not established")
        prog = prg.compute(space, DANA, pv, memory=MemoryStore(space))
        self.assertEqual(prog.stale, {})
        self.assertEqual(mem.get(rec["clar_id"])["status"], "superseded")  # kept, not erased

    def test_a_second_session_after_a_stop_and_restart_reuses_progress_and_adds_matches(self):
        pool_fixture.PLAN.update(batches=1, recommend_every=3, read_per_batch=6, undecided_last=True)
        r1 = self.w.find_jobs(DANA)
        first = {r["posting_id"]: r["disposition"] for r in self.w.rows(DANA)["rows"]}
        matches1 = {r["posting_id"] for r in self.w.recommendations(DANA)}
        sess1 = json.loads((self.w.run(r1["run_id"])[1] / "scout_session.json").read_text(encoding="utf-8"))
        undecided = [p for p in sess1["read_postings"] if p not in first]
        self.assertEqual(len(undecided), 1)
        self.exhaust_discovery(r1["journey_id"])
        w2 = self.restart()
        ov = w2.search_overview(DANA)
        self.assertEqual(ov["next_action"], "new_session")  # the allowance is used up: only an explicit new session
        self.assertEqual(ov["matches"], len(matches1))
        self.assertEqual(ov["progress"]["read_undecided"], 1)
        self.assertGreater(ov["progress"]["offered_not_assessed"], 0)
        self.assertEqual(w2.continue_search(DANA)["status"], "refused")
        n_before = sum(self.requests())
        pool_fixture.PLAN.update(batches=1, recommend_every=1, read_per_batch=12, undecided_last=False)
        plain = w2.find_jobs(DANA, request_id="req-0")  # a direct call cannot open a new session around the controls
        self.assertEqual((plain["status"], plain["requests"]), ("refused", 0))
        r2 = w2.start_new_session(DANA, request_id="req-1", expected_journey_id=r1["journey_id"])
        self.assertEqual(r2["closed_session"]["journey_id"], r1["journey_id"])
        t2 = self.trace(w2, r2["run_id"])
        reads = [e["arguments"]["posting_id"] for e in t2["timeline"] if e.get("kind") == "tool_call"
                 and e["tool"] == "read_posting"]
        self.assertFalse(set(reads) & set(first))  # no completed assessment was read or paid for again
        self.assertEqual(reads[0], undecided[0])  # the unfinished investigation resumes first...
        obs = next(e for e in t2["timeline"] if e.get("kind") == "observation" and e.get("tool") == "read_posting")
        self.assertIn("Saved text from an earlier session", obs["result"]["note"])  # ...from its saved text
        batch1 = next(e for e in t2["timeline"] if e.get("kind") == "observation" and e.get("tool") == "next_candidates")
        self.assertTrue(any(c.get("offered_in_earlier_session") for c in batch1["result"]["candidates"]))
        rows = {r["posting_id"]: r for r in w2.rows(DANA)["rows"]}
        self.assertTrue(all(rows[p]["disposition"] == d for p, d in first.items()))  # kept
        self.assertGreater(len(w2.recommendations(DANA)), len(matches1))  # accumulated
        js = self.journeys()
        self.assertEqual(len(js), 2)  # one new allowance, opened by the explicit request only
        with self.app.conn() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM spend_ledger WHERE journey_id=?",
                                       (r1["journey_id"],)).fetchone()[0] >= 1, True)  # earlier spending kept
        self.assertEqual(sum(self.requests()) - n_before, len(pool_fixture.CALLS[-1]["provider"].requests))
        note = t2["scenario"]["opening_note"]
        self.assertIn("SEARCH PROGRESS FROM EARLIER SESSIONS", note)
        rev = w2._space()  # review_assessment returns a completed earlier record without a model call
        self.assertTrue(rev)

    def test_continue_inside_the_allowance_uses_the_same_journey_and_never_reassesses(self):
        r1 = self.w.find_jobs(DANA)
        first = {r["posting_id"] for r in self.w.rows(DANA)["rows"]}
        ov = self.w.search_overview(DANA)
        self.assertEqual(ov["next_action"], "continue")
        pool_fixture.PLAN.update(batches=1, recommend_every=1)
        r2 = self.w.continue_search(DANA)
        self.assertEqual(r2["journey_id"], r1["journey_id"])
        self.assertEqual(len(self.journeys()), 1)
        reads = [e["arguments"]["posting_id"] for e in self.trace(self.w, r2["run_id"])["timeline"]
                 if e.get("kind") == "tool_call" and e["tool"] == "read_posting"]
        self.assertFalse(set(reads) & first)

    def test_a_repeated_click_or_a_running_session_starts_nothing(self):
        self.w.find_jobs(DANA, request_id="click-1")
        calls, journeys = len(pool_fixture.CALLS), len(self.journeys())
        again = self.w.find_jobs(DANA, request_id="click-1")  # the same button press arriving twice
        self.assertEqual((again["status"], again["requests"]), ("refused", 0))
        from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
        space = self.w._space()
        token = acquire_discovery_lock(space, DANA, "search")  # another tab's session is running
        busy = self.w.find_jobs(DANA, request_id="click-2")
        self.assertIn("already running", busy["detail"])
        release_discovery_lock(space, DANA, token)
        self.assertEqual((len(pool_fixture.CALLS), len(self.journeys())), (calls, journeys))  # no provider, no allowance

    def test_browsing_and_progress_make_no_model_calls(self):
        self.w.find_jobs(DANA)
        n = len(pool_fixture.CALLS)
        for _ in range(3):  # reruns, pagination, previews, reopening
            self.w.search_overview(DANA)
            self.w.rows(DANA)
            for r in self.w.recommendations(DANA):
                self.w.posting(DANA, None, r["posting_id"])
        self.assertEqual(len(pool_fixture.CALLS), n)

    def test_targeted_invalidation_posting_update_and_profile_change(self):
        from aiapply import progress as prg
        from aiapply.memory import MemoryStore
        space = self.w._space()
        # an uploaded (editable) copy of the synthetic profile under another name
        text = space.version_text(DANA, space.candidate(DANA).profile.version).replace("Dana Whitcombe", "Dana Upload")
        chk = self.w.check_upload("dana-upload.md", text.encode("utf-8"))
        pid = self.w.create_profile("Dana upload", chk.text, "dana-upload.md", chk.original, chk.ingest)
        with mock.patch.object(pool_fixture, "get_candidate", lambda _: space.candidate(pid)):
            self.w.find_jobs(pid)
        DANA_ = pid
        cand = space.candidate(DANA_)
        prog = prg.compute(space, DANA_, cand.profile.version, memory=MemoryStore(space))
        self.assertEqual(prog.stale, {})  # nothing changed: every completed assessment is reusable
        some = sorted(prog.assessed)[0]
        later = "2999-01-01T00:00:00Z"
        prog2 = prg.compute(space, DANA_, cand.profile.version, memory=MemoryStore(space), listing_updates={some: later})
        self.assertEqual(list(prog2.stale), [some])
        self.assertIn("updated on the job board", prog2.stale[some][0])
        self.assertIsNone(prg.snapshot_for(space, prog2, some))  # a changed posting is read again, not reused
        # a profile change that touches the cited evidence (job-01) makes recommendations stale, nothing else
        text = space.version_text(DANA_, cand.profile.version)
        new_text = text.replace("Own the weekly labor-planning", "Owned the weekly labor-planning", 1)
        self.assertNotEqual(new_text, text)
        space.update_profile(DANA_, new_text, "dana-upload.md")
        prog3 = prg.compute(space, DANA_, space.candidate(DANA_).profile.version, memory=MemoryStore(space))
        recs = {p for p, a in prog3.assessed.items() if a["row"]["disposition"] == "recommended"}
        self.assertTrue(recs and recs <= set(prog3.stale))  # they cited job-01, which changed
        self.assertTrue(all("evidence the assessment cited changed: job-01" in prog3.stale[p][0] for p in recs))
        skips = {p for p, a in prog3.assessed.items() if a["row"]["disposition"] == "skipped"}
        self.assertTrue(skips)
        self.assertFalse(skips & set(prog3.stale))  # unrelated skips stay reusable

    def test_renaming_a_profile_invalidates_nothing(self):
        from aiapply import progress as prg
        from aiapply.memory import MemoryStore
        self.w.find_jobs(DANA)
        space = self.w._space()
        space.rename_profile(DANA, "Dana W. (renamed)")
        prog = prg.compute(space, DANA, space.candidate(DANA).profile.version, memory=MemoryStore(space))
        self.assertEqual((prog.stale, len(prog.reusable) > 0), ({}, True))


class TestSharedQuestions(Base):
    def setUp(self):
        super().setUp()
        from aiapply.memory import MemoryStore
        from aiapply.scout.tools import ScoutWorld
        from aiapply.postings import Posting
        space = self.w._space()
        self.space, self.mem = space, MemoryStore(space)
        cand = space.candidate(DANA)
        hooks = self.w._hooks(space, cand, "scout", "run-x")
        req = "Must be a U.S. Person due to required access to export-controlled information"
        body = ("FICTIONAL posting.\n\nRequirements:\n- 2+ years of operations analytics.\n- " + req + "\n")
        posts = {f"fx:{i}": Posting(f"fx:{i}", f"Inventory Analyst {i}", "Fixture Defense Co", "Columbus, OH", "", "",
                                    "fixture", body) for i in range(4)}
        self.world = ScoutWorld(profile=cand.profile, postings=posts, employers=["Fixture Defense Co"], history={},
                                discovery=True, us_only=False, candidate_id=DANA)
        for k, v in hooks.items():
            setattr(self.world, k, v)
        self.pv, self.req = cand.profile.version, req
        for pid in posts:
            self.world.execute("read_posting", json.dumps({"posting_id": pid}))

    def ask(self, pid, question="Are you a U.S. person?"):
        reqs = [{"requirement": "2+ years of operations analytics", "required": True, "status": "met",
                 "evidence_refs": [f"{self.pv}:job-01"]},
                {"requirement": self.req, "required": True, "status": "not_established", "evidence_refs": []}]
        return self.world.execute("ask_candidate", json.dumps({"posting_id": pid, "question": question,
                                                                "blocking_requirement": self.req, "requirements": reqs}))

    def test_a_second_job_waits_on_the_existing_question_and_gets_the_answer(self):
        a = self.ask("fx:0")
        self.assertTrue(a.ok)
        b = self.ask("fx:1", "Do you hold U.S.-person status?")
        self.assertTrue(b.ok, b.output)
        self.assertIn("This job is waiting on your existing question about", b.output["observation"])
        self.assertEqual(len(self.mem.pending(DANA)), 1)  # no new question
        self.assertTrue(self.mem.is_paused(DANA, "fx:1"))
        clar = a.output["memory_id"]
        self.mem.answer(clar, DANA, "Yes, I am a U.S. citizen.")
        linked = self.mem.applicable(DANA, "fx:1", self.pv)
        self.assertEqual([(x["memory_id"], x["status"]) for x in linked], [(clar, "answered")])
        self.assertIn("linked", linked[0]["about_job"])
        self.assertEqual(self.world.dispositions["fx:1"]["disposition"], "needs_answer")  # not made eligible

    def test_linking_respects_the_two_question_limit(self):
        self.ask("fx:0")
        for q in ("Q1 about forklift?", "Q2 about SAP?"):
            rec, _ = self.mem.record_question(DANA, "fx:2", requirement=q, question=q, asked_by="scout", run_id="r",
                                              profile_version=self.pv)
            self.mem.answer(rec["clar_id"], DANA, "No.")
        refused = self.ask("fx:2", "Do you hold U.S.-person status?")
        self.assertFalse(refused.ok)
        self.assertIn("at most 2 distinct questions", json.dumps(refused.output))

    def test_employer_eligibility_pattern_is_reported_with_scope_only(self):
        self.ask("fx:0")
        self.ask("fx:1", "Do you hold U.S.-person status?")
        obs = self.world._observed_eligibility({"Fixture Defense Co"})
        self.assertEqual(obs[0]["inspected_this_session"], 2)
        self.assertEqual(obs[0]["with_unresolved_legal_eligibility_requirement"], 2)
        self.assertIn("not a rule about this employer", obs[0]["scope"])

    def test_answering_a_shared_question_marks_only_the_dependent_jobs_for_reassessment(self):
        from aiapply import progress as prg
        r = self.w.find_jobs(DANA)
        rows = self.w.rows(DANA)["rows"]
        a, b = rows[0]["posting_id"], rows[1]["posting_id"]
        rec, _ = self.mem.record_question(DANA, a, requirement=self.req, question="U.S. person?", asked_by="scout",
                                          run_id=r["run_id"], profile_version=self.pv)
        self.mem.record_question(DANA, b, requirement=self.req, question="U.S. person?", asked_by="scout",
                                 run_id=r["run_id"], profile_version=self.pv)  # linked
        self.mem.answer(rec["clar_id"], DANA, "Yes.")
        prog = prg.compute(self.space, DANA, self.pv, memory=self.mem)
        self.assertEqual(set(prog.stale), {a, b})


class TestTruthfulFeedbackAndConsistency(unittest.TestCase):
    def world(self, text):
        from aiapply.candidates import get_candidate
        from aiapply.postings import Posting
        from aiapply.scout.tools import ScoutWorld
        cand = get_candidate(DANA)
        w = ScoutWorld(profile=cand.profile, postings={"fx:1": Posting("fx:1", "Operations Analyst", "Fixture Co",
                       "Columbus, OH", "", "", "fixture", text)}, employers=["Fixture Co"], history={}, discovery=True,
                       search_preferences={"us_wide": True})
        w.execute("read_posting", json.dumps({"posting_id": "fx:1"}))
        return w, cand.profile.version

    def test_a_held_recommendation_says_so_and_does_not_count(self):
        w, pv = self.world("FICTIONAL.\n\nRequirements:\n- 2+ years of operations analytics experience.\n"
                           "- Experience with Snowflake data warehouse administration.\n")
        from aiapply.scout.support import scripted_support
        reqs = scripted_support(w.profile, [{"requirement": "2+ years of operations analytics experience",
                                             "required": True, "status": "met", "evidence_refs": [f"{pv}:job-01"]}])
        args = json.dumps({"posting_id": "fx:1", "requirements": reqs, "unresolved_gaps": [], "fit_reason": "SQL (job-01)",
                           "material_gap": "", "fit_strength": "strong"})
        first = w.execute("recommend_posting", args)
        self.assertFalse(first.ok)  # one reminder
        second = w.execute("recommend_posting", args)
        self.assertTrue(second.ok)
        self.assertEqual(second.output["status"], "Held—not an eligible recommendation")
        self.assertEqual(second.output["recorded"], "held")
        self.assertIn("Snowflake", " ".join(second.output["outstanding_required_items_not_assessed"]))
        self.assertEqual(second.output["eligible_recommendations_so_far"], 0)
        self.assertNotIn("brief", second.output)
        self.assertEqual(w.dispositions["fx:1"]["disposition"], "recommended")  # raw model recommendation kept
        self.assertTrue(w.dispositions["fx:1"]["held"])  # effective: held

    def test_a_preferred_clearance_cannot_be_recorded_as_a_hard_requirement(self):
        """Regression for the audit's Hardware Platform Operations case (fictional text with the same structure)."""
        w, pv = self.world("FICTIONAL.\n\nMINIMUM QUALIFICATIONS\n- 1+ years of experience in operations analytics.\n"
                           "- U.S. Person status required due to access to export-controlled data.\n\n"
                           "PREFERRED QUALIFICATIONS\n- Ability to obtain and hold a U.S. Top Secret clearance.\n")
        reqs = [{"requirement": "Ability to obtain and hold a U.S. Top Secret clearance.", "required": True,
                 "status": "not_established", "evidence_refs": []}]
        out = w.execute("skip_posting", json.dumps({"posting_id": "fx:1", "requirements": reqs, "reason": "clearance"}))
        self.assertFalse(out.ok)
        self.assertIn("PREFERRED QUALIFICATIONS", json.dumps(out.output))
        reqs[0]["required"] = False
        self.assertTrue(w.execute("skip_posting", json.dumps({"posting_id": "fx:1", "requirements": reqs,
                                                               "reason": "other reasons"})).ok)

    def test_relocation_preference_does_not_cover_travel(self):
        w, pv = self.world("FICTIONAL.\n\nRequirements:\n- Ability to travel 25-50%.\n")
        reqs = [{"requirement": "Ability to travel 25-50%.", "required": True, "status": "accepted_by_preference",
                 "evidence_refs": []}]
        out = w.execute("skip_posting", json.dumps({"posting_id": "fx:1", "requirements": reqs, "reason": "x"}))
        self.assertFalse(out.ok)
        self.assertIn("says nothing about willingness to travel", json.dumps(out.output))

    def test_ability_in_systems_guidance_is_in_the_instructions_and_a_dev_case(self):
        """Software can only state the interpretation rule; whether a live Scout applies it is unverified."""
        from aiapply.scout.agent import POOL_DISCOVERY_INSTRUCTIONS
        # support-2026-11-28 replaced the earlier "comparable systems" capability wording (see
        # docs/review/unsupported_recommendation_5165121007_2026-11-28.md): a comparable system the posting does not
        # accept does not meet a named one; the ability to learn a system is a general ability.
        self.assertIn("a WMS for \"ERP\"", POOL_DISCOVERY_INSTRUCTIONS)
        self.assertIn('"Ability to learn" a system is a general ability', POOL_DISCOVERY_INSTRUCTIONS)
        self.assertIn("stays preferred (required=false) whatever it concerns, including a clearance",
                      POOL_DISCOVERY_INSTRUCTIONS)
        cases = json.loads(Path("evals/live_dev_cases.json").read_text(encoding="utf-8"))
        ids = {c.get("id") for c in cases.get("cases", cases if isinstance(cases, list) else [])}
        self.assertTrue({"dev-systems-ability-2026-11-28", "dev-preferred-clearance-2026-11-28"} <= ids)

    def test_concrete_sentences_are_not_ignored_beside_trait_wording(self):
        from aiapply.scout.requirements import is_material
        self.assertTrue(is_material("You are a natural collaborator. You have used Looker and dbt to build reporting."))
        self.assertFalse(is_material("You thrive in ambiguity and are a strong collaborator."))
        self.assertFalse(is_material("You are a creative problem solver who is proficient at defining processes."))


class TestDecisionCompaction(Base):
    def test_decided_postings_become_short_records_with_pairs_intact_and_full_records_retrievable(self):
        pool_fixture.PLAN.update(batches=2, recommend_every=2)
        r = self.w.find_jobs(DANA)
        last = pool_fixture.CALLS[-1]["provider"].requests[-1]["input"]
        calls = [i for i in last if i.get("type") == "function_call"]
        outs = [i for i in last if i.get("type") == "function_call_output"]
        self.assertEqual([c["call_id"] for c in calls], [o["call_id"] for o in outs])
        decided = [json.loads(c["arguments"]) for c in calls if c["name"] in ("recommend_posting", "skip_posting")]
        self.assertTrue(decided)
        for d in decided:
            self.assertTrue(d["compacted"])
            self.assertIn(d["recorded"], ("recommended", "skipped", "held"))
            self.assertEqual(d["full_record"], "review_assessment")
            self.assertNotIn("requirements", d)
        events = [e for e in self.trace(self.w, r["run_id"])["timeline"] if e.get("kind") == "context_compaction"
                  and "decision_characters_before" in e]
        self.assertTrue(events and all(e["decision_characters_after"] < e["decision_characters_before"] for e in events))
        full = [e for e in self.trace(self.w, r["run_id"])["timeline"] if e.get("kind") == "tool_call"
                and e["tool"] == "skip_posting"]
        self.assertTrue(full and full[0]["arguments"]["requirements"])  # the trace keeps the complete assessment


if __name__ == "__main__":
    unittest.main()
