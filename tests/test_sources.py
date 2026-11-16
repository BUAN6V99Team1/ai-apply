"""Offline tests for job-board discovery (M3). Provider responses are SAVED fixtures (SIMULATED);
the adapter, registry, and Scout tool code are REAL. No network access.
"""

import json
import unittest

from aiapply.scout.agent import load_scenario, run_scout
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.adapters import fetch_greenhouse, fetch_lever, greenhouse_list_url, html_to_text, lever_list_url
from aiapply.sources.http import FixtureHttpClient, UrllibClient
from aiapply.sources.registry import build_registry, fixture_client, load_employer_config

FIXTURE_EMPLOYERS = ["Northwind Logistics (fixture)", "Harborline Freight (fixture)", "Quiet Pines Supply (fixture)",
                     "Stalled Board Co (fixture)"]
NW = "greenhouse:northwind-logistics:4100001"


def gh_job(id_, title, url=None):
    return {"id": id_, "title": title, "location": {"name": "Columbus, OH"},
            "absolute_url": url or f"https://job-boards.greenhouse.io/acme/jobs/{id_}", "content": "&lt;p&gt;Body&lt;/p&gt;"}


class TestAdapters(unittest.TestCase):
    def test_greenhouse_normalization(self):
        fetch = fetch_greenhouse(fixture_client(), "northwind-logistics", "Northwind Logistics (fixture)")
        self.assertTrue(fetch.ok)
        p = fetch.postings[0]
        self.assertEqual((p.identity, p.title, p.location), (NW, "Operations Analyst", "Columbus, OH"))
        self.assertEqual(p.application_url, "https://job-boards.greenhouse.io/northwind-logistics/jobs/4100001?gh_src=newsletter")
        self.assertEqual(p.description, "")  # listings omit content (INC-006); fetched per posting on read
        self.assertFalse(p.extra["description_loaded"])
        self.assertTrue(p.simulated)

    def test_greenhouse_description_is_fetched_from_the_posting_endpoint(self):
        reg = build_registry(["Northwind Logistics (fixture)"], allow_network=False)
        reg.search("Northwind Logistics (fixture)")
        full, request, error = reg.detail(NW)
        self.assertIsNone(error)
        self.assertEqual(request["url"], "https://boards-api.greenhouse.io/v1/boards/northwind-logistics/jobs/4100001")
        self.assertIn("2+ years of analytics experience", full.description)
        self.assertNotIn("&lt;", full.description)
        self.assertEqual(reg.detail(NW)[1], None)  # fetched once

    def test_oversized_response_is_reported_not_parsed(self):
        from unittest import mock
        from aiapply.sources import http as h

        class Big:
            status = 200
            def read(self, n): return b"x" * n
            def geturl(self): return "https://example.test/big"
            def __enter__(self): return self
            def __exit__(self, *a): return False

        with mock.patch.object(h.urllib.request, "build_opener", return_value=mock.Mock(open=lambda *a, **k: Big())):
            resp = UrllibClient().get("https://example.test/big")
        self.assertIn("larger than", resp.error)
        self.assertEqual(resp.body, b"")

    def test_lever_normalization(self):
        fetch = fetch_lever(fixture_client(), "harborline-freight", "Harborline Freight (fixture)")
        p = fetch.postings[0]
        self.assertEqual(p.identity, "lever:harborline-freight:7d1f0c2e-5a1b-4c3d-9e8f-000000000001")
        self.assertTrue(p.application_url.endswith("/apply"))
        self.assertTrue(p.posting_url.startswith("https://jobs.lever.co/harborline-freight/"))
        self.assertIn("Safety stock", p.description)

    def test_empty_board_is_a_successful_result(self):
        fetch = fetch_greenhouse(fixture_client(), "quiet-pines-supply", "Quiet Pines Supply (fixture)")
        self.assertEqual((fetch.ok, fetch.postings, fetch.error), (True, [], None))

    def test_failing_board_reports_error(self):
        fetch = fetch_lever(fixture_client(), "stalled-board", "Stalled Board Co (fixture)")
        self.assertFalse(fetch.ok)
        self.assertIn("TimeoutError", fetch.error)

    def test_same_title_different_id_stay_distinct(self):
        fetch = fetch_greenhouse(fixture_client(), "northwind-logistics", "Northwind Logistics (fixture)")
        same = [p for p in fetch.postings if p.title == "Operations Analyst"]
        self.assertEqual(len(same), 2)
        self.assertEqual(len({p.identity for p in same}), 2)

    def test_rename_and_tracking_parameter_keep_identity(self):
        url = greenhouse_list_url("acme")
        client = FixtureHttpClient({url: [
            {"status": 200, "json": {"jobs": [gh_job(77, "Ops Analyst")]}},
            {"status": 200, "json": {"jobs": [gh_job(77, "Operations Analyst II", "https://job-boards.greenhouse.io/acme/jobs/77?utm_source=x")]}},
        ]})
        first = fetch_greenhouse(client, "acme", "Acme").postings[0]
        second = fetch_greenhouse(client, "acme", "Acme").postings[0]
        self.assertEqual(first.identity, second.identity)
        self.assertNotEqual(first.title, second.title)
        self.assertEqual(second.application_url, "https://job-boards.greenhouse.io/acme/jobs/77?utm_source=x")

    def test_unexpected_shape_and_rate_limit_are_errors_not_postings(self):
        url = lever_list_url("acme")
        for spec, needle in (({"status": 200, "json": {"oops": 1}}, "unexpected response shape"), ({"status": 429}, "429")):
            fetch = fetch_lever(FixtureHttpClient({url: spec}), "acme", "Acme")
            self.assertFalse(fetch.ok)
            self.assertIn(needle, fetch.error)

    def test_html_to_text_unescapes_greenhouse_content(self):
        self.assertEqual(html_to_text("&lt;ul&gt;&lt;li&gt;SQL &amp;amp; Excel&lt;/li&gt;&lt;/ul&gt;"), "- SQL & Excel")

    def test_live_client_refuses_plain_http(self):
        self.assertIn("only https", UrllibClient().get("http://example.com").error)


class TestRegistryAndConfig(unittest.TestCase):
    def test_live_boards_have_ownership_evidence(self):
        live = [e for e in load_employer_config() if e["mode"] == "live"]
        self.assertEqual({e["provider"] for e in live}, {"greenhouse", "lever"})
        for e in live:
            self.assertTrue(e["ownership_evidence"].strip())

    def test_live_board_without_network_permission_fails_cleanly(self):
        reg = build_registry(["Flexport"], allow_network=False)
        fetch = reg.search("Flexport")
        self.assertFalse(fetch.ok)
        self.assertIn("network access is disabled", fetch.error)


def s(tool, **a):
    return {"agent": "scout", "call": tool, "arguments": {**a, "why": f"SCRIPTED: {tool}"}}


class TestScoutUsesAdapters(unittest.TestCase):
    """SCRIPTED Scout choices over REAL adapter code and SIMULATED provider responses."""

    @classmethod
    def setUpClass(cls):
        reqs = [{"requirement": "2+ years of analytics in a warehouse or distribution environment", "required": True,
                 "status": "met", "evidence_refs": ["pv-5f521747eb3980cd:job-01", "pv-5f521747eb3980cd:job-02"]}]
        steps = [s("list_employers"), s("search_postings", employer="Stalled Board Co (fixture)", keywords=""),
                 s("search_postings", employer="Quiet Pines Supply (fixture)", keywords=""),
                 s("search_postings", employer="Northwind Logistics (fixture)", keywords="analyst operations"),
                 s("read_posting", posting_id=NW), s("get_candidate_evidence", evidence_ids=[]),
                 s("handoff_to_preparer", posting_id=NW, requirements=reqs, unresolved_gaps=[],
                   recommendation_reason="SCRIPTED")]
        cls.events: list = []
        cls.reg = build_registry(FIXTURE_EMPLOYERS, allow_network=False)
        cls.srun = run_scout(load_scenario("m3-fixture-boards"), ScriptedProvider(steps), Budget(0.10),
                            sources=cls.reg, events=cls.events)
        cls.obs = [st.get("observation") for st in cls.srun.trace["steps"]]

    def test_list_marks_source_boards(self):
        rows = {r["name"]: r for r in self.obs[0]["employers"]}
        self.assertEqual(rows["Northwind Logistics (fixture)"]["retrieval"], "SIMULATED fixture")

    def test_one_board_failing_does_not_block_others(self):
        self.assertIn("could not be read", self.obs[1]["error"])
        self.assertEqual(self.obs[2]["result_count"], 0)  # empty board is a legitimate result
        self.assertEqual(self.obs[3]["result_count"], 2)

    def test_keyword_filter_is_literal(self):
        titles = [r["title"] for r in self.obs[3]["results"]]
        self.assertEqual(titles, ["Operations Analyst", "Operations Analyst"])
        self.assertEqual(self.obs[3]["board_posting_count"], 3)

    def test_brief_carries_source_and_application_link(self):
        self.assertEqual(self.srun.status, "handoff")
        src = self.srun.result["source"]
        self.assertEqual(src["identity"], NW)
        self.assertEqual(src["application_url"], "https://job-boards.greenhouse.io/northwind-logistics/jobs/4100001?gh_src=newsletter")
        self.assertEqual(src["retrieval"], "SIMULATED fixture response")
        self.assertTrue(src["retrieved_at"])

    def test_provider_responses_are_trace_events(self):
        fetches = [e for e in self.events if e["kind"] == "source_fetch"]
        self.assertEqual([e["employer"] for e in fetches],
                         ["Stalled Board Co (fixture)", "Quiet Pines Supply (fixture)", "Northwind Logistics (fixture)"])
        self.assertEqual(fetches[0]["actor"], "provider response")
        self.assertFalse(fetches[0]["ok"])
        self.assertEqual(json.loads(json.dumps(fetches[2]["request"]))["status"], 200)


if __name__ == "__main__":
    unittest.main()


class TestQueueGateWithoutAvailabilityCheck(unittest.TestCase):
    def test_job_board_posting_cannot_queue_without_a_checker(self):
        import tempfile
        from pathlib import Path
        from aiapply.evidence import load_profile
        from aiapply.preparer.render import ReportLabRenderer
        from aiapply.preparer.tools import PreparerWorld
        from aiapply.sources.adapters import to_posting
        from tests.preparer_fixtures import brief_for
        reg = build_registry(FIXTURE_EMPLOYERS, allow_network=False)
        reg.search("Northwind Logistics (fixture)")
        sp = reg.postings[NW]
        with tempfile.TemporaryDirectory() as tmp:
            w = PreparerWorld(profile=load_profile(), posting=to_posting(sp), brief=brief_for(NW), renderer=ReportLabRenderer(),
                              out_dir=Path(tmp), as_of="2026-11-16", run_label="SCRIPTED", workflow_run_id="t")
            w.source = sp.source_block()
            res = w.execute("queue_for_review", json.dumps({"resume_version": "resume-v1", "cover_letter_version": "cover_letter-v1",
                                                             "note": "n", "why": "SCRIPTED"}))
        self.assertIn("no release-time availability check is configured", json.dumps(res.output))
