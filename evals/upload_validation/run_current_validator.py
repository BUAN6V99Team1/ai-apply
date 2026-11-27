"""Run the CURRENT offline upload validator (aiapply.candidates.validate_upload) over the frozen cases.

Pure function: nothing is stored, no account is touched, no model is called. Writes results_current.json next to
this file. The validator only accepts or rejects, so the comparison maps desired categories to accept/reject:
invalid -> should reject; the other three -> should accept. Distinguishing the three accepted categories, and
flagging instruction-like text, are not features of the current code and are recorded as such.
Run from the repository root: PYTHONPATH=. python evals/upload_validation/run_current_validator.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from aiapply.candidates import validate_upload

HERE = Path(__file__).parent


def main() -> dict:
    spec = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    rows = []
    for c in spec["cases"]:
        path = HERE / c["file"]
        res = validate_upload(path.name, path.read_bytes())
        accepted = res.ok
        should_accept = c["expected"] != "invalid"
        rows.append({"id": c["id"], "expected": c["expected"], "current": "accepted" if accepted else "rejected",
                     "accept_reject_agrees": accepted == should_accept,
                     "errors": list(res.errors), "warnings": list(res.warnings),
                     "records": len(res.candidate.profile.records) if res.candidate else 0,
                     "instruction_text_flagged": False,  # the current validator has no such check
                     "category_distinguished": False if accepted else None})
    out = {"validator": "aiapply.candidates.validate_upload (offline, unchanged)",
           "expected_json_sha256": hashlib.sha256((HERE / "expected.json").read_bytes()).hexdigest(),
           "agree": sum(r["accept_reject_agrees"] for r in rows), "of": len(rows), "results": rows}
    (HERE / "results_current.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                               newline="\n")
    return out


if __name__ == "__main__":
    o = main()
    for r in o["results"]:
        print(r["id"], r["expected"], "->", r["current"], "OK" if r["accept_reject_agrees"] else "MISS",
              "|", (r["errors"] or r["warnings"] or [""])[0][:160])
    print(f"accept/reject agreement: {o['agree']}/{o['of']}")
