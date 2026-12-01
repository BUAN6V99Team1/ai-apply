"""Release-time availability checks (M3). Provider responses are SIMULATED fixtures; the check, the
queue gate, and the job history are REAL code. Workflow choices are SCRIPTED.
"""

import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

from aiapply import workflow as wf
from aiapply.history import HistoryStore
from aiapply.scout.agent import load_scenario
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.adapters import SourcePosting
from aiapply.sources.availability import check_availability
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry, load_employer_config
from tests.preparer_fixtures import load_script

GH_API = "https://boards-api.greenhouse.io/v1/boards/acme/jobs/55"
GH_PAGE = "https://job-boards.greenhouse.io/acme/jobs/55"
NW = "greenhouse:northwind-logistics:4100001"
NW_API = "https://boards-api.greenhouse.io/v1/boards/northwind-logistics/jobs/4100001"
NW_PAGE = "https://job-boards.greenhouse.io/northwind-logistics/jobs/4100001?gh_src=newsletter"


def gh(app_url=GH_PAGE):
    return SourcePosting("greenhouse", "acme", "55", "Acme", "Ops Analyst", "Columbus, OH", "", app_url, app_url, "t")


def lv():
    pid = "abc-123"
    return SourcePosting("lever", "acme", pid, "Acme", "Ops Analyst", "", "", f"https://jobs.lever.co/acme/{pid}",
                         f"https://jobs.lever.co/acme/{pid}/apply", "t")


def check(routes, sp=None):
    client = FixtureHttpClient(routes)
    return check_availability(client, sp or gh()), client


class TestAvailabilityCheck(unittest.TestCase):
    def test_open_needs_board_listing_and_posting_specific_page(self):
        res, client = check({GH_API: {"status": 200, "json": {"id": 55}}, GH_PAGE: {"status": 200, "text": "ok"}})
        self.assertEqual(res["result"], "open")
        self.assertEqual(len(res["checks"]), 2)
        self.assertEqual(client.requests, 2)
        self.assertTrue(res["mode"].startswith("SIMULATED"))
        self.assertIn("not independent corroboration", res["corroboration"])

    def test_board_404_is_closed_without_a_second_request(self):
        res, client = check({GH_API: {"status": 404}})
        self.assertEqual(res["result"], "closed")
        self.assertIn("no longer lists", res["reason"])
        self.assertEqual(client.requests, 1)

    def test_generic_careers_redirect_is_not_open(self):
        """The professor's case: HTTP 200 from a generic page after a redirect."""
        res, _ = check({GH_API: {"status": 200, "json": {"id": 55}},
                        GH_PAGE: {"status": 200, "redirect_to": "https://job-boards.greenhouse.io/acme?error=true"}})
        self.assertEqual(res["result"], "unverified")
        self.assertIn("does not identify this posting", res["reason"])
        self.assertEqual(res["checks"][1]["finding"], "redirected to a generic page")

    def test_employer_hosted_redirect_and_delegation_described(self):
        url = "https://www.acme.example/careers/roles/55?gh_jid=55"
        res, _ = check({GH_API: {"status": 200, "json": {"id": 55}},
                        url: {"status": 200, "redirect_to": "https://www.acme.example/careers/roles"}}, gh(url))
        self.assertEqual(res["result"], "unverified")
        self.assertIn("employer-hosted", res["corroboration"])
        self.assertIn("delegates to the same ATS", res["corroboration"])

    def test_transient_errors_are_unverified_not_closed(self):
        for spec in ({"error": "TimeoutError: timed out"}, {"status": 429}, {"status": 503}):
            res, _ = check({GH_API: spec})
            self.assertEqual(res["result"], "unverified", spec)
        res, _ = check({GH_API: {"status": 200, "json": {"id": 55}}, GH_PAGE: {"error": "TimeoutError"}})
        self.assertEqual(res["result"], "unverified")

    def test_wrong_posting_in_body_is_unverified(self):
        res, _ = check({GH_API: {"status": 200, "json": {"id": 99}}})
        self.assertEqual(res["result"], "unverified")

    def test_lever_open_and_closed(self):
        api, apply = "https://api.lever.co/v0/postings/acme/abc-123", "https://jobs.lever.co/acme/abc-123/apply"
        self.assertEqual(check({api: {"status": 200, "json": {"id": "abc-123"}}, apply: {"status": 200}}, lv())[0]["result"], "open")
        self.assertEqual(check({api: {"status": 404}}, lv())[0]["result"], "closed")


def fixture_routes():
    return json.loads(Path(wf.REPO_ROOT / "data/sources/fixtures/responses.json").read_text(encoding="utf-8"))["routes"]


def then(later):
    """The posting endpoint answers normally when the Scout reads the posting, then `later` at queue time."""
    return [fixture_routes()[NW_API], later]


def registry_with(overrides):
    routes = fixture_routes()
    routes.update(overrides)
    names = ["Northwind Logistics (fixture)"]
    return SourceRegistry([e for e in load_employer_config() if e["employer"] in names], fixture=FixtureHttpClient(routes))


class TestReleaseGate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = HistoryStore(Path(self.tmp.name) / "h.sqlite3")

    def tearDown(self):
        self.tmp.cleanup()

    def run_wf(self, script, overrides=None, out="run"):
        return wf.run_workflow(load_scenario("m3-fixture-boards"), ScriptedProvider(script), Budget(0.15),
                               out_dir=Path(self.tmp.name) / out, store=self.store, sources=registry_with(overrides or {}))

    def test_open_posting_queues_with_link_and_check_time(self):
        run = self.run_wf(load_script("m3_fixture_e2e.json"))
        self.assertEqual(run.status, "queued")
        m = run.result
        self.assertEqual(m["posting"]["job_board"]["application_url"], NW_PAGE)
        self.assertEqual((m["availability"]["result"], bool(m["availability"]["checked_at"])), ("open", True))
        self.assertEqual(self.store.job(NW)["state"], "awaiting_review")
        brief = (run.out_dir / "preparer-1" / "package" / "evidence_brief.md").read_text(encoding="utf-8")
        self.assertIn("Availability check at queue time", brief)

    # INC-018 (2026-12-01): document completion and posting availability are separate facts. Before, a non-open check
    # refused the save, discarded nothing but released nothing, and the model returned the job to the Scout.
    def test_posting_closed_between_discovery_and_queue_keeps_the_reviewed_documents_as_closed(self):
        run = self.run_wf(load_script("m3_closed_during_prep.json"),
                          {NW_API: then({"status": 404}),
                           NW_PAGE: {"status": 200, "redirect_to": "https://job-boards.greenhouse.io/northwind-logistics?error=true"}})
        self.assertEqual(run.status, "queued")  # the reviewed pair is saved, not lost
        obs = next(e for e in run.trace["timeline"] if e["kind"] == "observation" and e["tool"] == "queue_for_review")
        self.assertTrue(obs["ok"])
        self.assertEqual(obs["result"]["posting_availability"]["result"], "closed")
        check_ev = next(e for e in run.trace["timeline"] if e["kind"] == "availability_check")
        self.assertEqual((check_ev["actor"], check_ev["result"], check_ev["closed_evidence"]),
                         ("deterministic check", "closed", True))
        m = run.result
        self.assertEqual(m["status"], "saved_posting_closed")
        self.assertIn("POSTING CLOSED", m["availability_notice"])
        self.assertEqual(self.store.job(NW)["state"], "held_unavailable")  # never shown as an open opportunity
        self.assertIsNotNone(self.store.queue_entry(NW))
        self.assertEqual(self.store.latest_availability(NW)["result"], "closed")
        self.assertFalse(any(e["kind"] == "return" for e in run.trace["timeline"]))

    def test_unverified_saves_the_package_with_a_warning(self):
        run = self.run_wf(load_script("m3_closed_during_prep.json"), {NW_API: then({"error": "TimeoutError: timed out"})})
        self.assertEqual(run.status, "queued")
        m = run.result
        self.assertEqual((m["status"], m["availability"]["result"]), ("queued_for_human_review", "unverified"))
        self.assertIn("AVAILABILITY NOT CONFIRMED", m["availability_notice"])
        self.assertEqual(len(m["availability"]["checks"][0]["attempts"]), 3)  # bounded retries of a timeout
        self.assertEqual(self.store.job(NW)["state"], "awaiting_review")
        self.assertIn("not confirmed", self.store.job(NW)["state_reason"])
        brief = (run.out_dir / "preparer-1" / "package" / "evidence_brief.md").read_text(encoding="utf-8")
        self.assertIn("Posting availability not confirmed", brief)
        self.assertFalse(any(e["kind"] == "return" for e in run.trace["timeline"]))

    def test_overlapping_workflows_queue_one_package(self):
        script = load_script("m3_fixture_e2e.json")
        results = {}

        def go(name):
            results[name] = self.run_wf(list(script), out=name)

        threads = [threading.Thread(target=go, args=(n,)) for n in ("a", "b")]
        [t.start() for t in threads]
        [t.join() for t in threads]
        statuses = sorted(r.status for r in results.values())
        self.assertEqual(statuses.count("queued"), 1, statuses)
        with closing(sqlite3.connect(self.store.path)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM queue").fetchone()[0], 1)
        packages = [p for p in Path(self.tmp.name).glob("*/preparer-1/package")]
        self.assertEqual(len(packages), 1)


if __name__ == "__main__":
    unittest.main()
