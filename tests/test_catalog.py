"""The verified employer catalog's integrity, and Lever's documented skip/limit paging fallback (offline)."""

from __future__ import annotations

import json
import unittest
from urllib.parse import parse_qs, urlparse

from aiapply.sources.adapters import LEVER_PAGE, fetch_lever
from aiapply.sources.http import HttpResponse
from aiapply.sources.registry import load_employer_config


class TestCatalog(unittest.TestCase):
    def test_every_live_board_records_its_evidence(self):
        live = [e for e in load_employer_config() if e["mode"] == "live"]
        self.assertGreaterEqual(len(live), 20)
        keys = set()
        for e in live:
            for f in ("employer", "provider", "board", "industry", "careers_url", "ownership_evidence", "verified_at"):
                self.assertTrue(e.get(f), (e["employer"], f))
            self.assertIn(e["provider"], ("greenhouse", "lever"))
            self.assertTrue(e["careers_url"].startswith("https://"))
            self.assertNotIn((e["provider"], e["board"]), keys)
            keys.add((e["provider"], e["board"]))
        self.assertGreaterEqual(len({e["industry"] for e in live}), 10)


class PagedLever:
    """Whole listing too large (as the real client reports it); pages of 100 served from a list."""

    simulated = True

    def __init__(self, n: int) -> None:
        self.items = [{"id": f"p{i}", "text": f"Analyst {i}", "categories": {"location": "Remote - US"},
                       "hostedUrl": f"https://jobs.lever.co/x/p{i}", "applyUrl": f"https://jobs.lever.co/x/p{i}/apply",
                       "descriptionPlain": "x"} for i in range(n)]
        self.urls: list[str] = []

    def get(self, url: str, accept: str = "application/json") -> HttpResponse:
        self.urls.append(url)
        q = parse_qs(urlparse(url).query)
        if "skip" not in q:
            return HttpResponse(url, 200, url, error="response larger than the 3,000,000-byte cap; not parsed")
        s, lim = int(q["skip"][0]), int(q["limit"][0])
        return HttpResponse(url, 200, url, body=json.dumps(self.items[s:s + lim]).encode())


class TestLeverPaging(unittest.TestCase):
    def test_oversized_listing_is_fetched_in_documented_pages(self):
        c = PagedLever(250)
        f = fetch_lever(c, "x", "X")
        self.assertTrue(f.ok, f.error)
        self.assertEqual(len(f.postings), 250)
        self.assertEqual(len({p.identity for p in f.postings}), 250)
        self.assertEqual(len(c.urls), 1 + 3)  # the refused whole listing, then 100 + 100 + 50
        self.assertTrue(all(f"limit={LEVER_PAGE}" in u for u in c.urls[1:]))


if __name__ == "__main__":
    unittest.main()
