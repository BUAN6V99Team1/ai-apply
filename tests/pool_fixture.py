"""Offline doubles for the multi-employer candidate pool (tests and browser verification only).

Four FICTIONAL boards: three answer (Greenhouse and Lever shapes), one always times out. Postings mix titles that
match the synthetic profiles' terms with ones that do not, U.S. and non-U.S. locations, a multi-location posting,
and a duplicated listing entry. ``provider`` builds a SCRIPTED Scout plan from the actual pool it is given, so the
mechanics (batches, dispositions, finish reasons, continuation) are exercised exactly; it is not a model decision.

Set ``PLAN`` to control the script: {"batches": n, "recommend_every": k, "finish": reason}, optionally
"read_per_batch": n (only the first n rows of each batch are read; the rest stay offered, not assessed) and
"undecided_last": true (one more posting is read and never decided), "unsupported_first": true (the first posting's SQL item quotes a record that does not show SQL, twice, so it is
held for support), "hold_first": true (the first posting is
recommended twice with a required item missing, so it is recorded as held), "cut_off_at": i (the response
assessing the i-th posting of a batch is cut off at the output cap once; "cut_off_twice": true, twice in a row).
"""

from __future__ import annotations

import copy
import json
from typing import Any

from aiapply.candidates import get_candidate
from aiapply.samples import _s
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry

BOARDS = [
    {"employer": "Alpha Distribution (fixture)", "provider": "greenhouse", "board": "fixture-alpha", "mode": "fixture"},
    {"employer": "Beacon Grocers (fixture)", "provider": "greenhouse", "board": "fixture-beacon", "mode": "fixture"},
    {"employer": "Cobalt Freight (fixture)", "provider": "lever", "board": "fixture-cobalt", "mode": "fixture"},
    {"employer": "Down Board Co (fixture)", "provider": "greenhouse", "board": "fixture-down", "mode": "fixture"},
]
TITLES = ["Operations Analyst", "Inventory Analyst", "Warehouse Operations Analyst", "Distribution Data Analyst",
          "Supply Chain Analyst", "Labor Planning Analyst", "Software Engineer", "Account Executive"]
PLAN: dict[str, Any] = {"batches": 1, "recommend_every": 1, "finish": "other"}
CALLS: list[dict[str, Any]] = []
GH = "https://boards-api.greenhouse.io/v1/boards"


def text(title: str) -> str:
    return (f"FICTIONAL fixture posting: {title}.\n\nRequirements:\n- 2+ years of operations analytics.\n- SQL.\n\n"
            "Preferred:\n- Lean Six Sigma Green Belt.")


def routes(alpha_n: int = 8, beacon_n: int = 6, cobalt_n: int = 6) -> dict[str, Any]:
    r: dict[str, Any] = {}
    for board, n, base in (("fixture-alpha", alpha_n, 100), ("fixture-beacon", beacon_n, 200)):
        jobs = []
        for i in range(n):
            loc = "London, UK" if i == n - 1 else ("Columbus, OH; Dallas, TX; Reno, NV" if i == 2 else "Columbus, OH")
            jobs.append({"id": base + i, "title": TITLES[i % len(TITLES)], "location": {"name": loc},
                         "absolute_url": f"https://job-boards.greenhouse.io/{board}/jobs/{base + i}"})
            r[f"{GH}/{board}/jobs/{base + i}"] = {"status": 200, "json": {"id": base + i, "title": TITLES[i % len(TITLES)],
                                                                         "content": text(TITLES[i % len(TITLES)])}}
            r[f"https://job-boards.greenhouse.io/{board}/jobs/{base + i}"] = {"status": 200, "text": "apply"}
        jobs.append(dict(jobs[1]))  # a duplicated listing entry (same identity)
        r[f"{GH}/{board}/jobs"] = {"status": 200, "json": {"jobs": jobs}}
    items = []
    for i in range(cobalt_n):
        pid = f"c-{i:02d}"
        items.append({"id": pid, "text": TITLES[(i + 3) % len(TITLES)], "categories": {"location": "Remote - US"},
                      "descriptionPlain": text(TITLES[(i + 3) % len(TITLES)]),
                      "hostedUrl": f"https://jobs.lever.co/fixture-cobalt/{pid}",
                      "applyUrl": f"https://jobs.lever.co/fixture-cobalt/{pid}/apply"})
        r[f"https://api.lever.co/v0/postings/fixture-cobalt/{pid}"] = {"status": 200, "json": {"id": pid}}
        r[f"https://jobs.lever.co/fixture-cobalt/{pid}/apply"] = {"status": 200, "text": "apply"}
    r["https://api.lever.co/v0/postings/fixture-cobalt?mode=json"] = {"status": 200, "json": items}
    r[f"{GH}/fixture-down/jobs"] = {"error": "TimeoutError: The read operation timed out"}
    return r


CLIENT: list[FixtureHttpClient] = []


def sources(employers: list[str]):
    client = FixtureHttpClient(routes())
    CLIENT.append(client)
    return SourceRegistry(BOARDS, live_client=None, fixture=client), client


def pool_script(pool: Any, pv: str, decided: set[str], plan: dict[str, Any], target: int) -> list[dict[str, Any]]:
    # This fixture scripts the earlier one-posting-at-a-time flow with 12-row batches (its tests check that flow's
    # mechanics); the staged screening flow has its own fixture (tests/screening_fixture.py).
    pool.screen_size, pool.screen_per_employer = 12, 3
    sim = copy.deepcopy(pool)
    met = [{"requirement": "2+ years of operations analytics", "required": True, "status": "met",
            "evidence_refs": [f"{pv}:job-01"]},
           {"requirement": "SQL", "required": True, "status": "met", "evidence_refs": [f"{pv}:job-01"]}]
    steps = [_s("list_employers", "SCRIPTED: see the catalog."),
             _s("get_candidate_evidence", "SCRIPTED: read the evidence.", evidence_ids=[])]
    recs = 0
    undecided = None
    for _ in range(plan["batches"]):
        steps.append(_s("next_candidates", "SCRIPTED: next batch."))
        batch = sim.next_batch(decided=decided)
        n = plan.get("read_per_batch") or len(batch)  # read only the first n: the rest stay offered, not assessed
        if plan.get("undecided_last") and len(batch) > n:
            undecided = batch[n]  # read in full, never decided
        for i, c in enumerate(batch[:n]):
            steps.append(_s("read_posting", "SCRIPTED: read it.", posting_id=c.identity))
            if plan.get("hold_first") and recs == 0 and i == 0:  # omit a required item twice: recorded as HELD
                bad = dict(posting_id=c.identity, requirements=met[:1], unresolved_gaps=[], material_gap="",
                           fit_reason=f"SQL operations reporting (job-01) fits {c.title}.", fit_strength="moderate")
                steps.append(_s("recommend_posting", "SCRIPTED: incomplete assessment.", **bad))
                steps.append(_s("recommend_posting", "SCRIPTED: same incomplete assessment again.", **bad))
                decided = decided | {c.identity}
                continue
            if plan.get("unsupported_first") and recs == 0 and i == 0:  # SQL "met" quoting a record without SQL
                weak = {"requirement": "SQL", "required": True, "status": "met", "evidence_refs": [f"{pv}:edu-02"],
                        "support": [{"ref": f"{pv}:edu-02", "passage": "Data Visualization with Tableau (non-credit online course)"}],
                        "explanation": "SCRIPTED: a data course, cited as SQL.", "posting_alternative": None}
                bad = dict(posting_id=c.identity, requirements=[met[0], weak], unresolved_gaps=[], material_gap="",
                           fit_reason=f"SCRIPTED: unsupported SQL claim for {c.title}.", fit_strength="moderate")
                steps.append(_s("recommend_posting", "SCRIPTED: SQL support not shown.", **bad))
                steps.append(_s("recommend_posting", "SCRIPTED: the same claim after the reminder.", **bad))
                decided = decided | {c.identity}
                continue
            if plan.get("cut_off_at") == i and i % plan["recommend_every"] == 0 and recs < target:
                # the observed live condition (2026-12-01): the response carrying this assessment stops at the output
                # cap, so its recommend_posting call is partial; "cut_off_twice" repeats it and the search stops
                cut = dict(_s("recommend_posting", "SCRIPTED: cut off at the output cap.", posting_id=c.identity,
                              requirements=met, unresolved_gaps=[], fit_reason="SCRIPTED: cut off mid-assessment",
                              material_gap="", fit_strength="moderate"),
                           status="incomplete", incomplete_reason="max_output_tokens",
                           usage={"input_tokens": 20000, "output_tokens": 4000})
                steps.extend([cut] * (2 if plan.get("cut_off_twice") else 1))
                if plan.get("cut_off_twice"):
                    return [{"agent": "scout", **s} for s in steps]
            if i % plan["recommend_every"] == 0 and recs < target:
                recs += 1
                steps.append(_s("recommend_posting", "SCRIPTED: hard requirements met.", posting_id=c.identity,
                                requirements=met, unresolved_gaps=[], fit_reason=f"SQL operations reporting (job-01) fits {c.title}.",
                                material_gap="", fit_strength="moderate"))
                if recs >= target:
                    return [{"agent": "scout", **s} for s in steps]
            else:
                steps.append(_s("skip_posting", "SCRIPTED: not a fit.", posting_id=c.identity,
                                requirements=[dict(m, status="not_established", evidence_refs=[]) for m in met],
                                reason="SCRIPTED: minimum qualification not established"))
            decided = decided | {c.identity}
    if undecided is not None:
        steps.append(_s("read_posting", "SCRIPTED: read it, decide later.", posting_id=undecided.identity))
    steps.append(_s("finish_search", "SCRIPTED: stopping here.", summary="SCRIPTED.", reason=plan["finish"]))
    if plan["finish"] == "other":  # an early "other" finish gets one reminder; the scripted Scout repeats its choice
        steps.append(_s("finish_search", "SCRIPTED: still stopping here.", summary="SCRIPTED.", reason="other"))
    return [{"agent": "scout", **s} for s in steps]


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    import os
    if os.environ.get("AIAPPLY_FIXTURE_PLAN"):  # browser verification: e.g. {"batches": 1, "recommend_every": 2, ...}
        PLAN.update(json.loads(os.environ["AIAPPLY_FIXTURE_PLAN"]))
    pid = context["profile_id"]
    focus = context.get("focus") or {}
    pv = get_candidate(pid).profile.version
    target = focus.get("target") or 10
    from aiapply.scout.support import with_support
    p = ScriptedProvider(with_support(get_candidate(pid).profile,
                                      pool_script(context["pool"], pv, set(focus.get("decided", ())), PLAN, target)))
    CALLS.append({"phase": phase, "provider": p})
    p.discovery_mode = "detailed"  # these plans script the detailed (pre-2026-12-01) discovery tools
    return p


def batch_employers(trace: dict[str, Any]) -> list[list[str]]:
    return [json.loads(json.dumps(b["employers"])) for b in trace["outcome"].get("batches", [])]
