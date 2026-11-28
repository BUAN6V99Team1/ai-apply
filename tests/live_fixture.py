"""Offline doubles for the live workspace (tests and browser verification only; never used by default).

* ``sources(employers)``: two FICTIONAL fixture job boards served by ``FixtureHttpClient`` (Greenhouse and
  Lever response shapes): 30 postings, 3 clearly outside the U.S., 2 with unknown location eligibility.
* ``provider(phase, context)``: a ``ScriptedProvider`` whose Scout plan reads and assesses 27 postings
  (23 recommended, 1 question, 3 skipped), and whose Preparer plan drafts from the profile's own evidence.

Enable for a server with:
    AIAPPLY_PROVIDER_FACTORY=tests.live_fixture:provider AIAPPLY_SOURCES_FACTORY=tests.live_fixture:sources
The app then labels every run TEST DOUBLE. Set ``AIAPPLY_FIXTURE_JUDGE=blocked`` to make every judge review
blocking (to exercise the three-review limit and Needs attention), ``invalid`` for malformed reviews, or ``revise``
for one blocking review followed by a scripted revision of the résumé summary and a clear recheck.
"""

from __future__ import annotations

import json
import os
from typing import Any

from aiapply.candidates import get_candidate
from aiapply.samples import JUDGE_CLEAR, PLANS, _s, resume_content
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry

NORTH = {"employer": "Northbeam Supply (fixture)", "provider": "greenhouse", "board": "fixture-north", "mode": "fixture",
         "relevance": "Fictional fixture board", "ownership_evidence": "Fictional fixture; not a real employer."}
SOUTH = {"employer": "Southgate Freight (fixture)", "provider": "lever", "board": "fixture-south", "mode": "fixture",
         "relevance": "Fictional fixture board", "ownership_evidence": "Fictional fixture; not a real employer."}
EMPLOYERS = [NORTH["employer"], SOUTH["employer"]]

TITLES = ["Operations Analyst", "Inventory Analyst", "Fulfillment Reporting Analyst", "Warehouse Data Analyst",
          "Labor Planning Analyst", "Supply Chain Analyst", "Distribution Operations Analyst", "Slotting Analyst",
          "Logistics Reporting Analyst", "Network Planning Analyst", "Capacity Planning Analyst",
          "Business Operations Analyst", "Operations Excellence Analyst", "Inventory Control Analyst"]
NORTH_POSTINGS = [(str(1001 + i), f"{TITLES[i]} {'I' if i % 2 else 'II'}", city)
                  for i, city in enumerate(["Columbus, OH", "Obetz, OH", "Chicago, IL", "Dallas, TX", "Atlanta, GA",
                                            "Remote - US", "Indianapolis, IN", "Memphis, TN", "Reno, NV", "Denver, CO",
                                            "Phoenix, AZ", "Remote - United States", "Louisville, KY", "Columbus, Ohio"])]
NORTH_POSTINGS += [("1015", "Tableau Reporting Analyst", "Columbus, OH"), ("1016", "Operations Analyst (UK)", "London, UK"),
                   ("1017", "Operations Analyst (Canada)", "Toronto, Canada"), ("1018", "Operations Analyst, Remote", "Remote")]
SOUTH_POSTINGS = [(f"s-{i:02d}", t, loc) for i, (t, loc) in enumerate([
    ("Freight Operations Analyst", "Remote - US"), ("Yard Operations Analyst", "Savannah, GA"),
    ("Carrier Performance Analyst", "Chicago, IL"), ("Linehaul Planning Analyst", "Dallas, TX"),
    ("Cross-Dock Operations Analyst", "Allentown, PA"), ("Transportation Analyst", "Remote - US"),
    ("Operations Reporting Analyst", "Columbus, OH"), ("Dock Scheduling Analyst", "Kansas City, MO"),
    ("Senior Data Engineer", "Austin, TX"), ("Senior SAS Programmer", "Raleigh, NC"),
    ("Pricing Analyst", "Remote"), ("Operations Analyst (Germany)", "Berlin, Germany")], start=1)]


def description(title: str, employer: str, special: str = "") -> str:
    return (f"{employer} is hiring a {title} for its distribution network (FICTIONAL fixture posting for offline "
            "verification; not a real job).\n\nWhat you will do:\n- Build weekly throughput and labor-planning reports "
            "from WMS extracts using SQL.\n- Maintain Power BI dashboards for site leadership.\n- Investigate inventory "
            "variances with the inventory control team.\n\nRequirements:\n- Bachelor's degree in a quantitative field.\n"
            "- 2+ years of operations or supply-chain analytics.\n- Strong SQL and Excel.\n" + special +
            "\nPreferred:\n- Lean Six Sigma Green Belt.\n\nLocation and pay: see the listing.")


def routes() -> dict[str, Any]:
    r: dict[str, Any] = {}
    gh = "https://boards-api.greenhouse.io/v1/boards/fixture-north/jobs"
    r[gh] = {"status": 200, "json": {"jobs": [
        {"id": int(pid), "title": t, "location": {"name": loc}, "updated_at": "2026-11-20T12:00:00Z",
         "absolute_url": f"https://job-boards.greenhouse.io/fixture-north/jobs/{pid}"} for pid, t, loc in NORTH_POSTINGS]}}
    for pid, t, loc in NORTH_POSTINGS:
        special = "- Tableau Desktop Specialist certification required.\n" if pid == "1015" else ""
        r[f"{gh}/{pid}"] = {"status": 200, "json": {"id": int(pid), "title": t, "location": {"name": loc},
                                                    "content": description(t, NORTH["employer"], special)}}
        r[f"https://job-boards.greenhouse.io/fixture-north/jobs/{pid}"] = {"status": 200, "text": "<html>apply</html>"}
    lv = "https://api.lever.co/v0/postings/fixture-south"
    items = []
    for pid, t, loc in SOUTH_POSTINGS:
        special = {"s-09": "- 6+ years building Spark pipelines in production.\n",
                   "s-10": "- 5+ years of clinical SAS programming (SDTM/ADaM).\n"}.get(pid, "")
        items.append({"id": pid, "text": t, "categories": {"location": loc, "commitment": "Full-time"},
                      "workplaceType": "remote" if loc.startswith("Remote") else "onsite",
                      "descriptionPlain": description(t, SOUTH["employer"], special),
                      "hostedUrl": f"https://jobs.lever.co/fixture-south/{pid}",
                      "applyUrl": f"https://jobs.lever.co/fixture-south/{pid}/apply"})
        r[f"{lv}/{pid}"] = {"status": 200, "json": {"id": pid, "text": t}}
        r[f"https://jobs.lever.co/fixture-south/{pid}/apply"] = {"status": 200, "text": "<html>apply</html>"}
    r[f"{lv}?mode=json"] = {"status": 200, "json": items}
    return r


def sources(employers: list[str]):
    client = FixtureHttpClient(routes())
    return SourceRegistry([NORTH, SOUTH], live_client=None, fixture=client), client


RECOMMEND_NORTH = [p[0] for p in NORTH_POSTINGS[:14]] + ["1018"]
RECOMMEND_SOUTH = [p[0] for p in SOUTH_POSTINGS[:8]]
SKIP_SOUTH = ["s-09", "s-10", "s-11"]


def ident(board: str, pid: str) -> str:
    return f"{'greenhouse' if board == 'fixture-north' else 'lever'}:{board}:{pid}"


def _req(pv: str, text: str, required: bool, status: str, refs: list[str]) -> dict[str, Any]:
    return {"requirement": text, "required": required, "status": status, "evidence_refs": [f"{pv}:{r}" for r in refs]}


def discovery_script(profile_version: str, focus: dict | None = None) -> list[dict[str, Any]]:
    pv = profile_version
    met = [_req(pv, "Bachelor's degree in a quantitative field", True, "met", ["edu-01"]),
           _req(pv, "2+ years of operations or supply-chain analytics", True, "met", ["job-01"]),
           _req(pv, "Strong SQL and Excel", True, "met", ["job-01"]),
           _req(pv, "Lean Six Sigma Green Belt", False, "not_established", [])]
    steps: list[dict[str, Any]] = []
    if focus:  # resumed after an answer: reassess the one posting
        board = "fixture-north" if focus["posting_id"].startswith("greenhouse") else "fixture-south"
        emp = NORTH["employer"] if board == "fixture-north" else SOUTH["employer"]
        steps += [_s("search_postings", "SCRIPTED: load the board again.", employer=emp, keywords=""),
                  _s("check_history", "SCRIPTED: read the saved question and answer.", posting_id=focus["posting_id"]),
                  _s("read_posting", "SCRIPTED: read it again.", posting_id=focus["posting_id"]),
                  _s("recommend_posting", "SCRIPTED: the candidate's answer resolves the certification question.",
                     posting_id=focus["posting_id"],
                     requirements=met + [{"requirement": "Tableau Desktop Specialist certification required",
                                          "required": True, "status": "candidate_confirmed",
                                          "evidence_refs": list(focus.get("memory_ids") or [])}],
                     unresolved_gaps=[],
                     fit_reason="Builds weekly SQL labor-planning reports (job-01); the candidate says they hold the "
                                "certification (candidate-provided).", material_gap="", fit_strength="moderate"),
                  _s("finish_search", "SCRIPTED: reassessed the paused job.", summary="SCRIPTED reassessment.")]
        return [{"agent": "scout", **s} for s in steps]
    steps += [_s("list_employers", "SCRIPTED: see the configured boards."),
              _s("get_candidate_evidence", "SCRIPTED: read the evidence first.", evidence_ids=[])]
    for board, emp, postings in (("fixture-north", NORTH["employer"], NORTH_POSTINGS),
                                 ("fixture-south", SOUTH["employer"], SOUTH_POSTINGS)):
        steps.append(_s("search_postings", f"SCRIPTED: search {emp}.", employer=emp, keywords=""))
        for i, (pid, title, loc) in enumerate(postings):
            ident_ = ident(board, pid)
            if pid in ("1016", "1017", "s-12"):
                continue  # excluded outside the U.S. by the search itself; never listed to the Scout
            steps.append(_s("read_posting", "SCRIPTED: read it.", posting_id=ident_))
            if pid in RECOMMEND_NORTH + RECOMMEND_SOUTH:
                strength = ("strong", "moderate", "partial")[i % 3]
                steps.append(_s("recommend_posting", "SCRIPTED: cited evidence covers the hard requirements.",
                                posting_id=ident_, requirements=met, unresolved_gaps=["Lean Six Sigma Green Belt"],
                                fit_reason=f"Owns weekly SQL labor-planning and throughput reporting (job-01), the core of "
                                           f"the {title} role.",
                                material_gap="The preferred Green Belt is not in the profile." if i % 2 else "",
                                fit_strength=strength))
            elif pid == "1015":
                steps.append(_s("ask_candidate", "SCRIPTED: required certification, training documented.",
                                posting_id=ident_, requirements=met, question="Have you earned the Tableau Desktop "
                                "Specialist certification? Your profile lists Tableau training only.",
                                blocking_requirement="Tableau Desktop Specialist certification"))
            else:
                steps.append(_s("skip_posting", "SCRIPTED: a minimum qualification is not established.",
                                posting_id=ident_, requirements=met[:1], reason="minimum qualification not established "
                                                                                "in the profile"))
    steps.append(_s("finish_search", "SCRIPTED: both boards assessed.", summary="SCRIPTED: 27 assessed, 23 recommended."))
    return [{"agent": "scout", **s} for s in steps]


def scripted_plan(cand, resume: dict[str, Any], letter: dict[str, Any]) -> list[dict[str, Any]]:
    """A SCRIPTED evidence plan: cited refs are included (in citation order), every other record is omitted."""
    from aiapply.preparer.tools import _refs_in
    cited = list(dict.fromkeys(_refs_in("resume", resume) + _refs_in("cover_letter", letter)))
    pv = cand.profile.version
    items = [{"evidence_ref": r, "decision": "include", "priority": min(5, 1 + i // 3),
              "reason": "SCRIPTED: cited in the drafts for this job."} for i, r in enumerate(cited)]
    items += [{"evidence_ref": f"{pv}:{x.evidence_id}", "decision": "omit", "priority": 5,
               "reason": "SCRIPTED: not used for this job."}
              for x in cand.profile.records if f"{pv}:{x.evidence_id}" not in cited]
    return items


def preparation_script(profile_id: str, posting_id: str, blocked: bool = False, invalid: bool = False,
                       revise: bool = False) -> list[dict[str, Any]]:
    cand = get_candidate(profile_id)
    pv = cand.profile.version
    base = next(iter(PLANS[profile_id]["prepare"]))
    plan = PLANS[profile_id]["prepare"][base]
    resume = resume_content(cand, base)
    letter = {"paragraphs": [{"text": t, "evidence_refs": [f"{pv}:{x}" for x in refs]} for t, refs in plan["letter"]]}
    steps = [_s("read_posting", "SCRIPTED: read the selected posting.", posting_id=posting_id),
             _s("get_candidate_evidence", "SCRIPTED: read the evidence to cite.", evidence_ids=[]),
             _s("record_evidence_plan", "SCRIPTED: record which evidence to use for this job.",
                items=scripted_plan(cand, resume, letter), change_note=""),
             {"call": "save_resume_draft", "arguments": {**resume, "why": "SCRIPTED: draft the résumé."}},
             {"call": "save_cover_letter_draft", "arguments": {**letter, "why": "SCRIPTED: draft the letter."}},
             _s("render_draft", "SCRIPTED: measure the résumé.", version="resume-v1"),
             _s("render_draft", "SCRIPTED: measure the letter.", version="cover_letter-v1")]
    out = [{"agent": "preparer", **s} for s in steps]
    if invalid:  # the judge keeps returning an advisory that cites no record (INC-012's malformed output)
        bad = json.dumps({"findings": [{"document": "resume", "version": "resume-v1", "location": "", "excerpt": "",
                                        "issue_type": "omitted_relevant_evidence", "severity": "advisory",
                                        "evidence_ref": "", "source_quote": "",
                                        "explanation": "SCRIPTED: the documents do not mention a posting requirement."}],
                          "summary": "SCRIPTED judge output: one uncited advisory."})
        for _ in range(3):
            out.append({"agent": "preparer", **_s("request_review", "SCRIPTED: ask the reviewer.",
                                                  resume_version="resume-v1", cover_letter_version="cover_letter-v1")})
            out.append({"agent": "judge", "text": bad})
        return out
    if blocked:
        excerpt = resume["summary"]["text"][:40]
        bad = json.dumps({"findings": [{"document": "resume", "version": "resume-v1", "location": "summary",
                                        "excerpt": excerpt, "issue_type": "unsupported_claim", "severity": "blocking",
                                        "evidence_ref": "", "source_quote": "",
                                        "explanation": "SCRIPTED test finding: not supported as worded."}],
                          "summary": "SCRIPTED judge output: one blocking finding."})
        for _ in range(3):
            out.append({"agent": "preparer", **_s("request_review", "SCRIPTED: ask the reviewer.",
                                                  resume_version="resume-v1", cover_letter_version="cover_letter-v1")})
            out.append({"agent": "judge", "text": bad})
        return out
    final = "resume-v1"
    if revise:  # one blocking finding on the summary's last words; the scripted Preparer rewrites them once
        words = resume["summary"]["text"].rstrip(".").split(" ")
        excerpt = " ".join(words[-2:])
        bad = json.dumps({"findings": [{"document": "resume", "version": "resume-v1", "location": "summary",
                                        "excerpt": excerpt, "issue_type": "unsupported_claim", "severity": "blocking",
                                        "evidence_ref": "", "source_quote": "",
                                        "explanation": "SCRIPTED test finding: not supported as worded."}],
                          "summary": "SCRIPTED judge output: one blocking finding."})
        revised = json.loads(json.dumps(resume))
        revised["summary"]["text"] = " ".join(words[:-2] + ["documented", "operations", "work."])
        out += [{"agent": "preparer", **_s("request_review", "SCRIPTED: ask the reviewer.",
                                           resume_version="resume-v1", cover_letter_version="cover_letter-v1")},
                {"agent": "judge", "text": bad},
                {"agent": "preparer", "call": "save_resume_draft",
                 "arguments": {**revised, "why": "SCRIPTED: rewrite the flagged summary words."}},
                {"agent": "preparer", **_s("render_draft", "SCRIPTED: measure the revision.", version="resume-v2")}]
        final = "resume-v2"
    out.append({"agent": "preparer", **_s("request_review", "SCRIPTED: ask the reviewer.",
                                          resume_version=final, cover_letter_version="cover_letter-v1")})
    out.append({"agent": "judge", "text": JUDGE_CLEAR})
    out.append({"agent": "preparer", **_s("queue_for_review", "SCRIPTED: within limits and clear.",
                                          resume_version=final, cover_letter_version="cover_letter-v1",
                                          note="SCRIPTED fixture package.")})
    compare = os.environ.get("AIAPPLY_FIXTURE_COMPARE", "A")
    if compare != "none":  # the one blinded comparison request after a queued package
        out.append({"agent": "comparison", "text": comparison_text(compare)})
    return out


def comparison_text(outcome: str) -> str:
    """SCRIPTED comparison output: "A" | "B" | "tie" | "neither" | "invalid". Which approach A is depends on the
    recorded blind order (tests fix it with AIAPPLY_COMPARISON_SEED)."""
    if outcome == "invalid":
        return json.dumps({"preference": "A"})
    ok = {"factually_acceptable": True, "unsupported_claims": [],
          "scores": {c: 4 for c in ("factual_support", "evidence_coverage", "unsupported_or_exaggerated",
                                    "job_specific_usefulness", "clarity_and_limits")}}
    bad = {**ok, "factually_acceptable": False}
    sides = {"A": (ok, ok), "B": (ok, ok), "tie": (ok, ok), "neither": (bad, bad)}[outcome]
    pref = {"A": "A", "B": "B", "tie": "tie", "neither": "neither_acceptable"}[outcome]
    return json.dumps({"A": sides[0], "B": sides[1], "preference": pref,
                       "reasons": [f"SCRIPTED comparison: {pref}."]})


CALLS: list[dict[str, Any]] = []  # every provider built, for tests that count requests


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    pid = context["profile_id"]
    if phase == "discovery":
        p = ScriptedProvider(discovery_script(get_candidate(pid).profile.version, context.get("focus")))
    elif os.environ.get("AIAPPLY_FIXTURE_PREP") in ("return", "return_after_drafts"):
        # The Preparer returns the job (optionally after saving and rendering drafts); the Scout re-checks it.
        posting = context["posting_id"]
        drafts = preparation_script(pid, posting)[:7] if os.environ["AIAPPLY_FIXTURE_PREP"] == "return_after_drafts" else []
        p = ScriptedProvider(drafts + [
            {"agent": "preparer", **_s("read_posting", "SCRIPTED: read it.", posting_id=posting)},
            {"agent": "preparer", **_s("return_to_scout", "SCRIPTED: return it.", reason="SCRIPTED return",
                                       gap_requirement="SCRIPTED gap", evidence_refs=[])},
            {"agent": "scout", **_s("check_history", "SCRIPTED: look at the returned job.", posting_id=posting)},
            {"agent": "scout", **_s("read_posting", "SCRIPTED: re-read the returned posting.", posting_id=posting)},
            {"agent": "scout", **_s("finish_search", "SCRIPTED: done.", summary="SCRIPTED", reason="other")}])
    else:
        p = ScriptedProvider(preparation_script(pid, context["posting_id"],
                                                blocked=os.environ.get("AIAPPLY_FIXTURE_JUDGE") == "blocked",
                                                invalid=os.environ.get("AIAPPLY_FIXTURE_JUDGE") == "invalid",
                                                revise=os.environ.get("AIAPPLY_FIXTURE_JUDGE") == "revise"))
    CALLS.append({"phase": phase, "provider": p, **{k: v for k, v in context.items() if k != "focus"}})
    return p
