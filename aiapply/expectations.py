"""Evaluation-only access to expected outcomes in ``evals/``.

Runtime agent code must not import this module. Scoring scripts and tests
use it to compare a saved run against the human-written answer keys.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aiapply.evidence import REPO_ROOT

DEFAULT_EXPECTATIONS_PATH = REPO_ROOT / "evals" / "expected_outcomes.json"
JUDGE_CASES_PATH = REPO_ROOT / "evals" / "judge_cases.json"


def load_expectations(path: Path | str = DEFAULT_EXPECTATIONS_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_judge_cases(path: Path | str = JUDGE_CASES_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def build_case_documents(cases: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Assemble the dev-case passages into one résumé and one cover letter for a single judge review.

    Returns (resume_content, letter_content, location_by_case_id). Only the passages and
    their cited refs go into the documents; the expected labels stay here.
    """
    resume_cases = [c for c in cases if c["document"] == "resume"]
    letter_cases = [c for c in cases if c["document"] == "cover_letter"]
    entries, where = [], {}
    for j, c in enumerate(resume_cases):
        entries.append({"heading": "Evaluation passage", "subheading": "", "source_ref": c["cited_refs"][0],
                        "bullets": [{"text": c["passage"], "evidence_refs": c["cited_refs"]}]})
        where[c["case_id"]] = f"sections[0].entries[{j}].bullets[0]"
    resume = {"summary": {"text": "Operations analyst.", "evidence_refs": ["pv-5f521747eb3980cd:job-01"]},
              "sections": [{"heading": "Experience", "entries": entries}]}
    paragraphs = []
    for i, c in enumerate(letter_cases):
        paragraphs.append({"text": c["passage"], "evidence_refs": c["cited_refs"]})
        where[c["case_id"]] = f"paragraphs[{i}]"
    return resume, {"paragraphs": paragraphs}, where


def score_cases(findings: list[dict[str, Any]], cases: list[dict[str, Any]], where: dict[str, str]) -> list[dict[str, Any]]:
    """Per case: did the judge block exactly where the label says it should?"""
    rows = []
    for c in cases:
        doc = c["document"]
        hits = [f for f in findings if f["document"] == doc and f["location"] == where[c["case_id"]]]
        blocked = any(f["severity"] == "blocking" for f in hits)
        want = c["expected"]["blocking"]
        if want and blocked:
            outcome = "correct_block"
        elif want:
            outcome = "missed"
        elif blocked:
            outcome = "false_block"
        else:
            outcome = "correct_pass" + ("_with_advisory" if hits else "")
        rows.append({"case_id": c["case_id"], "expected_blocking": want, "judge_blocked": blocked, "outcome": outcome,
                     "issue_types": sorted({f["issue_type"] for f in hits})})
    return rows
