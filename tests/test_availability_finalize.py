"""Posting availability is a fact separate from the reviewed documents (INC-018, 2026-12-01).

Live incident: prep-20261201T062538Z-20ac82 (Samwise, Waymo "Data Scientist"). The Judge passed résumé v1 and cover
letter v1; saving was refused because the availability check returned UNVERIFIED: the Greenhouse posting endpoint
listed the job (200, same ID) but the employer-hosted careers page answered HTTP 202 with an AWS WAF challenge
(``x-amzn-waf-action: challenge``, server CloudFront). The Preparer then returned the job to the Scout.

All offline (fixture job boards, scripted model): no network, no key, no model call.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from aiapply.accounts import AppStore
from aiapply.ledger import Ledger
from aiapply.live import Workspace
from aiapply.sources.adapters import SourcePosting
from aiapply.sources.availability import check_availability
from aiapply.sources.http import FixtureHttpClient
from tests import light_fixture

PW = "correct horse battery staple 42"
API = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/77"
PAGE = "https://careers.acme.example/jobs?gh_jid=77"
WAF = {"status": 202, "text": "<html><script>window.awsWafCookieDomainList = []; window.gokuProps = {}</script></html>",
       "headers": {"x-amzn-waf-action": "challenge", "Server": "CloudFront", "Content-Type": "text/html"}}


def sp() -> SourcePosting:
    return SourcePosting("greenhouse", "acme", "77", "Acme", "Analyst", "", "", PAGE, PAGE, "")


def check(routes):
    return check_availability(FixtureHttpClient(routes), sp())


class TestChecker(unittest.TestCase):
    def test_confirmed_open(self):
        a = check({API: {"status": 200, "json": {"id": 77}}, PAGE: {"status": 200, "text": "apply"}})
        self.assertEqual((a["result"], a["summary"], a["closed_evidence"]), ("open", "Posting confirmed open", False))

    def test_confirmed_closed_only_from_the_official_endpoint(self):
        a = check({API: {"status": 404}, PAGE: {"status": 200, "text": "apply"}})
        self.assertEqual((a["result"], a["closed_evidence"]), ("closed", True))
        self.assertEqual(len(a["checks"][0]["attempts"]), 1)  # a 404 is an answer, not retried

    def test_the_incident_a_waf_challenge_is_named_and_is_not_closure(self):
        a = check({API: {"status": 200, "json": {"id": 77}}, PAGE: WAF})
        self.assertEqual((a["result"], a["closed_evidence"], a["listed_on_board"]), ("unverified", False, True))
        step = a["checks"][1]
        self.assertEqual(step["finding"], "automated-traffic challenge")
        self.assertIn("AWS WAF challenge", step["challenge"])
        self.assertEqual(step["headers"]["x-amzn-waf-action"], "challenge")
        self.assertEqual(len(step["attempts"]), 3)  # bounded retries, then stop
        self.assertIn("not evidence that the job closed", a["reason"])

    def test_transient_failures_are_retried_and_can_recover(self):
        a = check({API: [{"error": "TimeoutError: timed out"}, {"status": 200, "json": {"id": 77}}],
                   PAGE: [{"status": 503}, WAF, {"status": 200, "text": "apply"}]})
        self.assertEqual(a["result"], "open")
        self.assertEqual([len(c["attempts"]) for c in a["checks"]], [2, 3])

    def test_a_persistent_timeout_is_unverified_after_bounded_attempts(self):
        client = FixtureHttpClient({API: {"error": "TimeoutError: timed out"}})
        a = check_availability(client, sp())
        self.assertEqual((a["result"], a["closed_evidence"]), ("unverified", False))
        self.assertEqual(client.requests, 3)


class Base(unittest.TestCase):
    PID_SUFFIX = f":{light_fixture.TRAVEL_ID}"

    def setUp(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("AIAPPLY_") and k != "OPENAI_API_KEY"}
        env.update(AIAPPLY_PROVIDER_FACTORY="tests.light_fixture:provider",
                   AIAPPLY_SOURCES_FACTORY="tests.light_fixture:sources", AIAPPLY_NO_DOTENV="1")
        p = mock.patch.dict(os.environ, env, clear=True)
        p.start()
        self.addCleanup(p.stop)
        self.root = Path(tempfile.mkdtemp(prefix="aiapply-avail-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.app = AppStore(self.root)
        self.app.add_account("alice", PW, "Alice")
        self.app.set_setting("paid_enabled", True)
        self.w = Workspace(self.app, self.app.sign_in("alice", PW)[0])
        self.ledger = Ledger(self.app)
        light_fixture.CALLS.clear()
        saved = dict(light_fixture.PLAN)
        self.addCleanup(lambda: (light_fixture.PLAN.clear(), light_fixture.PLAN.update(saved)))
        self.addCleanup(light_fixture.ROUTE_OVERRIDES.clear)
        from tests.pool_fixture import TITLES
        light_fixture.PLAN["skip_titles"] = [t for t in TITLES if t != "Inventory Analyst"]

    def matched_travel_job(self):
        """Search, answer the travel question with a labelled test "Yes" (applied without a model call)."""
        self.w.find_more("dana-whitcombe", request_id=os.urandom(4).hex())
        job = next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["posting_id"].endswith(self.PID_SUFFIX))
        mem = next(m for m in job["memory"] if m["status"] == "pending")
        self.w.answer("dana-whitcombe", mem["clar_id"], "TEST ANSWER (synthetic): Yes")
        self.assertEqual(self.w.resume_job("dana-whitcombe", job["posting_id"])["status"], "resolved")
        return next(x for x in self.w.rows("dana-whitcombe")["rows"] if x["posting_id"] == job["posting_id"])

    def page_url(self, pid: str) -> str:
        board, num = pid.split(":")[1], pid.split(":")[2]
        return f"https://job-boards.greenhouse.io/{board}/jobs/{num}"

    def api_url(self, pid: str) -> str:
        board, num = pid.split(":")[1], pid.split(":")[2]
        return f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{num}"

    def trace(self, run_id):
        return json.loads((Path(self.w.run(run_id)[1]) / "trace.json").read_text(encoding="utf-8"))["timeline"]


class TestSavedWithWarningAndRecheck(Base):
    def test_unverified_posting_saves_the_reviewed_package_and_never_returns_the_job(self):
        job = self.matched_travel_job()
        pid = job["posting_id"]
        light_fixture.ROUTE_OVERRIDES[self.page_url(pid)] = WAF
        prep = self.w.prepare("dana-whitcombe", job["search_dir"], pid)
        self.assertEqual(prep["status"], "queued", prep.get("detail"))
        tl = self.trace(prep["run_id"])
        self.assertFalse([e for e in tl if e.get("kind") == "return"])  # no unnecessary return to the Scout
        check_ev = next(e for e in tl if e.get("kind") == "availability_check")
        self.assertEqual(check_ev["result"], "unverified")
        pkg = self.w.package_for_run("dana-whitcombe", prep["run_id"])
        m = json.loads((Path(pkg["package_path"]) / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["independent_judge"]["status"], "CLEAR")  # the review is its own, separate fact
        self.assertIn("AVAILABILITY NOT CONFIRMED", m["availability_notice"])
        item = next(p for p in self.w.prepared("dana-whitcombe") if p["identity"] == pid)
        self.assertEqual((item["state"], item["availability_latest"]["summary"]),
                         ("awaiting_review", "Availability not confirmed"))

        # Check again: no model call, no document change; the result is recorded beside the saved one
        files = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in Path(pkg["package_path"]).iterdir()}
        calls, reqs = len(light_fixture.CALLS), self.ledger.total()["requests"]
        self.w.RECHECK_COOLDOWN_S = 0
        light_fixture.ROUTE_OVERRIDES.clear()
        again = self.w.check_posting_again("dana-whitcombe", pid)
        self.assertEqual((again["status"], again["result"]), ("checked", "open"))
        light_fixture.ROUTE_OVERRIDES[self.api_url(pid)] = {"status": 404}
        closed = self.w.check_posting_again("dana-whitcombe", pid)
        self.assertEqual(closed["result"], "closed")
        item = next(p for p in self.w.prepared("dana-whitcombe") if p["identity"] == pid)
        self.assertEqual(item["state"], "held_unavailable")  # identified as closed, never as an open opportunity
        self.assertTrue(item["package_usable"])  # documents preserved for download
        self.assertEqual({f.name: hashlib.sha256(f.read_bytes()).hexdigest()
                          for f in Path(pkg["package_path"]).iterdir()}, files)
        self.assertEqual((len(light_fixture.CALLS), self.ledger.total()["requests"]), (calls, reqs))
        hist = self.w._space().store("dana-whitcombe").availability_history(pid)
        self.assertEqual([h["result"] for h in hist], ["unverified", "open", "closed"])

    def test_a_double_click_does_not_check_twice(self):
        job = self.matched_travel_job()
        prep = self.w.prepare("dana-whitcombe", job["search_dir"], job["posting_id"])
        self.assertEqual(prep["status"], "queued")
        again = self.w.check_posting_again("dana-whitcombe", job["posting_id"])
        self.assertTrue(again.get("repeat"))  # within the cooldown of the saving check: nothing re-requested
        self.assertEqual(len(self.w._space().store("dana-whitcombe").availability_history(job["posting_id"])), 1)


def _old_rule(self, resume_version, cover_letter_version, note):
    """The release rule before 2026-12-01 (to make an attempt end the way the live one did): a non-open check refused
    the save and kept only the drafts."""
    from aiapply.preparer.tools import ToolResult
    a = self.availability()
    self._emit({"actor": "deterministic check", "kind": "availability_check", "posting_id": self.posting.posting_id, **a})
    return ToolResult(False, {"error": f"package held: the availability check returned {a['result'].upper()}",
                              "reason": a["reason"], "drafts_kept": sorted(self.drafts)})


class TestRecovery(Base):
    def held_attempt(self):
        job = self.matched_travel_job()
        pid = job["posting_id"]
        light_fixture.ROUTE_OVERRIDES[self.page_url(pid)] = WAF
        with mock.patch("aiapply.preparer.tools.PreparerWorld._tool_queue_for_review", _old_rule):
            prep = self.w.prepare("dana-whitcombe", job["search_dir"], pid)
        self.assertNotEqual(prep["status"], "queued")
        self.assertIsNone(self.w.package_for_run("dana-whitcombe", prep["run_id"]))
        return pid, prep["run_id"]

    def test_recovery_saves_the_exact_reviewed_files_once_without_any_model_call(self):
        pid, run_id = self.held_attempt()
        self.assertIsNotNone(self.w.finalizable("dana-whitcombe", run_id))
        self.assertTrue(any(a["run_id"] == run_id for a in self.w.needs_attention("dana-whitcombe")))
        trace_before = (Path(self.w.run(run_id)[1]) / "trace.json").read_bytes()
        calls, reqs = len(light_fixture.CALLS), self.ledger.total()["requests"]
        out = self.w.finalize_reviewed("dana-whitcombe", run_id)
        self.assertEqual(out["status"], "finalized", out["detail"])
        self.assertEqual((out["requests"], out["spent_usd"]), (0, 0.0))
        self.assertEqual((len(light_fixture.CALLS), self.ledger.total()["requests"]), (calls, reqs))
        run_dir = Path(self.w.run(run_id)[1])
        self.assertEqual((run_dir / "trace.json").read_bytes(), trace_before)  # the failed trace is untouched
        pkg = Path(self.w.package_for_run("dana-whitcombe", run_id)["package_path"])
        for doc, v in (("resume", "resume-v1"), ("cover_letter", "cover_letter-v1")):
            self.assertEqual((pkg / f"{doc}.pdf").read_bytes(), (run_dir / "preparer-1" / "renders" / f"{v}.pdf").read_bytes())
            saved = json.loads((run_dir / "preparer-1" / "drafts" / f"{v}.json").read_text(encoding="utf-8"))
            self.assertEqual(json.loads((pkg / f"{doc}.json").read_text(encoding="utf-8"))["content"], saved["content"])
        m = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["independent_judge"]["status"], "CLEAR")
        self.assertEqual(m["availability"]["result"], "unverified")
        rec = json.loads((run_dir / "finalization-1.json").read_text(encoding="utf-8"))
        self.assertEqual((rec["status"], rec["model_calls"], rec["original_outcome"]), ("finalized", 0, "held"))
        self.assertEqual(self.w._space().run(run_id)["status"], "held")  # the old attempt's record is not rewritten
        self.assertFalse(any(a["run_id"] == run_id for a in self.w.needs_attention("dana-whitcombe")))
        again = self.w.finalize_reviewed("dana-whitcombe", run_id)
        self.assertEqual(again["status"], "already_saved")
        self.assertEqual(len([p for p in self.w.prepared("dana-whitcombe") if p["identity"] == pid]), 1)
        self.assertFalse((run_dir / "finalize-2").exists())

    def test_simultaneous_recovery_makes_one_package(self):
        pid, run_id = self.held_attempt()
        out = []
        ts = [threading.Thread(target=lambda: out.append(self.w.finalize_reviewed("dana-whitcombe", run_id)["status"]))
              for _ in range(2)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(out.count("finalized"), 1, out)
        self.assertEqual(len([p for p in self.w.prepared("dana-whitcombe") if p["identity"] == pid]), 1)

    def test_a_changed_draft_is_never_saved(self):
        pid, run_id = self.held_attempt()
        f = Path(self.w.run(run_id)[1]) / "preparer-1" / "drafts" / "resume-v1.json"
        d = json.loads(f.read_text(encoding="utf-8"))
        d["content"]["summary"]["text"] += " Edited."
        f.write_text(json.dumps(d), encoding="utf-8")
        out = self.w.finalize_reviewed("dana-whitcombe", run_id)
        self.assertEqual(out["status"], "refused")
        self.assertIn("does not match the reviewed version", out["detail"])
        self.assertIsNone(self.w.package_for_run("dana-whitcombe", run_id))


if __name__ == "__main__":
    unittest.main()
