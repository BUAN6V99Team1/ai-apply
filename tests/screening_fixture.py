"""Offline doubles for staged discovery screening (discovery-screening-2026-11-29; tests only).

Three FICTIONAL boards for the Samwise demonstration profile: relevant titles across his occupations (business
systems, data analysis, quality, production, IT) and unrelated ones (software engineering, sales, recruiting). Posting
texts come in three shapes: ELIGIBLE (requirements the profile shows), GAP (a named mandatory system the profile
never mentions), and ALTERNATIVE (a degree "or equivalent practical experience").

``provider`` writes a SCRIPTED Scout plan from the actual pool it is given (a test author's script, never a model
decision): screen whole batches with screen_listings (next_batch chained), read the investigate rows four at a time
with read_postings, record screening verdicts with screen_postings (clear gaps quoted from each posting), then the
full assessment (recommend_posting with support) for finalists, then finish_search. ``PLAN`` adjusts it."""

from __future__ import annotations

import copy

from typing import Any

from aiapply.candidates import get_candidate
from aiapply.samples import _s
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry

BOARDS = [
    {"employer": "Northfield Bottling (fixture)", "provider": "greenhouse", "board": "fixture-northfield", "mode": "fixture"},
    {"employer": "Granite Analytics (fixture)", "provider": "greenhouse", "board": "fixture-granite", "mode": "fixture"},
    {"employer": "Harbor Systems (fixture)", "provider": "lever", "board": "fixture-harbor", "mode": "fixture"},
]
RELEVANT = ["Business Systems Analyst", "Data Analyst", "Quality Engineer", "Production Engineer",
            "IT Systems Administrator", "Operations Analyst", "Process Engineer", "Data Scientist"]
UNRELATED = ["Software Engineer, Backend", "Account Executive", "Technical Recruiter", "Staff Software Engineer",
             "Production Engineer, Site Reliability (Software)"]  # passes the title rules; a model sets it aside
GH = "https://boards-api.greenhouse.io/v1/boards"
PLAN: dict[str, Any] = {"investigate_max": 8, "recommend": True, "finish": "no_relevant_candidates_remain"}
CALLS: list[dict[str, Any]] = []
ELIGIBLE_REQ = ["Experience using Python and SQL to analyze data.", "Bachelor's degree in engineering or a related field."]
GAP_REQ = "3+ years administering SAP S/4HANA production planning modules"


def shape(i: int) -> str:
    return ("eligible", "gap", "alternative")[i % 3]


def text(title: str, i: int) -> str:
    s = shape(i)
    if s == "eligible":
        req = "".join(f"- {r}\n" for r in ELIGIBLE_REQ)
    elif s == "gap":
        req = f"- {GAP_REQ}\n- Strong communication skills\n"
    else:
        req = "- Bachelor's degree in Industrial Engineering or equivalent practical experience\n- Experience using Python and SQL to analyze data.\n"
    return (f"FICTIONAL fixture posting: {title}.\n\nWhat you'll do:\n- Own the MES rollout across three plants\n\n"
            f"Requirements:\n{req}\nPreferred qualifications:\n- Six Sigma Green Belt\n")


def listings() -> dict[str, list[tuple[str, str, str]]]:
    """board -> [(posting id, title, location)]: 60 listings, 2 outside the U.S."""
    out: dict[str, list[tuple[str, str, str]]] = {}
    n = 0
    for b in BOARDS:
        rows = []
        for k in range(20):
            title = (RELEVANT + UNRELATED)[(n + k) % 13]
            loc = "Toronto, Canada" if k == 19 and b["provider"] == "greenhouse" else "Dallas, TX"
            pid = f"{b['board'][8:]}-{k:02d}" if b["provider"] == "lever" else str(5000 + n + k)
            rows.append((pid, title, loc))
        out[b["board"]] = rows
        n += 20
    return out


def routes() -> dict[str, Any]:
    r: dict[str, Any] = {}
    for b in BOARDS:
        rows = listings()[b["board"]]
        if b["provider"] == "greenhouse":
            jobs = []
            for i, (pid, title, loc) in enumerate(rows):
                jobs.append({"id": int(pid), "title": title, "location": {"name": loc},
                             "absolute_url": f"https://job-boards.greenhouse.io/{b['board']}/jobs/{pid}"})
                r[f"{GH}/{b['board']}/jobs/{pid}"] = {"status": 200, "json": {"id": int(pid), "title": title,
                                                                             "content": text(title, i)}}
            r[f"{GH}/{b['board']}/jobs"] = {"status": 200, "json": {"jobs": jobs}}
        else:
            items = []
            for i, (pid, title, loc) in enumerate(rows):
                items.append({"id": pid, "text": title, "categories": {"location": loc}, "descriptionPlain": text(title, i),
                              "hostedUrl": f"https://jobs.lever.co/{b['board']}/{pid}",
                              "applyUrl": f"https://jobs.lever.co/{b['board']}/{pid}/apply"})
            r[f"https://api.lever.co/v0/postings/{b['board']}?mode=json"] = {"status": 200, "json": items}
    return r


def shape_of(identity: str) -> str:
    board, pid = identity.split(":")[1], identity.split(":")[2]
    for i, (p, _, _) in enumerate(listings()[board]):
        if p == pid:
            return shape(i)
    raise KeyError(identity)


def sources(employers: list[str]):
    client = FixtureHttpClient(routes())
    return SourceRegistry(BOARDS, live_client=None, fixture=client), client


def plan_for(pool: Any, pv: str, plan: dict[str, Any]) -> list[dict[str, Any]]:
    from aiapply.sources.pool import SCREEN_BATCH_SIZE, SCREEN_PER_EMPLOYER
    sim = copy.deepcopy(pool)
    steps = [_s("get_candidate_evidence", "SCRIPTED: read the evidence.", evidence_ids=[]),
             _s("next_candidates", "SCRIPTED: first batch.")]
    batches = []
    while True:
        b = sim.next_batch(size=SCREEN_BATCH_SIZE, per_employer=SCREEN_PER_EMPLOYER)
        if not b:
            break
        batches.append([g[0] for g in sim.last_rows()])
    investigate: list[str] = []
    for n, rows in enumerate(batches):
        verdicts = []
        for c in rows:
            if any(u.lower() in c.title.lower() for u in ("software", "account", "recruiter")):
                verdicts.append({"posting_id": c.identity, "verdict": "clearly_outside_scope", "basis": "specialty_not_in_record",
                                 "reason": "software engineering specialty not in the record"})
            elif len(investigate) < plan["investigate_max"]:
                investigate.append(c.identity)
                verdicts.append({"posting_id": c.identity, "verdict": "investigate_first", "basis": None, "reason": ""})
            else:
                verdicts.append({"posting_id": c.identity, "verdict": "potentially_relevant", "basis": None, "reason": ""})
        steps.append(_s("screen_listings", "SCRIPTED: screen this batch.", verdicts=verdicts,
                        next_batch=n + 1 < len(batches)))
    finalists = []
    for k in range(0, len(investigate), 4):
        group = investigate[k:k + 4]
        steps.append(_s("read_postings", "SCRIPTED: read four.", posting_ids=group))
        decisions = []
        for pid in group:
            sh = shape_of(pid)
            if sh == "gap":
                decisions.append({"posting_id": pid, "verdict": "clear_gap", "requirement_quote": GAP_REQ,
                                  "evidence_status": "not_established", "evidence_refs": [],
                                  "reason": "SAP S/4HANA administration is not documented."})
            else:
                finalists.append(pid)
                decisions.append({"posting_id": pid, "verdict": "finalist", "requirement_quote": None,
                                  "evidence_status": None, "evidence_refs": [], "reason": "worth the full check"})
        steps.append(_s("screen_postings", "SCRIPTED: screen what was read.", decisions=decisions))
    if plan.get("recommend"):
        for pid in finalists:
            reqs = [{"requirement": ELIGIBLE_REQ[0], "required": True, "status": "met", "evidence_refs": [f"{pv}:job-01"]}]
            if shape_of(pid) == "eligible":
                reqs.append({"requirement": ELIGIBLE_REQ[1], "required": True, "status": "met",
                             "evidence_refs": [f"{pv}:edu-03"]})
            else:
                reqs.append({"requirement": "Bachelor's degree in Industrial Engineering or equivalent practical "
                             "experience", "required": True, "status": "met", "evidence_refs": [f"{pv}:edu-03"]})
            reqs.append({"requirement": "Six Sigma Green Belt", "required": False, "status": "not_established",
                         "evidence_refs": []})
            steps.append(_s("recommend_posting", "SCRIPTED: full assessment of a finalist.", posting_id=pid,
                            requirements=reqs, unresolved_gaps=[], material_gap="", fit_strength="moderate",
                            fit_reason="Python and SQL data analysis (job-01) fits this role."))
    steps.append(_s("finish_search", "SCRIPTED: done.", summary="SCRIPTED.", reason=plan["finish"]))
    return [{"agent": "scout", **s} for s in steps]


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    from aiapply.scout.support import with_support
    pid = context["profile_id"]
    prof = get_candidate(pid).profile
    p = ScriptedProvider(with_support(prof, plan_for(context["pool"], prof.version, PLAN)))
    CALLS.append({"phase": phase, "provider": p, "pool": context["pool"]})
    p.discovery_mode = "detailed"  # these plans script the detailed (pre-2026-12-01) discovery tools
    return p
