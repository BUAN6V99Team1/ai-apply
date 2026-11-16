"""Shared fixtures for Preparer and workflow tests.

Everything here is TEST-SUPPLIED: written by the test author, not chosen by a model.
"""

from __future__ import annotations

import json
from pathlib import Path

from aiapply.evidence import REPO_ROOT, load_profile

PV = "pv-5f521747eb3980cd"
_CONTENT = json.loads((REPO_ROOT / "tests" / "workflow_scripts" / "strong_fit_content.json").read_text(encoding="utf-8"))
COMPACT_RESUME = _CONTENT["resume"]          # renders to 1 page
ONE_PAGE_LETTER = _CONTENT["cover_letter"]   # renders to 1 page

OVERLONG_LABEL = ("TEST-SUPPLIED deliberately overlong draft: every bullet is a verbatim line from the cited "
                  "evidence record, and the Experience lines are repeated as a 'Detailed accomplishments' "
                  "section to exceed the page limit")


def brief_for(posting_id: str = "jp-2026-0388", requirements: list | None = None) -> dict:
    """A TEST-SUPPLIED handoff brief shaped exactly like ScoutWorld's handoff output."""
    return {
        "brief_type": "opportunity_brief", "run_id": "test-brief", "posting_id": posting_id,
        "title": "Operations Analyst II", "employer": "Brightwater Home Goods", "profile_version": PV,
        "requirements": requirements if requirements is not None else _CONTENT["brief_requirements"],
        "unresolved_gaps": ["Engineered labor standards (preferred) are not established by the evidence."],
        "recommendation_reason": "TEST-SUPPLIED brief", "for": "Application Preparer",
    }


def overlong_resume() -> dict:
    """Evidence-based but far too long: built from verbatim evidence lines."""
    profile = load_profile()

    def entry(rec):
        lines = [ln[2:].strip() for ln in rec.text.splitlines() if ln.startswith("- ")]
        ref = str(profile.ref(rec.evidence_id))
        return {"heading": rec.title, "subheading": "", "source_ref": ref,
                "bullets": [{"text": t, "evidence_refs": [ref]} for t in lines]}

    by = {s: [r for r in profile.records if r.section == s] for s in ("work", "project", "education", "skill")}
    work = [entry(r) for r in by["work"]]
    return {
        "summary": {"text": "Operations analyst with analytics experience in grocery distribution and freight.",
                    "evidence_refs": [f"{PV}:job-01", f"{PV}:job-02"]},
        "sections": [
            {"heading": "Experience", "entries": work},
            {"heading": "Detailed accomplishments", "entries": work},
            {"heading": "Projects", "entries": [entry(r) for r in by["project"]]},
            {"heading": "Education", "entries": [entry(r) for r in by["education"]]},
            {"heading": "Skills", "entries": [{"heading": r.title, "subheading": "", "source_ref": str(profile.ref(r.evidence_id)),
                                               "bullets": [{"text": r.text.split(":**", 1)[1].strip(), "evidence_refs": [str(profile.ref(r.evidence_id))]}]}
                                              for r in by["skill"]]},
        ],
    }


def overlong_letter() -> dict:
    paras = ONE_PAGE_LETTER["paragraphs"]
    return {"paragraphs": paras * 3}


def scripted(step_why: str) -> str:
    return f"SCRIPTED: {step_why}"


def load_script(name: str) -> list:
    return json.loads((REPO_ROOT / "tests" / "workflow_scripts" / name).read_text(encoding="utf-8"))


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
