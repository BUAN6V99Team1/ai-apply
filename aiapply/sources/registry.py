"""Configured employer boards and the clients used to reach them.

``SourceRegistry`` maps a configured employer name to its provider and board,
fetches each board at most once per run, and keeps the normalized postings. The
model chooses which employer to search and which posting to read; the registry
only supplies facts.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aiapply.evidence import REPO_ROOT
from aiapply.sources.adapters import FETCHERS, BoardFetch, SourcePosting, fetch_greenhouse_detail
from aiapply.sources.http import FixtureHttpClient, HttpClient, UrllibClient

EMPLOYERS_PATH = REPO_ROOT / "data" / "sources" / "employers.json"
FIXTURE_RESPONSES_PATH = REPO_ROOT / "data" / "sources" / "fixtures" / "responses.json"


def load_employer_config(path: Path | str = EMPLOYERS_PATH) -> list[dict[str, Any]]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["employers"]


def fixture_client(path: Path | str = FIXTURE_RESPONSES_PATH) -> FixtureHttpClient:
    return FixtureHttpClient(json.loads(Path(path).read_text(encoding="utf-8"))["routes"])


class SourceRegistry:
    def __init__(self, employers: list[dict[str, Any]], *, live_client: HttpClient | None = None,
                 fixture: HttpClient | None = None) -> None:
        self.by_name = {e["employer"]: e for e in employers}
        self.live_client = live_client
        self.fixture = fixture
        self.fetches: dict[str, BoardFetch] = {}
        self.postings: dict[str, SourcePosting] = {}

    def preload(self, employer: str, fetch: BoardFetch) -> None:
        """Install a listing fetched (or read from the cache) ahead of the Scout's session."""
        self.fetches[employer] = fetch
        for p in fetch.postings:
            self.postings[p.identity] = p

    def has(self, employer: str) -> bool:
        return employer in self.by_name

    def client_for(self, employer: str) -> HttpClient | None:
        return self.live_client if self.by_name[employer]["mode"] == "live" else self.fixture

    def describe(self, employer: str) -> dict[str, Any]:
        e = self.by_name[employer]
        return {"source": e["provider"], "board": e["board"],
                "retrieval": "LIVE (read-only)" if e["mode"] == "live" else "SIMULATED fixture"}

    def search(self, employer: str) -> BoardFetch:
        if employer in self.fetches:
            return self.fetches[employer]
        e = self.by_name[employer]
        client = self.client_for(employer)
        if client is None:
            fetch = BoardFetch(False, e["provider"], e["board"], employer, {"url": None},
                               error="network access is disabled for this run (start with --allow-network for live boards)")
        else:
            fetch = FETCHERS[e["provider"]](client, e["board"], employer)
        self.fetches[employer] = fetch
        for p in fetch.postings:
            self.postings[p.identity] = p
        return fetch

    def detail(self, identity: str) -> tuple[SourcePosting | None, dict[str, Any] | None, str | None]:
        """Return the posting with its description, fetching it once if the listing omitted it."""
        sp = self.postings[identity]
        if sp.extra.get("description_loaded", True):
            return sp, None, None
        client = self.client_for(sp.employer)
        if client is None:
            return None, None, "network access is disabled for this run"
        full, request, error = fetch_greenhouse_detail(client, sp)
        if full is not None:
            self.postings[identity] = full
        return full, request, error


def build_registry(employer_names: list[str], *, allow_network: bool, config_path: Path | str = EMPLOYERS_PATH,
                   fixture: HttpClient | None = None) -> SourceRegistry:
    config = {e["employer"]: e for e in load_employer_config(config_path)}
    unknown = [n for n in employer_names if n not in config]
    if unknown:
        raise ValueError(f"source employers not in {config_path}: {unknown}")
    return SourceRegistry([config[n] for n in employer_names],
                          live_client=UrllibClient() if allow_network else None,
                          fixture=fixture if fixture is not None else fixture_client())
