"""The live account workspace service, offline: fixture job boards and a scripted provider double.

Covers: discovery-only searches with fetched/assessed/recommended counts, U.S. filtering, pages of 10/10/3,
replenishment after dismiss and prepare, full posting previews, zero model calls while browsing, duplicate
preparation, additional-preparation journeys, clarification memory (pause, restart, answer, resume, correction,
deletion, two-question limit, trace context), the three-review judge limit, deletion, configuration problems,
and access isolation."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore, AuthError
from aiapply.live import PAGE_SIZE, ConfigProblem, Workspace
from aiapply.memory import MemoryStore
from aiapply.sources.location import us_eligibility
from tests import live_fixture

PW = "correct horse battery"
FIXTURE_ENV = {"AIAPPLY_PROVIDER_FACTORY": "tests.live_fixture:provider",
               "AIAPPLY_SOURCES_FACTORY": "tests.live_fixture:sources"}
ASK_ID = "greenhouse:fixture-north:1015"


class Base(unittest.TestCase):
    def setUp(self):
        env = {k: v for k, v in os.environ.items() if k not in ("OPENAI_API_KEY", "AIAPPLY_FIXTURE_JUDGE")}
        env.update(FIXTURE_ENV)
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-live-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.set_setting("search_target", 30)  # the 23-match pagination fixture predates the target of 10
        self.app.add_account("alice", PW, "Alice")
        self.app.add_account("bob", PW, "Bob")
        self.w = self.login("alice")
        live_fixture.CALLS.clear()

    def login(self, user):
        return Workspace(self.app, self.app.sign_in(user, PW)[0])

    def search(self, w=None, profile="dana-whitcombe"):
        return (w or self.w).find_jobs(profile)

    def provider_calls(self):
        return len(live_fixture.CALLS)


class TestDiscovery(Base):
    def test_find_jobs_assesses_and_counts_separately_with_no_preparer_or_judge(self):
        r = self.search()
        c = r["counts"]
        self.assertEqual((c["fetched_from_boards"], c["excluded_outside_us"], c["read_in_full"], c["assessed"],
                          c["recommended"], c["needs_answer"], c["skipped"]), (30, 3, 27, 27, 23, 1, 3))
        reqs = live_fixture.CALLS[0]["provider"].requests
        self.assertTrue(all("Opportunity Scout" in q["instructions"][:80] for q in reqs))
        self.assertEqual(len(live_fixture.CALLS), 1)  # discovery only: no Preparer or judge provider was built
        t = json.loads((Path(self.w.rows("dana-whitcombe")["search"]["dir"] and
                             self.w.run(r["run_id"])[1]) / "trace.json").read_text(encoding="utf-8"))
        self.assertEqual((t["outcome"]["preparer_requests"], t["outcome"]["judge_requests"]), (0, 0))
        self.assertTrue(any(e["kind"] == "context_compaction" for e in t["timeline"]))

    def test_pages_of_ten_ten_three_ordered_by_fit_and_replenished(self):
        self.search()
        recs = self.w.recommendations("dana-whitcombe")
        pages = [recs[i:i + PAGE_SIZE] for i in range(0, len(recs), PAGE_SIZE)]
        self.assertEqual([len(p) for p in pages], [10, 10, 3])
        order = {"strong": 0, "reasonable": 1, "moderate": 1, "stretch": 2, "partial": 2}
        self.assertEleven = None
        self.assertEqual([order[r["fit_strength"]] for r in recs], sorted(order[r["fit_strength"]] for r in recs))
        self.assertTrue(all(r["us_location_eligibility"] in ("us", "us_remote", "unknown") for r in recs))
        self.assertIn("unknown", {r["us_location_eligibility"] for r in recs})  # shown, not silently assumed
        eleventh = recs[10]["posting_id"]
        self.w.dismiss("dana-whitcombe", recs[0])
        after = self.w.recommendations("dana-whitcombe")
        self.assertEqual(len(after), 22)
        self.assertEqual(after[9]["posting_id"], eleventh)  # the next assessed match fills the visible slot
        self.assertEqual([t["posting_id"] for t in self.w.trash("dana-whitcombe")], [recs[0]["posting_id"]])
        self.w.restore("dana-whitcombe", recs[0]["posting_id"])
        self.assertEqual(len(self.w.recommendations("dana-whitcombe")), 23)
        self.w.prepare("dana-whitcombe", recs[0]["search_dir"], recs[0]["posting_id"])
        self.assertEqual(len(self.w.recommendations("dana-whitcombe")), 22)  # prepared jobs leave the list too

    def test_browsing_previewing_and_paging_make_no_model_call(self):
        self.search()
        n = self.provider_calls()
        for r in self.w.recommendations("dana-whitcombe"):
            snap = self.w.posting("dana-whitcombe", None, r["posting_id"])
            self.assertIn("Requirements:", snap["text"])
            self.assertIn("FICTIONAL fixture", snap["text"])
        self.w.rows("dana-whitcombe")
        self.w.history("dana-whitcombe")
        self.w.memory("dana-whitcombe")
        self.assertEqual(self.provider_calls(), n)

    def test_location_eligibility_classifier(self):
        cases = {"Columbus, OH": "us", "Remote - US": "us_remote", "Remote, United States": "us_remote",
                 "London, UK": "non_us", "Remote - Canada": "non_us", "Remote": "unknown", "": "unknown",
                 "San Francisco, CA; London, UK": "us", "Toronto, Canada": "non_us", "Berlin, Germany": "non_us",
                 "Hybrid": "unknown", "Columbus, Ohio": "us",
                 # forms seen on the live boards on 2026-11-26 (read-only check)
                 "Remote - AZ": "us_remote", "Remote - CO; Remote - GA; Remote - UT": "us_remote",
                 "Remote - Ontario": "non_us", "Bangkok, Thailand": "non_us", "Gurugram": "non_us",
                 "San Diego, California, United States": "us", "Phillipsburg Warehouse": "unknown"}
        for loc, want in cases.items():
            self.assertEqual(us_eligibility(loc), want, loc)
        self.assertEqual(us_eligibility("Remote", {"workplaceType": "remote", "country": "US"}), "us_remote")


class TestPreparation(Base):
    def test_duplicate_request_reuses_with_zero_new_spend_and_further_jobs_open_a_new_allowance(self):
        self.search()
        a, b = self.w.recommendations("dana-whitcombe")[:2]
        r1 = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual((r1["status"], r1["journey_kind"]), ("queued", "search"))
        n = self.provider_calls()
        r2 = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual((r2["status"], r2["requests"], r2["spent_usd"]), ("existing_package", 0, 0.0))
        self.assertEqual(self.provider_calls(), n)  # no provider was even built
        r3 = self.w.prepare("dana-whitcombe", b["search_dir"], b["posting_id"])
        self.assertEqual((r3["status"], r3["journey_kind"]), ("queued", "additional_preparation"))
        self.assertNotEqual(r3["journey_id"], r1["journey_id"])
        self.assertEqual(self.app.conn().__enter__().execute(
            "SELECT cap_usd FROM journeys WHERE journey_id=?", (r3["journey_id"],)).fetchone()[0], 0.25)

    def test_intentional_regeneration_keeps_the_earlier_package_and_needs_a_reason(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        r1 = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual(r1["status"], "queued")
        # ordinary duplicate protection is unchanged (an empty reason is no reason)
        self.assertEqual(self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"],
                                        regenerate_reason="  ")["status"], "existing_package")
        r2 = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"],
                            regenerate_reason="entry headings fixed in the preparation code")
        self.assertEqual(r2["status"], "queued")
        self.assertNotEqual(r2["run_id"], r1["run_id"])
        self.assertEqual(r2["regenerated_from"]["run_id"], r1["run_id"])
        cur = [p for p in self.w.prepared("dana-whitcombe") if p["identity"] == a["posting_id"]]
        self.assertEqual([p["run_id"] for p in cur], [r2["run_id"]])  # the new package is the current download
        old = self.w.earlier_versions("dana-whitcombe", a["posting_id"])
        self.assertEqual([o["run_id"] for o in old], [r1["run_id"]])
        self.assertIn("entry headings fixed", old[0]["reason"])
        from aiapply.workspace import package_path
        self.assertTrue((package_path(old[0]) / "manifest.json").exists())  # earlier files kept on disk

    def test_regeneration_that_does_not_finish_restores_the_earlier_package(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        r1 = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        before = [p for p in self.w.prepared("dana-whitcombe") if p["identity"] == a["posting_id"]][0]
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_JUDGE": "blocked"}):
            r2 = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"], regenerate_reason="defect fix")
        self.assertNotEqual(r2["status"], "queued")
        self.assertTrue(r2["earlier_package_restored"])
        after = [p for p in self.w.prepared("dana-whitcombe") if p["identity"] == a["posting_id"]][0]
        self.assertEqual((after["run_id"], after["manifest_sha256"]), (r1["run_id"], before["manifest_sha256"]))
        self.assertEqual(self.w.earlier_versions("dana-whitcombe", a["posting_id"]), [])

    def test_regeneration_refused_without_a_saved_package(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        n = self.provider_calls()
        r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"], regenerate_reason="defect fix")
        self.assertEqual((r["status"], r["requests"]), ("refused", 0))
        self.assertEqual(self.provider_calls(), n)

    def test_judge_limit_puts_the_job_in_needs_attention_with_the_exact_claims(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_JUDGE": "blocked"}):
            r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual(r["status"], "needs_attention")
        o = r["outcome"]
        self.assertEqual((o["reviews"], o["max_reviews"], o["judge_requests"]), (3, 3, 3))
        self.assertEqual(o["unresolved_claims"][0]["issue_type"], "unsupported_claim")
        self.assertTrue(o["unresolved_claims"][0]["excerpt"])
        self.assertEqual(o["drafts_kept"], ["cover_letter-v1", "resume-v1"])
        att = self.w.needs_attention("dana-whitcombe")
        self.assertEqual([x["posting_id"] for x in att], [a["posting_id"]])

    def test_delete_application_keeps_spending_memory_and_history_and_allows_a_new_attempt(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        spend_before = self.w.spending()["account"]
        plan = self.w.delete_plan("dana-whitcombe", a["posting_id"])
        self.assertEqual(plan["profile_name"], "Dana Whitcombe")
        self.assertEqual(plan["title"], a["title"])
        stale = self.w.delete_application("dana-whitcombe", a["posting_id"], "prep-other", plan["manifest_sha256"])
        self.assertEqual(stale.status, "stale")
        n = self.provider_calls()
        res = self.w.delete_application("dana-whitcombe", a["posting_id"], plan["run_id"], plan["manifest_sha256"])
        self.assertEqual(res.status, "purged")
        self.assertEqual(self.provider_calls(), n)
        self.assertEqual(self.w.spending()["account"], spend_before)
        self.assertEqual(len(self.w.memory("dana-whitcombe")), 1)
        self.assertFalse(Path(r["out_dir"]).exists())
        self.assertIn(a["posting_id"], [x["posting_id"] for x in self.w.recommendations("dana-whitcombe")])
        self.assertEqual(self.w.run(plan["run_id"])[0]["status"], "deleted")
        again = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual(again["status"], "queued")


class TestPreparationReturn(Base):
    """INC-011: a Preparer return in the account workspace."""

    def files(self, d):
        import hashlib
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(d).glob("*.json")}

    def test_return_keeps_search_files_and_holds_the_job_with_its_reason(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        before = self.files(a["search_dir"])
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_PREP": "return"}):
            r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual(r["status"], "returned_to_scout")
        self.assertEqual(self.files(a["search_dir"]), before)  # the search's own files are left as recorded
        t = json.loads((Path(r["out_dir"]) / "trace.json").read_text(encoding="utf-8"))
        chk = next(e for e in t["timeline"] if e.get("kind") == "observation" and e.get("tool") == "check_history"
                   and e.get("seq", 0) > next(x["seq"] for x in t["timeline"] if x.get("kind") == "return"))
        self.assertTrue(chk["ok"], chk["result"])  # the resumed Scout can see the returned job-board posting
        row = next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["posting_id"] == a["posting_id"])
        self.assertEqual(row["current_disposition"], "held")
        self.assertEqual(row["returned_by_preparer"]["reason"], "SCRIPTED return")
        self.assertNotIn(a["posting_id"], [x["posting_id"] for x in self.w.recommendations("dana-whitcombe")])
        self.assertIn(a["posting_id"], [x["posting_id"] for x in self.w.needs_attention("dana-whitcombe")])

    def test_integration_return_after_a_recorded_correction(self):
        """INC-011 end to end: a separately recorded current state, preparation, a return, and the resumed Scout."""
        import hashlib
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        sd = Path(a["search_dir"])
        snap = {str(f.relative_to(sd)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sd.rglob("*") if f.is_file()}
        from aiapply.accountspace import AccountSpace
        space = AccountSpace(self.app, self.app.account_by_username("alice"))
        space.add_correction("dana-whitcombe", a["posting_id"], kind="requirement", requirement="Lean Six Sigma Green Belt",
                             required=False, status="not_established", evidence_refs=[], note="review: still preferred",
                             source="test")
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_PREP": "return"}):
            r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual(r["status"], "returned_to_scout")
        t = json.loads((Path(r["out_dir"]) / "trace.json").read_text(encoding="utf-8"))
        handoff = next(e for e in t["timeline"] if e.get("kind") == "handoff")["brief"]
        open_reqs = {q["requirement"] for q in handoff["requirements"] if q["status"] not in ("met", "candidate_confirmed",
                                                                                               "accepted_by_preference")}
        self.assertEqual({g.split(" (")[0] for g in handoff["unresolved_gaps"]}, open_reqs)  # gaps agree with statuses
        reread = [e for e in t["timeline"] if e.get("kind") == "observation" and e.get("tool") == "read_posting"
                  and e.get("agent") == "scout"]
        self.assertTrue(reread and reread[-1]["ok"] and reread[-1]["result"]["text"])  # resumed Scout read the snapshot
        after = {str(f.relative_to(sd)): hashlib.sha256(f.read_bytes()).hexdigest() for f in sd.rglob("*") if f.is_file()
                 and not str(f.relative_to(sd)).startswith("prep-")}
        self.assertEqual(after, snap)  # every original search artifact is byte-identical
        app2 = AppStore(self.root)  # durable spending: a fresh store sees the preparation phase in the ledger
        phases = {p["phase"]: p for p in __import__("aiapply.ledger", fromlist=["Ledger"]).Ledger(app2)
                  .journey_summary(r["journey_id"])["phases"]}
        self.assertIn("preparation", phases)
        self.assertGreater(phases["preparation"]["requests"], 0)
        runs = AccountSpace(app2, app2.account_by_username("alice")).runs("dana-whitcombe", kind="preparation")
        self.assertEqual((runs[0]["run_id"], runs[0]["status"]), (r["run_id"], "returned_to_scout"))

    def test_three_invalid_reviews_hold_the_drafts_with_a_validation_reason(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        with mock.patch.dict(os.environ, {"AIAPPLY_FIXTURE_JUDGE": "invalid"}):
            r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        self.assertEqual(r["status"], "needs_attention")
        item = next(x for x in self.w.needs_attention("dana-whitcombe") if x["run_id"] == r["run_id"])
        o = item["outcome"]
        self.assertEqual((o["judge_calls"], o["review_states"]), (3, ["invalid"] * 3))
        claim = o["unresolved_claims"][0]
        self.assertEqual(claim["issue_type"], "review_validation_failed")
        self.assertIn("not a finding about the candidate's qualifications", claim["explanation"])
        self.assertEqual(o["drafts_kept"], ["cover_letter-v1", "resume-v1"])
        t = json.loads((Path(r["out_dir"]) / "trace.json").read_text(encoding="utf-8"))
        corrections = [e for e in t["timeline"] if e.get("kind") == "review" and e.get("correction_of")]
        self.assertEqual(len(corrections), 2)  # calls 2 and 3 were correction requests
        from aiapply.ledger import Ledger
        prep = next(p for p in Ledger(AppStore(self.root)).journey_summary(r["journey_id"])["phases"]
                    if p["phase"] == "preparation")
        self.assertEqual(prep["requests"], 3 + 10)  # 3 judge calls (2 corrections) + 10 Preparer requests (incl. the plan)

    def test_corrected_requirements_also_replace_stale_gap_notes(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        from aiapply.accountspace import AccountSpace
        space = AccountSpace(self.app, self.app.account_by_username("alice"))
        space.add_correction("dana-whitcombe", a["posting_id"], kind="requirement", requirement="Lean Six Sigma Green Belt",
                             required=False, status="met", evidence_refs=[f"{get_pv()}:skill-03"], note="review",
                             source="test")
        self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        handoff = live_fixture.CALLS[-1]["provider"].requests[0]["input"][0]["content"]
        brief = json.loads(handoff.split("Scout brief: ", 1)[1].split("\n")[0])
        self.assertEqual(brief["unresolved_gaps"], [])  # the original "Lean Six Sigma Green Belt" gap note is gone
        self.assertIn("superseded", brief["assessment_note"])


def get_pv():
    from aiapply.candidates import get_candidate
    return get_candidate("dana-whitcombe").profile.version


class TestMemory(Base):
    def test_question_pauses_only_that_job_survives_restart_and_resumes_with_the_answer(self):
        self.search()
        self.assertNotIn(ASK_ID, [r["posting_id"] for r in self.w.recommendations("dana-whitcombe")])
        w2 = Workspace(AppStore(self.root), self.app.sign_in("alice", PW)[0])  # a restart: new store, new session
        mem = w2.memory("dana-whitcombe")
        self.assertEqual([(m["posting_id"], m["status"], m["asked_by"]) for m in mem], [(ASK_ID, "pending", "scout")])
        self.assertEqual(mem[0]["requirement"], "Tableau Desktop Specialist certification")
        refused = w2.resume_job("dana-whitcombe", ASK_ID)
        self.assertEqual(refused["status"], "needs_answer")
        n = self.provider_calls()
        w2.answer("dana-whitcombe", mem[0]["clar_id"], "Yes, I earned it in 2025.")
        self.assertEqual(self.provider_calls(), n)  # answering never calls a model
        r = w2.resume_job("dana-whitcombe", ASK_ID)
        self.assertIn(r["status"], ("search_complete", "search_finished"))  # a one-posting reassessment
        self.assertIn(ASK_ID, [x["posting_id"] for x in w2.recommendations("dana-whitcombe")])
        # the memory observation the model received, and its next action, are in the trace
        t = json.loads((w2.run(r["run_id"])[1] / "trace.json").read_text(encoding="utf-8"))
        ev = next(e for e in t["timeline"] if e["kind"] == "memory_retrieval")
        self.assertEqual(ev["supplied"][0]["answer"], "Yes, I earned it in 2025.")
        self.assertIn("additional evidence", ev["supplied"][0]["label"])
        nxt = next(e for e in t["timeline"] if e["kind"] == "tool_call" and e["seq"] > ev["seq"])
        self.assertEqual(nxt["tool"], "read_posting")  # the action the model chose after seeing the memory
        uses = w2.memory("dana-whitcombe")[0]["uses"]
        self.assertEqual((uses[0]["run_id"], uses[0]["event_seq"]), (r["run_id"], ev["seq"]))

    def test_correction_and_deletion_change_future_runs_but_not_old_traces(self):
        self.search()
        cid = self.w.memory("dana-whitcombe")[0]["clar_id"]
        self.w.answer("dana-whitcombe", cid, "Yes.")
        r1 = self.w.resume_job("dana-whitcombe", ASK_ID)
        self.w.answer("dana-whitcombe", cid, "No, I only took the course.")
        store = MemoryStore(self.w._space())
        self.assertEqual(store.applicable("dana-whitcombe", ASK_ID, "x")[0]["answer"], "No, I only took the course.")
        old = json.loads((self.w.run(r1["run_id"])[1] / "trace.json").read_text(encoding="utf-8"))
        self.assertEqual(next(e for e in old["timeline"] if e["kind"] == "memory_retrieval")["supplied"][0]["answer"], "Yes.")
        self.w.delete_memory("dana-whitcombe", cid)
        self.assertEqual(store.applicable("dana-whitcombe", ASK_ID, "x"), [])
        self.assertEqual([r["action"] for r in store.revisions(cid)], ["asked", "answered", "corrected", "deleted"])

    def test_two_distinct_questions_per_job_across_both_agents_and_scope(self):
        mem = MemoryStore(self.w._space())
        kw = dict(run_id="r", profile_version="pv-x", title="T", employer="E")
        a, _ = mem.record_question("dana-whitcombe", "job-1", requirement="Tableau cert", question="Tableau?",
                                   asked_by="scout", **kw)
        dup, why = mem.record_question("dana-whitcombe", "job-1", requirement="Tableau cert", question="Tableau? ",
                                       asked_by="preparer", **kw)
        self.assertIsNone(dup)
        self.assertIn("already asked", why)
        mem.answer(a["clar_id"], "dana-whitcombe", "Yes")
        b, _ = mem.record_question("dana-whitcombe", "job-1", requirement="Forklift licence", question="Licence?",
                                   asked_by="preparer", **kw)
        self.assertIsNotNone(b)
        mem.skip(b["clar_id"], "dana-whitcombe")
        c, why = mem.record_question("dana-whitcombe", "job-1", requirement="Spanish", question="Spanish?",
                                     asked_by="scout", **kw)
        self.assertIsNone(c)
        self.assertIn("at most 2", why)
        app = mem.applicable("dana-whitcombe", "job-1", "pv-x")
        self.assertEqual({x["status"] for x in app}, {"answered", "skipped"})
        self.assertNotIn("answer", next(x for x in app if x["status"] == "skipped"))  # a skip is never a fact
        # an answer is kept for the candidate's later jobs (no job-only/profile-wide choice any more)
        self.assertEqual([x["memory_id"] for x in mem.applicable("dana-whitcombe", "job-2", "pv-x")], [a["clar_id"]])

    def test_profile_update_asks_for_confirmation_of_a_related_answer(self):
        from aiapply.evidence import REPO_ROOT
        text = (REPO_ROOT / "data/candidate/synthetic_candidate.md").read_text(encoding="utf-8").replace(
            "Dana Whitcombe", "Ana Example")
        pid = self.w.create_profile("Ana", text, "a.md")
        mem = MemoryStore(self.w._space())
        rec, _ = mem.record_question(pid, "job-1", requirement="Tableau Desktop Specialist certification",
                                     question="Tableau certification?", asked_by="scout", run_id="r",
                                     profile_version=self.w.candidate(pid).profile.version)
        mem.answer(rec["clar_id"], pid, "Not yet")
        edited = text.replace("Tableau", "Tableau (certified 2026)", 1)
        self.assertNotEqual(edited, text)
        res = self.w.update_profile(pid, edited, "a.md")
        self.assertEqual(res["memory_needing_confirmation"], [rec["clar_id"]])
        self.assertEqual(mem.applicable(pid, "job-1", res["new_version"])[0]["status"], "awaiting_confirmation")
        self.w.confirm_memory(pid, rec["clar_id"])
        self.assertEqual(mem.applicable(pid, "job-1", res["new_version"])[0]["status"], "answered")


class TestAccessAndConfiguration(Base):
    def test_other_accounts_and_signed_out_sessions_are_refused(self):
        self.search()
        a = self.w.recommendations("dana-whitcombe")[0]
        r = self.w.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        pdf = next(Path(r["out_dir"]).rglob("resume.pdf"))
        self.assertEqual(self.w.document("dana-whitcombe", pdf), pdf.resolve())
        bob = self.login("bob")
        self.assertEqual(bob.recommendations("dana-whitcombe"), [])  # same synthetic profile, separate workspace
        with self.assertRaises(PermissionError):
            bob.prepare("dana-whitcombe", a["search_dir"], a["posting_id"])
        with self.assertRaises(PermissionError):
            bob.document("dana-whitcombe", pdf)
        with self.assertRaises(PermissionError):
            self.w.document("priya-raman", pdf)  # another profile of the same account
        self.w.sign_out()
        for call in (lambda: self.w.recommendations("dana-whitcombe"), lambda: self.w.document("dana-whitcombe", pdf),
                     lambda: self.w.memory("dana-whitcombe"), lambda: self.w.find_jobs("dana-whitcombe")):
            with self.assertRaises(AuthError):
                call()

    def test_missing_key_or_disabled_paid_execution_is_reported_never_substituted(self):
        with mock.patch.dict(os.environ, {"AIAPPLY_PROVIDER_FACTORY": "", "AIAPPLY_SOURCES_FACTORY": ""}):
            with self.assertRaises(ConfigProblem) as cm:
                self.w.find_jobs("dana-whitcombe")
            self.assertIn("OPENAI_API_KEY", str(cm.exception))
            self.assertIn("switched off", str(cm.exception))
            self.assertEqual(self.w.history(), [])  # nothing ran, nothing was substituted

    def test_paid_runs_are_bounded_by_the_ledger(self):
        class LiveDouble(live_fixture.ScriptedProvider):
            mode = "live"
        with mock.patch.object(live_fixture, "ScriptedProvider", LiveDouble):
            self.app.set_setting("paid_enabled", True)
            self.app.update_account("alice", allowance_usd=0.0)
            with self.assertRaises(ConfigProblem) as cm:
                self.w.find_jobs("dana-whitcombe")
            self.assertIn("No balance", str(cm.exception))
            self.app.update_account("alice", allowance_usd=0.05)
            r = self.w.find_jobs("dana-whitcombe")  # live-priced scripted steps: stops when the balance runs out
            self.assertEqual((r["status"], r["stop_reason"]), ("stopped", "budget_exhausted"))
            t = self.w.spending()["account"]
            self.assertLessEqual(t["charged_usd"], 0.05 + 1e-9)
            self.assertGreater(t["live_requests"], 0)

    def test_switching_profiles_switches_everything(self):
        self.search()
        self.assertEqual(self.w.recommendations("priya-raman"), [])
        self.assertEqual(self.w.memory("priya-raman"), [])
        self.assertEqual(self.w.prepared("priya-raman"), [])
        self.assertEqual(self.w.history("priya-raman"), [])


if __name__ == "__main__":
    unittest.main()
