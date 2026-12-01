"""SCRIPTED fixture for rechecking answered jobs through the real account path (offline; no key, no network).

A fictional board with two similar titles (different IDs and requirements), a data-science job and an unrelated job,
shaped after the jobs of the 2026-11-29 live Samwise run. The answers used by the tests are synthetic and differ from
the real ones. Every model output here is written by a test author: these tests show what the software does with
those outputs (what is opened, refused, saved and displayed), never how a real model would decide.

Use with AIAPPLY_PROVIDER_FACTORY=tests.recheck_fixture:provider and AIAPPLY_SOURCES_FACTORY=tests.recheck_fixture:sources.
AIAPPLY_RECHECK_PLAN is a JSON object mapping a posting number ("3001") to a scripted plan name.
"""

from __future__ import annotations

import json
import os
from typing import Any

from aiapply.additional_evidence import make_ref
from aiapply.candidates import get_candidate
from aiapply.samples import _s
from aiapply.scout.provider import ScriptedProvider
from aiapply.scout.support import with_support
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry

BOARD = {"employer": "Larkmoor Works (fixture)", "provider": "greenhouse", "board": "fixture-larkmoor-works",
         "mode": "fixture", "relevance": "Fictional fixture board", "ownership_evidence": "Fictional fixture; not a real employer."}
EMPLOYERS = [BOARD["employer"]]
GH = "https://boards-api.greenhouse.io/v1/boards/fixture-larkmoor-works/jobs"

R_DEGREE = "Bachelor's degree in engineering"
R_ASSEMBLY = ("3+ years of experience in a high-rate manufacturing environment where complex mechanical and/or "
              "electrical assemblies are built")
R_LAYOUT = "Experience laying out material flow for a production line"
R_QDEG = "Bachelor's or Master's degree in a quantitative field"
R_PY = "3+ years of professional work experience using SQL, R, and/or Python to analyze data"
R_MRP = "5+ years of production planning in an MRP system"
POSTINGS = {
    "3001": ("Process Engineer, Supply Chain Material Flow", [R_DEGREE, R_ASSEMBLY]),
    "3002": ("Industrial Engineer, Supply Chain Material Flow", [R_DEGREE, R_LAYOUT]),
    "3003": ("Data Scientist, Member Modeling", [R_QDEG, R_PY]),
    "3004": ("Production Planner", [R_MRP]),
}
Q_ASSEMBLY = ("Did your work include 3+ years in a high-rate manufacturing environment where complex mechanical or "
              "electrical assemblies were built?")
Q_PY = "Do you have 3+ years of professional work experience using SQL, R, or Python to analyze data?"


def ident(num: str) -> str:
    return f"greenhouse:fixture-larkmoor-works:{num}"


def description(title: str, reqs: list[str]) -> str:
    return (f"{BOARD['employer']} is hiring a {title} (FICTIONAL fixture posting for offline verification; not a real "
            "job).\n\nWhat you will do:\n- Improve how material moves through the plant.\n\nRequirements:\n"
            + "".join(f"- {r}\n" for r in reqs) + "\nLocation: Austin, TX.")


def routes() -> dict[str, Any]:
    r: dict[str, Any] = {GH: {"status": 200, "json": {"jobs": [
        {"id": int(n), "title": t, "location": {"name": "Austin, TX"}, "updated_at": "2026-11-20T12:00:00Z",
         "absolute_url": f"https://job-boards.greenhouse.io/fixture-larkmoor-works/jobs/{n}"} for n, (t, _q) in POSTINGS.items()]}}}
    for n, (t, reqs) in POSTINGS.items():
        r[f"{GH}/{n}"] = {"status": 200, "json": {"id": int(n), "title": t, "location": {"name": "Austin, TX"},
                                                  "content": description(t, reqs)}}
        r[f"https://job-boards.greenhouse.io/fixture-larkmoor-works/jobs/{n}"] = {"status": 200, "text": "<html>apply</html>"}
    return r


def sources(employers: list[str]):
    client = FixtureHttpClient(routes())
    return SourceRegistry([BOARD], live_client=None, fixture=client), client


def _req(pv: str, text: str, status: str, refs: list[str], required: bool = True) -> dict[str, Any]:
    return {"requirement": text, "required": required, "status": status,
            "evidence_refs": [r if r.startswith(("ae:", "mem-")) else f"{pv}:{r}" for r in refs]}


def discovery_script(pv: str) -> list[dict[str, Any]]:
    """The first search: two questions (one per answered job), one skip, then finish."""
    return [
        {"agent": "scout", **_s("next_candidates", "SCRIPTED: first batch.")},
        {"agent": "scout", **_s("get_candidate_evidence", "SCRIPTED: the profile.", evidence_ids=[])},
        {"agent": "scout", **_s("read_posting", "SCRIPTED: read it.", posting_id=ident("3001"))},
        {"agent": "scout", **_s("ask_candidate", "SCRIPTED: ambiguous.", posting_id=ident("3001"), question=Q_ASSEMBLY,
                                blocking_requirement=R_ASSEMBLY,
                                requirements=[_req(pv, R_DEGREE, "met", ["edu-03"]),
                                              _req(pv, R_ASSEMBLY, "not_established", [])])},
        {"agent": "scout", **_s("read_posting", "SCRIPTED: read it.", posting_id=ident("3003"))},
        {"agent": "scout", **_s("ask_candidate", "SCRIPTED: ambiguous.", posting_id=ident("3003"), question=Q_PY,
                                blocking_requirement=R_PY,
                                requirements=[_req(pv, R_QDEG, "met", ["edu-01"]), _req(pv, R_PY, "not_established", [])])},
        {"agent": "scout", **_s("read_posting", "SCRIPTED: read it.", posting_id=ident("3004"))},
        {"agent": "scout", **_s("skip_posting", "SCRIPTED: clear mismatch.", posting_id=ident("3004"),
                                reason="SCRIPTED: MRP planning experience is not documented.",
                                requirements=[_req(pv, R_MRP, "not_established", [])])},
        {"agent": "scout", **_s("finish_search", "SCRIPTED: done.", summary="SCRIPTED search.", reason="other")},
    ]


def recheck_script(plan: str, pv: str, num: str, ae: str) -> list[dict[str, Any]]:
    pid = ident(num)
    skip_no = lambda target: {"agent": "scout", **_s(  # noqa: E731 - the live run's skip, citing the answer
        "skip_posting", "SCRIPTED: the answer rules the requirement out.", posting_id=target,
        reason="SCRIPTED: the candidate's answer rules out the assembly-environment requirement.",
        requirements=[_req(pv, R_DEGREE, "met", ["edu-03"]), _req(pv, R_ASSEMBLY, "contradicted", [ae])])}
    evidence = {"agent": "scout", **_s("get_candidate_evidence", "SCRIPTED: refs for the decision.", evidence_ids=[])}
    if plan == "shortest_skip":  # 2 requests: the posting and answer arrive with the recheck
        return [evidence, skip_no(pid)]
    if plan == "wrong_posting_then_right":  # replay of the Anduril run: a similar posting read and decided first
        return [{"agent": "scout", **_s("check_history", "SCRIPTED: the saved answer.", posting_id=pid)}, evidence,
                {"agent": "scout", **_s("search_postings", "SCRIPTED: find it.", employer=BOARD["employer"],
                                        keywords="Supply Chain Material Flow")},
                {"agent": "scout", **_s("read_posting", "SCRIPTED: the similar title.", posting_id=ident("3002"))},
                skip_no(ident("3002")), skip_no(pid)]
    if plan == "repeat_identical":  # the same refused action twice: stopped after the second
        bad = {"agent": "scout", **_s("skip_posting", "SCRIPTED: unknown ref.", posting_id=pid, reason="SCRIPTED.",
                                      requirements=[_req(pv, R_ASSEMBLY, "contradicted", ["ae:mem-ffffffffff@v1"])])}
        return [evidence, bad, dict(bad), dict(bad)]
    if plan == "oscar_long_quote_then_fixed":  # replay of the Oscar run: a 335-character quote, then a short one
        prof = get_candidate("samwise-gamgee").profile
        long_text = prof.get("skill-03").text
        reqs_long = [{**_req(pv, R_QDEG, "met", ["edu-01"]),
                      "support": [{"ref": f"{pv}:edu-01", "passage": "M.S. in Business Analytics and Artificial Intelligence"}],
                      "explanation": "The degree is in a quantitative field."},
                     {**_req(pv, R_PY, "met", ["skill-03"]),
                      "support": [{"ref": f"{pv}:skill-03", "passage": long_text}],
                      "explanation": "SCRIPTED: the whole skills line."}]
        reqs_ok = [reqs_long[0], _req(pv, R_PY, "candidate_confirmed", [ae])]
        rec = lambda reqs: {"agent": "scout", **_s(  # noqa: E731
            "recommend_posting", "SCRIPTED: recommend.", posting_id=pid, requirements=reqs, unresolved_gaps=[],
            fit_reason="SCRIPTED: degree and confirmed professional analysis experience.", material_gap="",
            fit_strength="moderate")}
        return [evidence, rec(reqs_long), rec(reqs_ok)]
    raise KeyError(plan)


CALLS: list[dict[str, Any]] = []


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    pid = context["profile_id"]
    pv = context.get("profile_version") or get_candidate(pid).profile.version
    focus = context.get("focus") or {}
    if phase == "discovery" and focus.get("posting_id") and not focus.get("continuation"):
        num = focus["posting_id"].rsplit(":", 1)[1]
        plan = json.loads(os.environ.get("AIAPPLY_RECHECK_PLAN", "{}")).get(num, "shortest_skip")
        cid = focus["memory_ids"][0]
        p = ScriptedProvider(recheck_script(plan, pv, num, make_ref(cid, 1)))
    elif phase == "discovery":
        p = ScriptedProvider(with_support(get_candidate(pid).profile, discovery_script(pv)))
    else:
        raise AssertionError("preparation is not part of this fixture")
    CALLS.append({"phase": phase, "provider": p, "focus_posting": focus.get("posting_id")})
    p.discovery_mode = "detailed"  # these plans script the detailed (pre-2026-12-01) discovery tools
    return p
