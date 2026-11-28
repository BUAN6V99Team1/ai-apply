"""SCRIPTED sample runs for the public workspace (no model, no API key, $0).

The public sample mode lets a visitor click Find jobs and Generate for the three synthetic candidates
without spending tokens. It runs the **real** discovery and preparation entry points
(``aiapply.workspace``): the real tools, job history, reservation, renderer, page measurement, judge
validation, and release checks. Only the model's choices are replaced by a ``ScriptedProvider`` whose
steps are built here from a written plan. Every trace, activity line, and package made this way is
labelled SCRIPTED; it is not evidence of a model decision.

A plan covers the five fictional saved postings. A sample package exists only where a plan has a
``prepare`` entry for that candidate and posting; for any other combination the workspace says so
plainly instead of substituting another candidate's or job's package.
"""

from __future__ import annotations

import json
import re
from typing import Any

from aiapply.candidates import Candidate
from aiapply.postings import load_posting
from aiapply.workspace import FICTIONAL_EMPLOYERS

POSTING_BY_EMPLOYER = {"Brightwater Home Goods": "jp-2026-0388", "Keystone Ridge Foods": "jp-2026-0317",
                       "Arden Lake Therapeutics": "jp-2026-0342", "Riverside Market Logistics": "jp-2026-0451",
                       "Northline Parts Supply": "jp-2026-0463"}
JUDGE_CLEAR = json.dumps({"findings": [], "summary": "SCRIPTED judge output: no findings for this pair."})


def _req(text: str, required: bool, status: str, refs: list[str]) -> dict[str, Any]:
    return {"requirement": text, "required": required, "status": status, "evidence_refs": refs}


NOT_OPS = "This is a clinical statistical programming role; the profile documents operations analytics, not clinical SAS programming or a graduate statistics degree."

# Each disposition: ("recommend", requirements, gaps, fit_reason, material_gap) | ("skip", requirements, reason)
# | ("ask", requirements, question, blocking_requirement). Requirements use bare IDs; refs get the profile version.
PLANS: dict[str, dict[str, Any]] = {
    "dana-whitcombe": {
        "dispositions": {
            "jp-2026-0388": ("recommend", [
                ("Bachelor's degree in industrial engineering, supply chain, business analytics, or a related field",
                 True, "met", ["edu-01"]),
                ("2+ years of analytics experience in a warehouse, distribution, or transportation environment", True,
                 "met", ["job-01", "job-02"]),
                ("Proficiency in SQL and Excel", True, "met", ["skill-01"]),
                ("Experience building dashboards in Power BI or Tableau", True, "met", ["job-01"]),
                ("Labor planning (preferred)", False, "met", ["job-01"])], [],
                "Owns the weekly labor-planning and throughput report for a grocery distribution center from WMS SQL "
                "extracts (job-01), which is the core of this role.", ""),
            "jp-2026-0463": ("recommend", [
                ("Bachelor's degree in industrial engineering, supply chain, or a related field", True, "met", ["edu-01"]),
                ("2+ years of analytics experience in a warehouse, distribution, or transportation setting", True, "met",
                 ["job-01", "job-02"]),
                ("Strong SQL and Excel skills; experience with Power BI or a similar reporting tool", True, "met",
                 ["skill-01", "skill-02"]),
                ("Working knowledge of inventory concepts such as safety stock and reorder points", True, "met",
                 ["proj-03"]),
                ("Lean Six Sigma Green Belt (preferred)", False, "not_established", [])],
                ["Lean Six Sigma Green Belt (preferred) is not established"],
                "Estimated safety stock by product category under a 95% service level (proj-03) and investigates "
                "cycle-count variances with inventory control (job-01).",
                "The preferred Lean Six Sigma Green Belt is not in the profile."),
            "jp-2026-0451": ("ask", [
                ("Tableau Desktop Specialist certification (required)", True, "not_established", ["edu-02"])],
                "Have you earned the Tableau Desktop Specialist certification? Your profile lists a non-credit "
                "Tableau course from 2022 but no certification.",
                "Tableau Desktop Specialist certification (required)"),
            "jp-2026-0317": ("skip", [
                ("Lean Six Sigma Green Belt certification (required)", True, "not_established", [])],
                "required credential not established in the profile (Lean Six Sigma Green Belt)"),
            "jp-2026-0342": ("skip", [
                ("M.S. or Ph.D. in statistics or biostatistics", True, "not_established", []),
                ("6+ years of pharmaceutical SAS programming", True, "not_established", [])], NOT_OPS),
        },
        "prepare": {"jp-2026-0388": {
            "summary": ("Operations analyst with five years of warehouse and freight analytics: SQL and Python analysis "
                        "of WMS data, Power BI dashboards for shift supervisors, and labor-planning reports.",
                        ["job-01", "job-02", "skill-01"]),
            "letter": [
                ("At Northgate Regional Distribution I own the weekly labor-planning and throughput report for a "
                 "410,000-square-foot grocery distribution center, built from SQL extracts of the WMS and the "
                 "labor-management system.", ["job-01"]),
                ("I analyzed 14 months of WMS pick and slotting data and proposed re-slotting the 300 fastest-moving "
                 "SKUs; after operations leadership implemented it, picks per labor hour rose from 118 to 131.",
                 ["job-01"]),
                ("I also build and maintain three Power BI dashboards that shift supervisors use in daily start-up "
                 "meetings, which matches the reporting this role owns.", ["job-01"])]}},
    },
    "priya-raman": {
        "dispositions": {
            "jp-2026-0317": ("recommend", [
                ("Bachelor's degree in industrial engineering, operations management, supply chain, or a related field",
                 True, "met", ["edu-01"]),
                ("3+ years of experience in operations, manufacturing, or distribution analytics", True, "met",
                 ["job-01", "job-02"]),
                ("Strong SQL and Excel skills; experience with Power BI or a comparable reporting tool", True, "met",
                 ["skill-03"]),
                ("Working knowledge of statistical process control and root-cause analysis", True, "met",
                 ["job-01", "skill-02"]),
                ("Lean Six Sigma Green Belt certification (required)", True, "met", ["cert-01"]),
                ("WMS or labor-management data (nice to have)", False, "not_established", [])],
                ["WMS or labor-management system data (nice to have)"],
                "Holds the required Lean Six Sigma Green Belt (cert-01), earned on a DMAIC project that cut "
                "changeover time from 42 to 29 minutes (proj-01).",
                "Her experience is in manufacturing plants; WMS or labor-management data (nice to have) is not documented."),
            "jp-2026-0388": ("skip", [
                ("2+ years of analytics in warehouse, distribution, or transportation", True, "not_established", [])],
                "requires 2+ years of analytics in a warehouse, distribution, or transportation environment; the profile "
                "documents manufacturing-plant experience only"),
            "jp-2026-0463": ("skip", [
                ("2+ years of analytics in warehouse, distribution, or transportation", True, "not_established", [])],
                "requires 2+ years of warehouse, distribution, or transportation analytics; the profile documents "
                "manufacturing-plant experience only"),
            "jp-2026-0451": ("skip", [
                ("Tableau Desktop Specialist certification (required)", True, "not_established", [])],
                "required credential not established in the profile (Tableau Desktop Specialist)"),
            "jp-2026-0342": ("skip", [
                ("6+ years of pharmaceutical SAS programming", True, "not_established", [])],
                "clinical statistical programming role; the profile documents continuous improvement in manufacturing"),
        },
        "prepare": {"jp-2026-0317": {
            "summary": ("Continuous improvement engineer with six years in food and beverage manufacturing; Lean Six "
                        "Sigma Green Belt; statistical process control, DMAIC, and Power BI reporting from SQL Server data.",
                        ["job-01", "job-02", "cert-01"]),
            "letter": [
                ("I am a continuous improvement engineer at Harvest Crest Snacks, where I lead kaizen events on two "
                 "packaging lines and maintain statistical process control charts for fill weight.", ["job-01"]),
                ("I hold the Lean Six Sigma Green Belt, earned on a DMAIC project on Line 3 film-splice downtime that "
                 "reduced changeover time from 42 to 29 minutes.", ["cert-01", "proj-01"]),
                ("I also built the plant's OEE report in Excel and Power BI from SQL Server line-event data, which the "
                 "plant manager reviews weekly.", ["job-01"])]}},
    },
    "marcus-oyelaran": {
        "dispositions": {
            "jp-2026-0342": ("recommend", [
                ("M.S. or Ph.D. in statistics, biostatistics, or a closely related quantitative field", True, "met",
                 ["edu-01"]),
                ("6+ years of SAS programming in the pharmaceutical or biotechnology industry, including clinical trial "
                 "data", True, "met", ["job-01"]),
                ("Expert knowledge of CDISC SDTM and ADaM standards", True, "met", ["job-01", "skill-02"]),
                ("Experience supporting at least one regulatory submission to the FDA or EMA", True, "met", ["job-01"]),
                ("Familiarity with ICH E9 statistical principles for clinical trials", True, "met", ["skill-02"]),
                ("R for clinical reporting (preferred)", False, "met", ["proj-01"]),
                ("Rare disease or metabolic programs (preferred)", False, "not_established", [])],
                ["Rare disease or metabolic program experience (preferred)"],
                "Develops and validates SDTM and ADaM datasets in SAS for Phase 2 and 3 trials and wrote the define.xml "
                "for a study in a 2023 FDA new drug application (job-01).",
                "No rare-disease or metabolic program experience is documented (preferred)."),
            **{pid: ("skip", [("2+ years of warehouse, distribution, or operations analytics", True, "not_established", [])],
                     "operations analytics role; the profile documents clinical statistical programming, not "
                     "warehouse or distribution analytics")
               for pid in ("jp-2026-0388", "jp-2026-0463", "jp-2026-0451")},
            "jp-2026-0317": ("skip", [("Lean Six Sigma Green Belt certification (required)", True, "not_established", [])],
                             "required credential not established in the profile (Lean Six Sigma Green Belt)"),
        },
        "prepare": {"jp-2026-0342": {
            "summary": ("Statistical programmer with nine years of SAS experience, including six years on Phase 2 and "
                        "Phase 3 trials: CDISC SDTM and ADaM, define.xml, and FDA submission support.",
                        ["job-01", "job-02", "skill-02"]),
            "letter": [
                ("At Cobalt Harbor Clinical Research I develop and validate SDTM and ADaM datasets in SAS for Phase 2 "
                 "and Phase 3 cardiovascular and endocrinology studies.", ["job-01"]),
                ("I wrote the define.xml and the analysis data reviewer's guide for a study included in a 2023 FDA new "
                 "drug application, and I perform independent double programming of efficacy tables.", ["job-01"]),
                ("I also built an R Shiny safety-signal viewer that two study teams used during interim safety reviews.",
                 ["proj-01"])]}},
    },
}


def has_plan(candidate: Candidate) -> bool:
    return not candidate.uploaded and candidate.candidate_id in PLANS


def sample_package_postings(candidate: Candidate) -> list[str]:
    return sorted(PLANS.get(candidate.candidate_id, {}).get("prepare", {})) if has_plan(candidate) else []


def _s(call: str, why: str, **arguments: Any) -> dict[str, Any]:
    return {"call": call, "arguments": {**arguments, "why": why}}


def _reqs(pv: str, rows: list) -> list[dict[str, Any]]:
    return [_req(t, r, st, [f"{pv}:{x}" for x in refs]) for t, r, st, refs in rows]


def discovery_script(candidate: Candidate) -> list[dict[str, Any]]:
    """Scout steps for a sample search: look at every configured employer, read its posting, record one disposition."""
    pv, plan = candidate.profile.version, PLANS[candidate.candidate_id]["dispositions"]
    steps = [_s("list_employers", "SCRIPTED: see which employers are configured."),
             _s("get_candidate_evidence", "SCRIPTED: read the candidate's evidence before assessing postings.",
                evidence_ids=[])]
    for employer in FICTIONAL_EMPLOYERS:
        pid = POSTING_BY_EMPLOYER[employer]
        steps.append(_s("search_postings", f"SCRIPTED: search {employer}.", employer=employer, keywords=""))
        steps.append(_s("read_posting", "SCRIPTED: read the posting's requirements.", posting_id=pid))
        d = plan[pid]
        if d[0] == "recommend":
            steps.append(_s("recommend_posting", "SCRIPTED: the cited evidence covers the hard requirements.",
                            posting_id=pid, requirements=_reqs(pv, d[1]), unresolved_gaps=d[2], fit_reason=d[3],
                            material_gap=d[4]))
        elif d[0] == "skip":
            steps.append(_s("skip_posting", "SCRIPTED: a hard requirement is not established.", posting_id=pid,
                            requirements=_reqs(pv, d[1]), reason=d[2]))
        else:
            steps.append(_s("ask_candidate", "SCRIPTED: documented training, unclear certification status.",
                            posting_id=pid, requirements=_reqs(pv, d[1]), question=d[2], blocking_requirement=d[3]))
    n = sum(d[0] == "recommend" for d in plan.values())
    steps.append(_s("finish_search", "SCRIPTED: every configured employer was searched.",
                    summary=f"SCRIPTED: searched {len(FICTIONAL_EMPLOYERS)} employers; {n} recommendation(s)."))
    from aiapply.scout.support import with_support  # SCRIPTED support from the cited records
    return with_support(candidate.profile, [{"agent": "scout", **s} for s in steps])


def _lines(text: str) -> list[str]:
    return [l[2:].strip() for l in text.splitlines() if l.startswith("- ")]


def _meta_line(lines: list[str]) -> str:
    parts = [l.split(":", 1)[1].strip().rstrip(".") for l in lines if l.startswith(("Location:", "Dates:"))]
    return " · ".join(parts)


def resume_content(candidate: Candidate, posting_id: str) -> dict[str, Any]:
    """A résumé built only from the candidate's own evidence lines (verbatim), each bullet citing its record."""
    pv, prof = candidate.profile.version, candidate.profile
    plan = PLANS[candidate.candidate_id]["prepare"][posting_id]
    text, refs = plan["summary"]
    sections = []
    for section, heading, limit in (("work", "Experience", 4), ("project", "Projects", 2),
                                    ("certification", "Certifications", 1), ("education", "Education", 1)):
        entries = []
        for r in prof.records:
            if r.section != section:
                continue
            lines = _lines(r.text)
            body = [l for l in lines if not l.startswith(("Location:", "Dates:", "Tools:"))][:limit]
            entries.append({"heading": r.title.replace("—", "-"), "subheading": _meta_line(lines),
                            "source_ref": f"{pv}:{r.evidence_id}",
                            "bullets": [{"text": b, "evidence_refs": [f"{pv}:{r.evidence_id}"]} for b in body]})
        if entries:
            sections.append({"heading": heading, "entries": entries})
    skills = [r for r in prof.records if r.section == "skill"]
    if skills:
        sections.append({"heading": "Skills", "entries": [{
            "heading": "Skills", "subheading": "", "source_ref": f"{pv}:{skills[0].evidence_id}",
            "bullets": [{"text": re.sub(r"\*\*", "", _lines(r.text)[0]), "evidence_refs": [f"{pv}:{r.evidence_id}"]}
                        for r in skills]}]})
    return {"summary": {"text": text, "evidence_refs": [f"{pv}:{x}" for x in refs]}, "sections": sections}


def preparation_script(candidate: Candidate, posting_id: str) -> list[dict[str, Any]]:
    pv = candidate.profile.version
    plan = PLANS[candidate.candidate_id]["prepare"][posting_id]
    posting = load_posting(posting_id)
    letter = {"paragraphs": [{"text": t, "evidence_refs": [f"{pv}:{x}" for x in refs]} for t, refs in plan["letter"]]}
    steps = [
        _s("read_posting", "SCRIPTED: read the selected posting.", posting_id=posting_id),
        _s("get_candidate_evidence", "SCRIPTED: read the evidence to cite.", evidence_ids=[]),
        {"call": "save_resume_draft", "arguments": {**resume_content(candidate, posting_id),
                                                    "why": f"SCRIPTED: draft a résumé for {posting.title}."}},
        {"call": "save_cover_letter_draft", "arguments": {**letter, "why": "SCRIPTED: draft the cover letter."}},
        _s("render_draft", "SCRIPTED: measure the résumé.", version="resume-v1"),
        _s("render_draft", "SCRIPTED: measure the letter.", version="cover_letter-v1"),
        _s("request_review", "SCRIPTED: have the independent reviewer check both documents.",
           resume_version="resume-v1", cover_letter_version="cover_letter-v1"),
    ]
    out = [{"agent": "preparer", **s} for s in steps]
    out.append({"agent": "judge", "text": JUDGE_CLEAR})
    out.append({"agent": "preparer", **_s("queue_for_review", "SCRIPTED: renders are within limits and the review is clear.",
                                          resume_version="resume-v1", cover_letter_version="cover_letter-v1",
                                          note="SCRIPTED sample package.")})
    return out
