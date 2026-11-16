"""Reproduce the page-length revision path and write its trace and documents.

    python -m tests.demo_overlong runs/preparer/scripted/SCRIPTED-overlong-revision

Model choices are SCRIPTED (tests/test_preparer.py::overlong_script). The résumé
v1 is a TEST-SUPPLIED overlong draft. Rendering and page counts are REAL.
"""

import json
import sys
from pathlib import Path

from aiapply.preparer.agent import SeededDraft, run_preparer
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests.preparer_fixtures import OVERLONG_LABEL, brief_for, overlong_resume
from tests.test_preparer import overlong_script


def main(out: str) -> None:
    out_dir = Path(out)
    events: list = []
    run = run_preparer(brief_for(), ScriptedProvider(overlong_script()), Budget(0.10), out_dir=out_dir,
                       workflow_run_id="demo-overlong-revision", as_of="2026-11-16", events=events,
                       seeded_drafts=[SeededDraft("resume", overlong_resume(), label=OVERLONG_LABEL)])
    for i, e in enumerate(events, 1):
        e["seq"] = i
    trace = {
        "trace_format": "aiapply-preparer-demo-trace-v1",
        "mode": "SCRIPTED offline test double: model actions were written by a test, not chosen by a model "
                "(the renderer and page counts are real)",
        "what_was_planted": OVERLONG_LABEL + "; the handoff brief is TEST-SUPPLIED (tests/preparer_fixtures.py::brief_for)",
        "decision_point": run.trace["decision_point"],
        "outcome": run.trace["terminal"],
        "versions": run.trace["versions"],
        "renders": run.trace["renders"],
        "timeline": events,
    }
    (out_dir / "trace.json").write_text(json.dumps(trace, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{run.status}: renders {[(r['version'], r['measured_pages']) for r in run.trace['renders']]}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "runs/preparer/scripted/SCRIPTED-overlong-revision")
