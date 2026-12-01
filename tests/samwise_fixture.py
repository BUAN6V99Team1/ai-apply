"""SCRIPTED offline fixture for the Samwise Gamgee demonstration profile: one fictional job board with two contrasting
fictional postings (analytics and production engineering), a scripted Scout that recommends both, and scripted
Preparer selections that choose individual accomplishments (line refs such as ``job-02.9``) differently for each job.

Every choice and reason below was written by a test author. These runs show the mechanics (line-level plans,
citations, real page counts, the plan/citation release check, the UI display), NOT model reasoning or tailoring
quality. Selected lines are quoted verbatim from the profile, so coursework stays coursework and generated datasets
stay generated (nothing is reworded into a stronger claim).

    AIAPPLY_PROVIDER_FACTORY=tests.samwise_fixture:provider AIAPPLY_SOURCES_FACTORY=tests.samwise_fixture:sources
"""
from __future__ import annotations

import os
from typing import Any

from aiapply.candidates import get_candidate
from aiapply.samples import JUDGE_CLEAR, _s
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry

BOARD = {"employer": "Larkmoor Group (fixture)", "provider": "greenhouse", "board": "fixture-larkmoor",
         "mode": "fixture", "relevance": "Fictional fixture board",
         "ownership_evidence": "Fictional fixture; not a real employer."}
GH = "https://boards-api.greenhouse.io/v1/boards/fixture-larkmoor/jobs"
ANALYTICS, PRODUCTION = "greenhouse:fixture-larkmoor:2001", "greenhouse:fixture-larkmoor:2002"
POSTINGS = {
    "2001": ("Data Analyst, Research Analytics", "Remote - US", """FICTIONAL fixture posting for offline verification (not a real job).

The research analytics team turns observational data into evidence for program decisions.

What you will do:
- Write SQL and Python to extract, clean and validate data from several research databases.
- Build reproducible analysis pipelines and statistical models.
- Present results in reports and dashboards for technical and non-technical audiences.

Requirements:
- Master's degree in analytics, statistics, data science, or a related field.
- Experience writing SQL and Python for data extraction, preparation and analysis.
- Experience building reports or dashboards for non-technical audiences.

Preferred:
- Experience with SAS or R.
- Machine learning coursework or projects."""),
    "2002": ("Production Engineer, Bottling Operations", "Dallas, TX", """FICTIONAL fixture posting for offline verification (not a real job).

Our bottling plant is expanding its filling and packaging lines.

What you will do:
- Plan line layouts, equipment changes and automation for the filling lines.
- Source equipment and components with purchasing.
- Monitor fill quality and downtime and lead corrective actions.

Requirements:
- Bachelor's degree in mechanical engineering or a related field.
- Experience with production line layout, equipment sourcing, or line automation.
- Working knowledge of statistical process control or quality data analysis.
- Excel reporting for inventory, purchasing or production.

Preferred:
- Experience with inventory or accounting systems such as QuickBooks or SOS Inventory.
- AutoCAD."""),
}
CALLS: list[dict[str, Any]] = []


def routes() -> dict[str, Any]:
    r: dict[str, Any] = {GH: {"status": 200, "json": {"jobs": [
        {"id": int(pid), "title": t, "location": {"name": loc}, "updated_at": "2026-11-20T12:00:00Z",
         "absolute_url": f"https://job-boards.greenhouse.io/fixture-larkmoor/jobs/{pid}"}
        for pid, (t, loc, _) in POSTINGS.items()]}}}
    for pid, (t, loc, text) in POSTINGS.items():
        r[f"{GH}/{pid}"] = {"status": 200, "json": {"id": int(pid), "title": t, "location": {"name": loc},
                                                    "content": text}}
        r[f"https://job-boards.greenhouse.io/fixture-larkmoor/jobs/{pid}"] = {"status": 200, "text": "<html>apply</html>"}
    return r


def sources(employers: list[str]):
    client = FixtureHttpClient(routes())
    return SourceRegistry([BOARD], live_client=None, fixture=client), client


def _req(pv, text, refs, required=True, status="met"):
    return {"requirement": text, "required": required, "status": status,
            "evidence_refs": [f"{pv}:{r}" for r in refs] if status == "met" else []}


def discovery_script(pv: str) -> list[dict[str, Any]]:
    a = [_req(pv, "Master's degree in analytics, statistics, data science, or a related field.", ["edu-01"]),
         _req(pv, "Experience writing SQL and Python for data extraction, preparation and analysis.", ["job-01"]),
         _req(pv, "Experience building reports or dashboards for non-technical audiences.", ["job-01"]),
         _req(pv, "Experience with SAS or R.", ["job-01"], required=False)]
    b = [_req(pv, "Bachelor's degree in mechanical engineering or a related field.", ["edu-03"]),
         _req(pv, "Experience with production line layout, equipment sourcing, or line automation.", ["job-02"]),
         _req(pv, "Working knowledge of statistical process control or quality data analysis.", ["proj-03"]),
         _req(pv, "Excel reporting for inventory, purchasing or production.", ["job-02"]),
         _req(pv, "AutoCAD.", ["job-03"], required=False)]
    steps = [_s("list_employers", "SCRIPTED: see the board."),
             _s("get_candidate_evidence", "SCRIPTED: read the evidence.", evidence_ids=[]),
             _s("search_postings", "SCRIPTED: search the fixture board.", employer=BOARD["employer"], keywords="")]
    for pid, reqs, fit in ((ANALYTICS, a, "SCRIPTED: research data extraction and analysis (job-01)."),
                           (PRODUCTION, b, "SCRIPTED: bottling-line layout and sourcing (job-02).")):
        steps += [_s("read_posting", "SCRIPTED: read it.", posting_id=pid),
                  _s("recommend_posting", "SCRIPTED: requirements met.", posting_id=pid, requirements=reqs,
                     unresolved_gaps=[], fit_reason=fit, material_gap="", fit_strength="strong")]
    steps.append(_s("finish_search", "SCRIPTED: both postings assessed.", summary="SCRIPTED.", reason="other"))
    return [{"agent": "scout", **s} for s in steps]


# --- SCRIPTED Preparer selections (line refs; reasons written by the test author) ------------------------------

def selection(posting_id: str, pv: str) -> dict[str, Any]:
    prof = get_candidate("samwise-gamgee").profile
    if prof.version != pv:
        raise ValueError(f"the samwise fixture expects {prof.version}, got {pv}")
    ref = lambda i: f"{pv}:{i}"  # noqa: E731
    line = lambda i: prof.get(i).text.split("\n- ")[-1].strip()  # the line itself (verbatim)  # noqa: E731

    def entry(rid, items):
        return {"heading": prof.get(rid).title, "subheading": "", "source_ref": ref(rid),
                "bullets": [{"text": line(i), "evidence_refs": [ref(i)]} for i in items]}

    def it(i, decision, priority, reason):
        return {"evidence_ref": ref(i), "decision": decision, "priority": priority, "reason": reason}

    def skills(ids):
        return {"heading": "Skills", "entries": [{"heading": prof.get(i).title, "subheading": "", "source_ref": ref(i),
                "bullets": [{"text": prof.get(i).text.split(":**", 1)[1].strip(), "evidence_refs": [ref(i)]}]}
                for i in ids]}

    fit2 = "Dropped to fit two pages: "
    if posting_id == ANALYTICS:
        broad = {"summary": {"text": "Data scientist who builds data extraction queries, prepares multi-source "
                                     "datasets and conducts observational analyses using Python, R, SAS, and SQL.",
                             "evidence_refs": [ref("job-01.3"), ref("job-01.4"), ref("job-01.5")]},
                 "sections": [
                     {"heading": "Experience", "entries": [
                         entry("job-01", ["job-01.3", "job-01.4", "job-01.5", "job-01.6", "job-01.7", "job-01.8"]),
                         entry("job-02", ["job-02.6", "job-02.7", "job-02.10"]),
                         entry("job-03", ["job-03.5", "job-03.4"])]},
                     {"heading": "Projects", "entries": [
                         entry("proj-06", ["proj-06.1", "proj-06.2", "proj-06.3", "proj-06.4"]),
                         entry("proj-11", ["proj-11.1", "proj-11.2", "proj-11.3", "proj-11.4"]),
                         entry("proj-04", ["proj-04.1", "proj-04.2", "proj-04.3", "proj-04.4"]),
                         entry("proj-12", ["proj-12.1", "proj-12.2", "proj-12.3"]),
                         entry("proj-09", ["proj-09.1", "proj-09.2", "proj-09.3"])]},
                     {"heading": "Education", "entries": [
                         entry("edu-01", ["edu-01.1", "edu-01.2", "edu-01.3", "edu-01.5", "edu-01.6", "edu-01.8"]),
                         entry("edu-04", ["edu-04.1", "edu-04.2", "edu-04.3"]),
                         entry("edu-02", ["edu-02.1", "edu-02.3", "edu-02.12"]),
                         entry("edu-03", ["edu-03.1"])]},
                     skills(["skill-01", "skill-03", "skill-07"])]}
        tight = {"summary": broad["summary"], "sections": [
            {"heading": "Experience", "entries": [
                entry("job-01", ["job-01.3", "job-01.4", "job-01.5", "job-01.6", "job-01.7"]),
                entry("job-02", ["job-02.6", "job-02.7"])]},
            {"heading": "Projects", "entries": [
                entry("proj-06", ["proj-06.1", "proj-06.2", "proj-06.4"]),
                entry("proj-11", ["proj-11.2", "proj-11.3"]),
                entry("proj-04", ["proj-04.2", "proj-04.3"])]},
            {"heading": "Education", "entries": [
                entry("edu-01", ["edu-01.1", "edu-01.2", "edu-01.3", "edu-01.5"]),
                entry("edu-04", ["edu-04.1"]),
                entry("edu-02", ["edu-02.1"]),
                entry("edu-03", ["edu-03.1"])]},
            skills(["skill-01", "skill-07"])]}
        keep = [it("job-01", "include", 1, "The research data-science role is the closest match to this analytics job."),
                it("job-01.3", "include", 1, "Data extraction queries match the SQL extraction duty."),
                it("job-01.4", "include", 1, "Multi-source preparation and validation match the cleaning duty."),
                it("job-01.5", "include", 1, "Python, R, SAS and SQL analyses meet the core requirement and preference."),
                it("job-01.6", "include", 2, "Reproducible pipelines match the pipeline duty."),
                it("job-01.7", "include", 1, "Reports for non-technical audiences meet a stated requirement."),
                it("job-02", "condense", 3, "Only the data and reporting lines of the production role are relevant."),
                it("job-02.6", "include", 3, "Inventory reconciliation is concrete data-quality work."),
                it("job-02.7", "include", 3, "Excel reporting shows report building for operations staff."),
                it("proj-06", "include", 2, "Funnel analysis with SQL, Python and a dashboard; its dataset was created."),
                it("proj-06.1", "include", 2, "States that the session dataset was created for the project."),
                it("proj-06.2", "include", 2, "SQL and Python cleaning and sequencing match the extraction duty."),
                it("proj-06.4", "include", 2, "The Excel dashboard keeps recommendations as hypotheses for testing."),
                it("proj-11", "condense", 3, "Validation rules across sources match data-quality work."),
                it("proj-11.2", "include", 3, "SQL and Python validation checks."),
                it("proj-11.3", "include", 3, "Reusable rules a reviewer can trace."),
                it("proj-04", "condense", 3, "A modelling project relevant to the statistical-models duty."),
                it("proj-04.2", "include", 3, "Interpretable baseline versus tree model."),
                it("proj-04.3", "include", 3, "Evaluation metrics and threshold trade-offs."),
                it("edu-01", "condense", 1, "The analytics master's meets the degree requirement."),
                it("edu-01.1", "include", 1, "Institution, expected date and honours (stated as expected, 2026)."),
                it("edu-01.2", "include", 2, "Statistics coursework supports the statistical-models duty."),
                it("edu-01.3", "include", 2, "SQL database coursework supports the SQL requirement."),
                it("edu-01.5", "include", 2, "Python coursework supports the Python requirement."),
                it("edu-04", "condense", 4, "The bootcamp adds Python and R training; one line is enough."),
                it("edu-04.1", "include", 4, "Institution and completion year."),
                it("edu-02", "condense", 4, "Listed by degree line only; the systems courses are less relevant here."),
                it("edu-02.1", "include", 4, "Institution and completion year."),
                it("edu-03", "condense", 5, "Listed by degree line only for a complete education history."),
                it("edu-03.1", "include", 5, "Institution and completion year."),
                it("skill-01", "include", 2, "Programming and data skills named in the posting."),
                it("skill-07", "include", 3, "Business analytics and dashboarding skills.")]
        dropped = [it("job-01.8", "omit", 3, fit2 + "collaboration is shown by the reporting line."),
                   it("job-02.10", "omit", 4, fit2 + "workflow documentation is less relevant than reporting."),
                   it("job-02.3", "omit", 5, "Microsoft 365 administration is not analytics work."),
                   it("job-02.4", "omit", 5, "Website building is not asked for."),
                   it("job-02.5", "omit", 5, "Domain and DNS administration is not asked for."),
                   it("job-02.8", "omit", 5, "Supplier negotiation is not part of this analytics role."),
                   it("job-02.9", "omit", 5, "Production line layout is not part of this analytics role."),
                   it("job-03", "omit", 4, fit2 + "HVAC engineering is the least related experience."),
                   it("proj-06.3", "omit", 3, fit2 + "the dashboard line already states the finding."),
                   it("proj-12", "omit", 4, fit2 + "a second regression project adds little to the loan model."),
                   it("proj-09", "omit", 4, fit2 + "an Excel forecasting dashboard overlaps the funnel dashboard."),
                   it("proj-01", "omit", 5, "The underwater robot is mechanical design, not analytics."),
                   it("proj-02", "omit", 5, "The MATLAB buoyancy model is engineering simulation."),
                   it("proj-03", "omit", 4, "Fill-quality control charts are closer to production work."),
                   it("proj-05", "omit", 5, "A small retrieval demo is less relevant than the analysis projects."),
                   it("proj-07", "omit", 5, "Image classification is not asked for."),
                   it("proj-08", "omit", 5, "Text generation is not asked for."),
                   it("proj-10", "omit", 4, "Supplier scoring is a purchasing exercise."),
                   it("skill-03", "omit", 3, fit2 + "machine learning is preferred, shown by the loan model."),
                   it("skill-02", "omit", 5, "Mechanical engineering analysis is not asked for.")]
        first = keep + [dict(x, decision="include") if x["reason"].startswith(fit2) else x for x in dropped]
        first = [dict(x, reason=x["reason"].replace(fit2, "Included in the first pass: ")) for x in first]
        letter = ["I am applying for this research analytics role because it centres on the data work I do now.",
                  ("At the Federal Health Research Agency I " + line("job-01.3")[0].lower() + line("job-01.3")[1:],
                   ["job-01.3"]),
                  ("I " + line("job-01.7")[0].lower() + line("job-01.7")[1:], ["job-01.7"]),
                  "I would welcome the chance to discuss the role."]
        note = "Analytics posting: research data lines first; production and HVAC roles condensed or left out."
    else:
        broad = {"summary": {"text": "Production engineer who designed a bottling and mixing assembly line, sourced "
                                     "line equipment from suppliers and built Excel reports for production.",
                             "evidence_refs": [ref("job-02.9"), ref("job-02.8"), ref("job-02.7")]},
                 "sections": [
                     {"heading": "Experience", "entries": [
                         entry("job-02", ["job-02.9", "job-02.8", "job-02.7", "job-02.6", "job-02.10", "job-02.3"]),
                         entry("job-03", ["job-03.3", "job-03.4", "job-03.5", "job-03.6", "job-03.7"]),
                         entry("job-01", ["job-01.4", "job-01.5", "job-01.7"])]},
                     {"heading": "Projects", "entries": [
                         entry("proj-03", ["proj-03.1", "proj-03.2", "proj-03.3", "proj-03.4", "proj-03.5"]),
                         entry("proj-10", ["proj-10.1", "proj-10.2", "proj-10.3", "proj-10.4"]),
                         entry("proj-01", ["proj-01.1", "proj-01.2", "proj-01.5"]),
                         entry("proj-02", ["proj-02.1", "proj-02.3", "proj-02.5"]),
                         entry("proj-09", ["proj-09.1", "proj-09.3"])]},
                     {"heading": "Education", "entries": [
                         entry("edu-03", ["edu-03.1", "edu-03.3", "edu-03.11", "edu-03.12", "edu-03.16", "edu-03.17"]),
                         entry("edu-02", ["edu-02.1", "edu-02.8", "edu-02.10", "edu-02.4"]),
                         entry("edu-01", ["edu-01.1"])]},
                     skills(["skill-02", "skill-08", "skill-07"])]}
        tight = {"summary": broad["summary"], "sections": [
            {"heading": "Experience", "entries": [
                entry("job-02", ["job-02.9", "job-02.8", "job-02.7", "job-02.6"]),
                entry("job-03", ["job-03.5", "job-03.4", "job-03.6"]),
                entry("job-01", ["job-01.5"])]},
            {"heading": "Projects", "entries": [
                entry("proj-03", ["proj-03.1", "proj-03.2", "proj-03.4"]),
                entry("proj-10", ["proj-10.1", "proj-10.2"]),
                entry("proj-01", ["proj-01.2"])]},
            {"heading": "Education", "entries": [
                entry("edu-03", ["edu-03.1", "edu-03.11", "edu-03.12"]),
                entry("edu-02", ["edu-02.1", "edu-02.8"]),
                entry("edu-01", ["edu-01.1"])]},
            skills(["skill-02", "skill-08"])]}
        keep = [it("job-02", "include", 1, "The production-engineering role is the closest match to this plant job."),
                it("job-02.9", "include", 1, "Line layout and automation meet the layout requirement directly."),
                it("job-02.8", "include", 1, "Supplier sourcing for filling equipment meets the sourcing requirement."),
                it("job-02.7", "include", 1, "Excel production reports and reorder points meet the reporting requirement."),
                it("job-02.6", "include", 2, "QuickBooks and SOS Inventory match the preferred systems."),
                it("job-03", "condense", 2, "Equipment selection and AutoCAD support the engineering side."),
                it("job-03.5", "include", 2, "Equipment and supplier quote comparison mirrors equipment sourcing."),
                it("job-03.4", "include", 3, "Engineering calculations and equipment schedules."),
                it("job-03.6", "include", 3, "AutoCAD plans match the preferred AutoCAD skill."),
                it("job-01", "condense", 4, "The current data role is kept to one analysis line."),
                it("job-01.5", "include", 4, "Statistical analysis supports quality data work."),
                it("proj-03", "include", 1, "Control charts on fill weights match the SPC requirement; dataset generated."),
                it("proj-03.1", "include", 1, "States that the eight-week dataset was generated."),
                it("proj-03.2", "include", 1, "Control charts and grouping by filler head."),
                it("proj-03.4", "include", 2, "The finding is a recommendation for a calibration check, not a result."),
                it("proj-10", "condense", 2, "A sourcing scorecard on a built dataset supports sourcing work."),
                it("proj-10.1", "include", 2, "States that the supplier dataset was built for the exercise."),
                it("proj-10.2", "include", 2, "Landed-cost and reliability scoring."),
                it("proj-01", "condense", 4, "Chassis design shows mechanical design under constraints."),
                it("proj-01.2", "include", 4, "The modular chassis design line."),
                it("edu-03", "condense", 1, "The mechanical engineering degree meets the degree requirement."),
                it("edu-03.1", "include", 1, "Institution and completion year."),
                it("edu-03.11", "include", 2, "Machine design coursework relates to equipment work."),
                it("edu-03.12", "include", 2, "Measurement and statistical analysis coursework relates to SPC."),
                it("edu-02", "condense", 3, "Operations coursework from the systems engineering degree."),
                it("edu-02.1", "include", 3, "Institution and completion year."),
                it("edu-02.8", "include", 3, "Operations management in manufacturing coursework."),
                it("edu-01", "condense", 5, "The analytics degree is listed by its degree line only."),
                it("edu-01.1", "include", 5, "Institution and expected date (2026)."),
                it("skill-02", "include", 2, "SPC, AutoCAD and equipment selection skills."),
                it("skill-08", "include", 3, "QuickBooks and SOS Inventory match the preferred systems.")]
        dropped = [it("job-02.10", "omit", 4, fit2 + "workflow training is less relevant than line work."),
                   it("job-02.3", "omit", 5, fit2 + "IT administration is not asked for."),
                   it("job-02.4", "omit", 5, "Website building is not asked for."),
                   it("job-02.5", "omit", 5, "Domain and DNS administration is not asked for."),
                   it("job-03.3", "omit", 4, fit2 + "site surveys are less relevant than equipment selection."),
                   it("job-03.7", "omit", 4, fit2 + "field closeout is less relevant than equipment selection."),
                   it("job-01.4", "omit", 4, fit2 + "data preparation is shown by the analysis line."),
                   it("job-01.7", "omit", 5, fit2 + "reporting is shown by the production Excel reports."),
                   it("proj-03.3", "omit", 3, fit2 + "the control-chart line already covers capability analysis."),
                   it("proj-03.5", "omit", 3, fit2 + "the dashboard line is less important than the finding."),
                   it("proj-10.3", "omit", 4, fit2 + "the sensitivity view adds detail but not a new skill."),
                   it("proj-10.4", "omit", 4, fit2 + "the shortlist line repeats the scoring line."),
                   it("proj-02", "omit", 4, fit2 + "the simplified buoyancy model is a lower priority."),
                   it("proj-09", "omit", 4, fit2 + "reorder points are already shown at Pinecrest."),
                   it("edu-03.3", "omit", 4, fit2 + "design coursework is covered by machine design."),
                   it("edu-03.16", "omit", 4, fit2 + "senior design is covered by the chassis project."),
                   it("edu-03.17", "omit", 4, fit2 + "prototype coursework is covered by the chassis project."),
                   it("edu-02.10", "omit", 4, fit2 + "supply-chain coursework is covered by operations management."),
                   it("edu-02.4", "omit", 4, fit2 + "project management coursework is less relevant."),
                   it("skill-07", "omit", 4, fit2 + "analytics skills appear in the quality project."),
                   it("proj-04", "omit", 5, "Loan risk modelling is not relevant to a plant role."),
                   it("proj-05", "omit", 5, "A retrieval demo is not relevant."),
                   it("proj-06", "omit", 5, "E-commerce funnel analysis is not relevant."),
                   it("proj-07", "omit", 5, "Image classification is not relevant."),
                   it("proj-08", "omit", 5, "Text generation is not relevant."),
                   it("proj-11", "omit", 4, "Office data checks are less relevant than line quality data."),
                   it("proj-12", "omit", 5, "Insurance claims modelling is not relevant.")]
        first = keep + [dict(x, decision="include") if x["reason"].startswith(fit2) else x for x in dropped]
        first = [dict(x, reason=x["reason"].replace(fit2, "Included in the first pass: ")) for x in first]
        letter = ["I am applying for this production engineering role because it centres on line work I have done.",
                  ("At Pinecrest Beverage Systems I " + line("job-02.9")[0].lower() + line("job-02.9")[1:], ["job-02.9"]),
                  ("I also " + line("job-02.8")[0].lower() + line("job-02.8")[1:], ["job-02.8"]),
                  "I would welcome the chance to discuss the role."]
        note = "Production posting: line, sourcing and quality lines first; the data-science role condensed to one line."
    paras = [{"text": p, "evidence_refs": []} if isinstance(p, str) else
             {"text": p[0], "evidence_refs": [ref(i) for i in p[1]]} for p in letter]
    def complete(plan):  # a record decided line by line needs every selectable line decided (SCRIPTED omits)
        from aiapply.evidence import selectable_lines
        have = {x["evidence_ref"] for x in plan}
        rids = sorted({x["evidence_ref"].split(":")[1].split(".")[0] for x in plan if "." in x["evidence_ref"]})
        extra = [it(f"{rid}.{n}", "omit", 5, "SCRIPTED: not selected for this job.")
                 for rid in rids for n in selectable_lines(prof, rid) if ref(f"{rid}.{n}") not in have]
        return plan + extra

    return {"plan1": complete(first), "plan2": complete(keep + dropped), "broad": broad, "tight": tight,
            "letter": {"paragraphs": paras},
            "note": note}


def preparation_script(posting_id: str, pv: str) -> list[dict[str, Any]]:
    s = selection(posting_id, pv)
    steps = [_s("read_posting", "SCRIPTED: read the selected posting.", posting_id=posting_id),
             _s("get_candidate_evidence", "SCRIPTED: read the evidence (line refs).", evidence_ids=[]),
             _s("record_evidence_plan", "SCRIPTED: first selection.", items=s["plan1"], change_note=""),
             {"call": "save_resume_draft", "arguments": {**s["broad"], "why": "SCRIPTED: first résumé."}},
             {"call": "save_cover_letter_draft", "arguments": {**s["letter"], "why": "SCRIPTED: the letter."}},
             _s("render_draft", "SCRIPTED: measure the résumé.", version="resume-v1"),
             _s("record_evidence_plan", "SCRIPTED: the résumé measured over two pages.", items=s["plan2"],
                change_note="Over the two-page limit: " + s["note"]),
             {"call": "save_resume_draft", "arguments": {**s["tight"], "why": "SCRIPTED: shorter résumé."}},
             _s("render_draft", "SCRIPTED: measure the new résumé.", version="resume-v2"),
             _s("render_draft", "SCRIPTED: measure the letter.", version="cover_letter-v1"),
             _s("request_review", "SCRIPTED: ask the reviewer.", resume_version="resume-v2",
                cover_letter_version="cover_letter-v1")]
    out = [{"agent": "preparer", **x} for x in steps]
    out.append({"agent": "judge", "text": JUDGE_CLEAR})
    out.append({"agent": "preparer", **_s("queue_for_review", "SCRIPTED: within limits, clear, plan matches.",
                                          resume_version="resume-v2", cover_letter_version="cover_letter-v1",
                                          note="SCRIPTED Samwise selection package.")})
    from tests.live_fixture import comparison_step
    out.append(comparison_step(os.environ.get("AIAPPLY_FIXTURE_COMPARE", "A")))
    return out


def provider(phase: str, context: dict[str, Any]) -> ScriptedProvider:
    from aiapply.scout.support import with_support
    pid = context["profile_id"]
    prof = get_candidate("samwise-gamgee").profile
    pv = context.get("profile_version") or prof.version
    if phase == "discovery":
        p = ScriptedProvider(with_support(prof, discovery_script(pv)))
    else:
        p = ScriptedProvider(preparation_script(context["posting_id"], pv))
    CALLS.append({"phase": phase, "provider": p, "profile_id": pid})
    p.discovery_mode = "detailed"  # these plans script the detailed (pre-2026-12-01) discovery tools
    return p
