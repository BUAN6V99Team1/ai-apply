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
           _req(pv, "Strong SQL and Excel", True, "met", ["job-01", "job-02"]),  # job-02 shows Excel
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
                import os
                reqs = met
                if os.environ.get("AIAPPLY_FIXTURE_STRETCH") and strength == "partial":  # fit-2026-11-30 checks
                    strength = "stretch"
                    reqs = met + [_req(pv, "Experience with Kinaxis (required)", True, "not_established", [])]
                steps.append(_s("recommend_posting", "SCRIPTED: cited evidence covers the hard requirements.",
                                posting_id=ident_, requirements=reqs, unresolved_gaps=["Lean Six Sigma Green Belt"],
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
        out.append(comparison_step(compare))
    return out


def comparison_text(outcome: str, request: dict | None = None) -> str:
    """SCRIPTED comparison output (rubric compare-2026-11-29, one verdict per document). ``outcome`` is one value for
    both documents ("A" | "B" | "tie" | "neither" | "invalid") or "<résumé>/<letter>", e.g. "A/tie". Which approach A
    is depends on the recorded blind order (tests fix it with AIAPPLY_COMPARISON_SEED). Examples quote the first
    passage of each side's real document from the request, so the excerpt check runs on real text."""
    from aiapply.comparison import CRITERIA
    if outcome == "invalid":
        return json.dumps({"resume": {"preference": "A"}})
    if outcome == "no_examples":  # live 2026-12-01 (prep-20261201T171854Z-a40b1b): verdicts and reasons, empty examples
        full = json.loads(comparison_text("B", request))
        for doc in full:
            full[doc]["examples"] = []
        return json.dumps(full)
    if outcome in ("quoted", "wrong_side", "invented"):
        # live 2026-12-02 (Samwise / Waymo, retry): exact excerpts wrapped in literal quotation marks ("quoted"); an
        # excerpt from the other side's document ("wrong_side"); text in neither document ("invented")
        full = json.loads(comparison_text("B", request))
        pairs = json.loads(request["input"][0]["content"])["pairs"]
        for doc in full:
            for e in full[doc]["examples"]:
                if outcome == "quoted":
                    e["excerpt"] = '"' + e["excerpt"] + '"'
                elif outcome == "wrong_side":
                    e["excerpt"] = pairs["A"][doc][0]["text"][:40]
                else:
                    e["excerpt"] = "Invented sentence that neither document contains"
        return json.dumps(full)
    per = outcome.split("/") if "/" in outcome else [outcome, outcome]
    first = {"A": "", "B": ""}
    pairs = json.loads(request["input"][0]["content"])["pairs"] if request else {}
    out = {}
    for doc, o in zip(("resume", "cover_letter"), per):
        for side in ("A", "B"):
            first[side] = (pairs.get(side, {}).get(doc) or [{"text": ""}])[0]["text"]
        ok = {"factually_acceptable": True, "unsupported_claims": [], "scores": {c: 4 for c in CRITERIA}}
        bad = {"factually_acceptable": False, "scores": {c: 2 for c in CRITERIA},
               "unsupported_claims": [{"excerpt": "", "explanation": "SCRIPTED: stands in for an unsupported claim."}]}
        sides = {"A": (ok, ok), "B": (ok, ok), "tie": (ok, ok), "neither": (bad, bad)}[o]
        pref = {"A": "A", "B": "B", "tie": "tie", "neither": "neither_acceptable"}[o]
        a, b = json.loads(json.dumps(sides[0])), json.loads(json.dumps(sides[1]))
        for side, x in (("A", a), ("B", b)):
            for c in x["unsupported_claims"]:
                c["excerpt"] = first[side][:40]
        ex_side = "B" if pref == "B" else "A"
        out[doc] = {"A": a, "B": b, "preference": pref,
                    "reasons": [f"SCRIPTED comparison of the {doc.replace('_', ' ')}: {pref}."],
                    "examples": [{"side": ex_side, "location": (pairs.get(ex_side, {}).get(doc) or [{"location": ""}])[0]
                                  .get("location", ""), "excerpt": first[ex_side][:40],
                                  "point": "SCRIPTED: the opening passage."}]}
    return json.dumps(out)


def comparison_step(outcome: str) -> dict:
    """A scripted comparison step whose output quotes the documents actually sent in the request."""
    return {"agent": "comparison", "text_from_request": lambda req, o=outcome: comparison_text(o, req)}


RENATA_SOURCE = "data/candidate/profiles/renata_okafor_career_profile.txt"


def renata_selection_script(pv: str, posting_id: str, ae_ref: str | None = None) -> list[dict[str, Any]]:
    """SCRIPTED Preparer choices for the uploaded Renata career profile (written by a test author, not a model):
    a plan that includes the records relevant to an operations-analyst posting and omits or condenses the rest, a
    first résumé that a real render measures over two pages, a revised plan and résumé after that observation, a
    letter citing only planned records (and one saved answer when ``ae_ref`` is given), a clear review, the queue,
    and one comparison step."""
    from aiapply.evidence import REPO_ROOT
    from aiapply.ingest import ingest
    from aiapply.evidence import parse_profile
    prof = parse_profile(ingest((REPO_ROOT / RENATA_SOURCE).read_text(encoding="utf-8")).canonical_text)
    if prof.version != pv:
        raise ValueError(f"the renata_selection fixture expects the ingested career profile {prof.version}, got {pv}")
    rec = {r.evidence_id: r for r in prof.records}
    ref = lambda eid: f"{pv}:{eid}"  # noqa: E731
    lines = lambda eid: [l[2:].strip() for l in rec[eid].text.splitlines() if l.startswith("- ")]  # noqa: E731

    def entry(eid, keep=None):
        ls = lines(eid) if keep is None else [lines(eid)[i] for i in keep]
        return {"heading": rec[eid].title, "subheading": "", "source_ref": ref(eid),
                "bullets": [{"text": t, "evidence_refs": [ref(eid)]} for t in ls]}

    def one_liners(heading, ids):  # records whose whole content is their title line, quoted verbatim as bullets
        return {"heading": heading, "subheading": "", "source_ref": ref(ids[0]),
                "bullets": [{"text": rec[i].title, "evidence_refs": [ref(i)]} for i in ids]}

    def skills(ids):
        return {"heading": "Skills", "entries": [{"heading": rec[i].title, "subheading": "", "source_ref": ref(i),
                "bullets": [{"text": rec[i].text.split(":**", 1)[1].strip(), "evidence_refs": [ref(i)]}]} for i in ids]}

    summary = {"text": "Distribution operations manager with experience in transportation analysis, inventory control, "
                       "and outbound distribution centre operations, using SQL, Excel (Power Query), and Power BI.",
               "evidence_refs": [ref("job-01"), ref("job-02"), ref("job-03"), ref("skill-03")]}
    edu = {"heading": "Education", "entries": [entry("edu-01"), entry("edu-03")]}
    certs = {"heading": "Certifications", "entries": [one_liners("Certifications", ["cert-01"])]}
    long_summary = {"text": summary["text"] + " Led the 2023 move to RF-directed picking in the WMS with the vendor's "
                                              "consultant and the site IT analyst, built the weekly outbound labour "
                                              "model, and ran an inbound dock scheduling pilot with the inbound manager.",
                    "evidence_refs": summary["evidence_refs"] + [ref("proj-02"), ref("proj-01")]}
    v1 = {"summary": long_summary, "sections": [  # the broad first pass: everything plan v1 includes
        {"heading": "Experience", "entries": [entry("job-01"), entry("job-02"), entry("job-03"), entry("job-04"),
                                              entry("job-05")]},
        {"heading": "Projects", "entries": [entry("proj-02"), entry("proj-01"), entry("proj-03"), entry("proj-05"),
                                            entry("proj-04"), entry("proj-06")]},
        {"heading": "Education", "entries": [entry("edu-01"), entry("edu-03"), one_liners("Training", ["edu-02"])]},
        {"heading": "Certifications", "entries": [one_liners("Certifications", ["cert-01", "cert-02"])]},
        skills(["skill-01", "skill-02", "skill-03", "skill-04"])]}
    v2 = {"summary": summary, "sections": [
        {"heading": "Experience", "entries": [entry("job-01", [1, 2, 3, 5]), entry("job-02", [0, 1, 2]), entry("job-03")]},
        {"heading": "Projects", "entries": [entry("proj-02"), entry("proj-01")]},
        edu, certs, skills(["skill-01", "skill-03"])]}

    def item(eid, decision, priority, reason):
        return {"evidence_ref": ref(eid), "decision": decision, "priority": priority, "reason": reason}
    keep = [
        item("job-01", "include", 1, "Owns the weekly outbound plan and labour reporting this analyst role describes."),
        item("job-02", "include", 1, "Cycle-count and variance work matches the inventory-variance duty."),
        item("job-03", "include", 1, "SQL extracts and Excel reporting meet the SQL and Excel requirement."),
        item("proj-02", "include", 2, "The labour model in Excel, Power BI and SQL matches labour-planning reports."),
        item("proj-01", "include", 2, "A measured scheduling pilot shows operational analysis with Power BI."),
        item("edu-01", "include", 1, "The supply chain degree with an analytics minor meets the degree requirement."),
        item("edu-03", "include", 3, "Green Belt is preferred; stated exactly as coursework, not a credential."),
        item("cert-01", "include", 3, "CSCP supports supply-chain knowledge."),
        item("skill-01", "include", 2, "Operations methods match the role's labour and inventory work."),
        item("skill-03", "include", 1, "SQL, Excel and Power BI are named in the posting.")]
    drop = [  # irrelevant from the start
        item("other-01", "omit", 5, "A note about the file, not evidence for the role."),
        item("other-02", "omit", 4, "The documents use the cited records rather than the self-written summary."),
        item("other-03", "omit", 5, "Volunteering is not relevant to this posting.")]
    broad = [  # included in the first pass, revisited after the page count
        item("proj-03", "include", 3, "The re-layout is a measured process improvement."),
        item("proj-05", "include", 3, "The carrier scorecard is Excel reporting work."),
        item("proj-04", "include", 4, "Twelve months of receiving-time analysis is related analytics."),
        item("job-04", "include", 4, "The internship shows early TMS data work."),
        item("edu-02", "include", 4, "The Power BI course supports the dashboard duty."),
        item("cert-02", "include", 5, "OSHA 30 shows warehouse safety knowledge."),
        item("skill-02", "include", 3, "Systems experience with the WMS supports the WMS-extract duty."),
        item("skill-04", "include", 4, "Leadership shows ownership of KPI reviews."),
        item("proj-06", "include", 5, "Simulation coursework relates to capacity analysis."),
        item("job-05", "include", 5, "Shows a complete work history.")]
    plan1 = keep + broad + drop
    page = "Dropped to fit two pages: "
    plan2 = ([item("job-01", "condense", 1, "Kept the four reporting and labour-planning lines; the page limit "
                                             "required cutting the rest.")]
             + [x for x in keep if x["evidence_ref"] != ref("job-01") and x["evidence_ref"] != ref("job-02")]
             + [item("job-02", "condense", 1, "Kept the three inventory-control lines closest to variance work."),
                item("proj-03", "omit", 4, page + "less tied to reporting than the labour model."),
                item("proj-05", "omit", 4, page + "the analyst role already shows Excel reporting."),
                item("proj-04", "omit", 4, page + "the proposal was not adopted, weaker than the adopted pilot."),
                item("job-04", "omit", 5, page + "a 2014 internship adds little next to current analytics work."),
                item("edu-02", "omit", 4, page + "workplace Power BI use is stronger evidence than the course."),
                item("cert-02", "omit", 5, page + "safety training is not asked for in this posting."),
                item("skill-02", "omit", 4, page + "WMS use already appears in the experience lines."),
                item("skill-04", "omit", 4, page + "supervising supervisors is not part of this analyst role."),
                item("proj-06", "omit", 5, page + "a 2015 coursework simulation is superseded by work experience."),
                item("job-05", "omit", 5, page + "part-time retail work is not relevant to this analyst role.")]
             + drop)
    paras = [{"text": f"I am applying for this role because it centres on the weekly throughput and labour-planning "
                      "reporting I have owned in distribution operations.", "evidence_refs": []},
             {"text": "At Granite Peak Retail I own the weekly outbound plan (labour hours, trailer schedule, wave "
                      "release) and built the Excel and Power BI labour model used in weekly staffing meetings.",
              "evidence_refs": [ref("job-01"), ref("proj-02")]},
             {"text": "As inventory control supervisor I replaced annual wall-to-wall counts with ABC-based daily cycle "
                      "counts, and location accuracy rose from 96.8% to 99.1% within a year.",
              "evidence_refs": [ref("job-02")]},
             {"text": "Earlier, as a transportation analyst, I built weekly lane-cost and on-time reports from SQL "
                      "extracts of the transportation management system in Excel.",
              "evidence_refs": [ref("job-03")]}]
    if ae_ref:
        paras.append({"text": "During the dock scheduling pilot I booked inbound appointment slots directly with "
                              "carrier dispatchers.", "evidence_refs": [ae_ref]})
        plan1 = plan1 + [{"evidence_ref": ae_ref, "decision": "include", "priority": 2,
                          "reason": "The saved answer documents direct carrier scheduling relevant to dock work."}]
        plan2 = plan2 + [plan1[-1]]
    paras.append({"text": "I would welcome the chance to discuss the role.", "evidence_refs": []})
    letter = {"paragraphs": paras}
    steps = [_s("read_posting", "SCRIPTED: read the selected posting.", posting_id=posting_id),
             _s("get_candidate_evidence", "SCRIPTED: read the evidence.", evidence_ids=[]),
             _s("record_evidence_plan", "SCRIPTED: choose evidence for an operations-analyst posting.",
                items=plan1, change_note=""),
             {"call": "save_resume_draft", "arguments": {**v1, "why": "SCRIPTED: first full résumé."}},
             {"call": "save_cover_letter_draft", "arguments": {**letter, "why": "SCRIPTED: the letter."}},
             _s("render_draft", "SCRIPTED: measure the résumé.", version="resume-v1"),
             _s("record_evidence_plan", "SCRIPTED: the résumé measured over two pages.", items=plan2,
                change_note="The résumé measured over the two-page limit: condensed the two Granite Peak roles to "
                            "their most relevant lines and dropped two projects and one skill group."),
             {"call": "save_resume_draft", "arguments": {**v2, "why": "SCRIPTED: shorter résumé from the new plan."}},
             _s("render_draft", "SCRIPTED: measure the new résumé.", version="resume-v2"),
             _s("render_draft", "SCRIPTED: measure the letter.", version="cover_letter-v1"),
             _s("request_review", "SCRIPTED: ask the reviewer.", resume_version="resume-v2",
                cover_letter_version="cover_letter-v1")]
    out = [{"agent": "preparer", **x} for x in steps]
    out.append({"agent": "judge", "text": JUDGE_CLEAR})
    out.append({"agent": "preparer", **_s("queue_for_review", "SCRIPTED: within limits, clear, plan matches.",
                                          resume_version="resume-v2", cover_letter_version="cover_letter-v1",
                                          note="SCRIPTED Renata selection package.")})
    compare = os.environ.get("AIAPPLY_FIXTURE_COMPARE", "A")
    if compare != "none":
        out.append(comparison_step(compare))
    return out


CALLS: list[dict[str, Any]] = []  # every provider built, for tests that count requests


def _cite_showing(profile, steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """SCRIPTED: the same plan for any profile, citing records of THAT profile that show each required "met" item
    (support-2026-11-28 holds a recommendation whose quoted records do not show its qualifier)."""
    from aiapply.scout.support import signals
    texts = {f"{profile.version}:{r.evidence_id}": r.text for r in profile.records}
    out = []
    for s in steps:
        if s.get("call") == "recommend_posting":
            reqs = []
            for r in s["arguments"]["requirements"]:
                if r.get("required") and r.get("status") == "met" and signals(
                        r["requirement"], [texts.get(x, "") for x in r["evidence_refs"]]):
                    better = next((ref for ref, t in texts.items() if not signals(r["requirement"], [t])), None)
                    r = {**r, "evidence_refs": [better]} if better else r
                reqs.append(r)
            s = {**s, "arguments": {**s["arguments"], "requirements": reqs}}
        out.append(s)
    return out


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    pid = context["profile_id"]
    if phase == "discovery":
        pv = context.get("profile_version") or get_candidate(pid).profile.version
        from aiapply.scout.support import with_support
        prof = get_candidate(pid).profile
        p = ScriptedProvider(with_support(prof, _cite_showing(prof, discovery_script(pv, context.get("focus")))))
    elif context.get("comparison_only"):  # a comparison-only retry: one comparison request, nothing else
        p = ScriptedProvider([comparison_step(os.environ.get("AIAPPLY_FIXTURE_COMPARE_RETRY", "B"))])
    elif os.environ.get("AIAPPLY_FIXTURE_PREP") == "renata_selection":
        p = ScriptedProvider(renata_selection_script(context["profile_version"], context["posting_id"],
                                                     os.environ.get("AIAPPLY_FIXTURE_AE_REF") or None))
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
    p.discovery_mode = "detailed"  # these plans script the detailed (pre-2026-12-01) discovery tools
    delay = float(os.environ.get("AIAPPLY_FIXTURE_STEP_DELAY") or 0)
    if delay and phase != "discovery":  # deterministic slow preparation (browser interruption checks)
        import time as _t
        inner = p.create

        def slow(request, _inner=inner):
            _t.sleep(delay)
            return _inner(request)
        p.create = slow
    return p
