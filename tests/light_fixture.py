"""Offline doubles for light discovery (discovery-2026-12-01): the pool fixture's FICTIONAL boards, one posting with a
stated travel requirement, and a REACTIVE scripted Scout that reads the last tool result and records decisions with the
real tools. It is SCRIPTED (written by a test author), never a model decision; it exercises the tools and the service.

PLAN controls it: {"skip_titles": [...], "fit": "reasonable", "per_request": n}. CALLS records each provider made."""

from __future__ import annotations

import itertools
import json
from typing import Any

from aiapply.scout.provider import ScriptedProvider, scripted_response
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry
from tests import pool_fixture

GH = pool_fixture.GH
TRAVEL_ID = 101  # fixture-alpha posting 101 ("Inventory Analyst") states a travel requirement
TRAVEL_LINE = "Ability to travel up to 25% of the time to distribution centers."
PLAN: dict[str, Any] = {"skip_titles": ["Software Engineer", "Account Executive"], "fit": "reasonable"}
CALLS: list[dict[str, Any]] = []


def routes() -> dict[str, Any]:
    r = pool_fixture.routes()
    url = f"{GH}/fixture-alpha/jobs/{TRAVEL_ID}"
    body = r[url]["json"]
    r[url] = {"status": 200, "json": {**body, "content": body["content"].replace(
        "- SQL.", f"- SQL.\n- {TRAVEL_LINE}")}}
    return r


ROUTE_OVERRIDES: dict[str, Any] = {}  # a test's changed job-board answers (e.g. a WAF challenge on an application page)


def sources(employers: list[str]):
    client = FixtureHttpClient({**routes(), **ROUTE_OVERRIDES})
    return SourceRegistry(pool_fixture.BOARDS, live_client=None, fixture=client), client


class ReactiveScout(ScriptedProvider):
    """Decides from the last tool result: next_prospects -> record_decisions for every prospect -> next_prospects ...
    -> finish_search when nothing remains. A targeted recheck records one recommendation for its posting."""

    discovery_mode = "light"

    def __init__(self, focus: str | None = None) -> None:
        super().__init__([])
        self.focus = focus
        self._n = itertools.count(1)

    def create(self, request: dict[str, Any]):
        self.requests.append(json.loads(json.dumps(request)))
        i = next(self._n)
        last = next((x for x in reversed(request["input"]) if isinstance(x, dict)
                     and x.get("type") == "function_call_output"), None)
        out = json.loads(last["output"]) if last else {}
        if self.focus:
            if last is None:
                step = self._decide([{"posting_id": self.focus, "title": ""}])
            else:
                step = {"call": "finish_search", "arguments": {"summary": "SCRIPTED", "reason": "other", "why": "x"}}
            return scripted_response(step, i)
        prospects = out.get("prospects") if isinstance(out, dict) else None
        if prospects:
            return scripted_response(self._decide(prospects), i)
        if isinstance(out, dict) and out.get("prospects") == [] or (isinstance(out, dict) and out.get("search")):
            step = {"call": "finish_search", "arguments": {"summary": "SCRIPTED: nothing remains.",
                                                           "reason": "no_relevant_candidates_remain", "why": "x"}}
            return scripted_response(step, i)
        return scripted_response({"call": "next_prospects", "arguments": {"why": "SCRIPTED: next postings."}}, i)

    def _decide(self, prospects: list[dict[str, Any]]) -> dict[str, Any]:
        decisions = []
        for p in prospects:
            skip = any(t.lower() in (p.get("title") or "").lower() for t in PLAN.get("skip_titles", []))
            decisions.append({"posting_id": p["posting_id"], "decision": "skip" if skip else "recommend",
                              "fit_strength": None if skip else PLAN.get("fit", "reasonable"),
                              "reason": f"SCRIPTED: a different occupation ({p.get('title')})." if skip else
                              f"SCRIPTED: operations analytics with SQL (job-01) for {p.get('title')}.",
                              "evidence_ids": [] if skip else ["job-01"],
                              "apparent_gaps": [] if skip else ["Lean Six Sigma Green Belt (preferred)"],
                              "to_confirm": [], "question": None, "condition": None, "other_blockers": []})
        return {"call": "record_decisions", "arguments": {"decisions": decisions, "why": "SCRIPTED: decide shown."}}


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    focus = (context.get("focus") or {}).get("posting_id") if context.get("focus") and not (
        context.get("focus") or {}).get("continuation") else None
    if phase == "discovery":
        p = ReactiveScout(focus)
    else:  # preparation from a light discovery result: the existing scripted Preparer, Judge and comparison
        from tests import live_fixture
        p = live_fixture.provider(phase, context)
    p.discovery_mode = "light"
    CALLS.append({"phase": phase, "provider": p, "focus": focus})
    return p
