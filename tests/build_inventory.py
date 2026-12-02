"""Build data/evaluation/test_inventory.json: every distinct automated test, grouped by purpose.

Run from the repository root:  python -m tests.build_inventory
The file is read by the Evaluation page (no test code is imported by the app). Descriptions come from the test's own
docstring when it has one, otherwise from its name (labelled as such); nothing is written by hand per test.
tests/test_inventory_current.py fails when the JSON no longer matches the test files.
"""
from __future__ import annotations

import ast
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "evaluation" / "test_inventory.json"

# Purpose groups, in the order the Evaluation page shows them. Each test file belongs to exactly one group.
GROUPS: list[tuple[str, list[str]]] = [
    ("Profile parsing and document formats",
     ["test_evidence", "test_ingest", "test_pdf_upload", "test_fixtures", "test_nested_headings"]),
    ("Retrieval, discovery, batching and fit policy",
     ["test_sources", "test_catalog", "test_discovery_pool", "test_discovery_progress", "test_discovery_screening",
      "test_screening_context", "test_retrieval", "test_light_discovery", "test_scout", "test_scout_policy",
      "test_qualification", "test_assessment_support", "test_fit_policy", "test_fit_recheck", "test_output_limit",
      "test_session_closeout", "test_sessions_open"]),
    ("Questions, answers and memory scope",
     ["test_answer_scope", "test_recheck_answered"]),
    ("Evidence selection and document completeness",
     ["test_evidence_review", "test_samwise_selection", "test_renata_selection", "test_evidence_dates_demos"]),
    ("Drafting, PDF rendering and version consistency",
     ["test_preparer", "test_workflow", "test_saved_run_fixes"]),
    ("Factual review, correction loops and comparison",
     ["test_judge", "test_review_recovery", "test_review_reliability", "test_material_policy", "test_severity_policy",
      "test_review_closeout", "test_baseline_comparison"]),
    ("Job lifecycle, refill, duplicates and exclusions",
     ["test_history", "test_workspace", "test_live_service", "test_refill_reset", "test_clearing"]),
    ("Background execution, interruption, recovery and availability",
     ["test_background_prep", "test_availability", "test_availability_finalize"]),
    ("Spending reservations, limits and simultaneous requests",
     ["test_reservations"]),
    ("Accounts, candidate deletion, demo restoration and isolation",
     ["test_accounts", "test_profile_lifecycle"]),
    ("Pages and navigation (Streamlit app tests)",
     ["test_app", "test_ui_refinement", "test_ui_replay", "test_story", "test_scout_batches", "test_review_separation",
      "test_inventory_current"]),
    ("Configuration and deployment",
     ["test_envfile", "test_project_pages"]),
]


def _first_sentence(doc: str | None) -> str:
    text = " ".join((doc or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return (m.group(1) if m else text)[:240]


def _from_name(name: str) -> str:
    words = name[len("test_"):].replace("_", " ").strip()
    return (words[:1].upper() + words[1:]) if words else name


def collect() -> dict:
    files = {f.stem: f for f in sorted((ROOT / "tests").glob("test_*.py"))}
    grouped = {s for _g, stems in GROUPS for s in stems}
    missing = sorted(set(files) - grouped)
    if missing:
        raise SystemExit(f"test files without a purpose group: {missing}")
    groups = []
    for title, stems in GROUPS:
        entries = []
        for stem in stems:
            if stem not in files:
                continue
            tree = ast.parse(files[stem].read_text(encoding="utf-8"))
            tests = []
            for cls in (n for n in tree.body if isinstance(n, ast.ClassDef)):
                for fn in cls.body:
                    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name.startswith("test"):
                        doc = ast.get_docstring(fn)
                        tests.append({"id": f"tests/{stem}.py::{cls.name}::{fn.name}",
                                      "description": _first_sentence(doc) if doc else _from_name(fn.name),
                                      "described_by": "docstring" if doc else "test name"})
            if tests:
                entries.append({"file": f"tests/{stem}.py", "about": _first_sentence(ast.get_docstring(tree)),
                                "count": len(tests), "tests": tests})
        groups.append({"group": title, "count": sum(e["count"] for e in entries), "files": entries})
    return {"total": sum(g["count"] for g in groups), "groups": groups,
            "note": "Distinct test methods found in tests/test_*.py. One run of the suite executes each once; the "
                    "suite has been run many times during development, which does not add distinct tests."}


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(collect(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
