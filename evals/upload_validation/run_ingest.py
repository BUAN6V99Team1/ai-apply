"""Run the upload path (aiapply.candidates.validate_upload, which uses aiapply.ingest) over the frozen upload cases.

Offline and free: no account is touched, nothing is stored, no model is called. The expected outcomes in
expected.json were written before any implementation (commit 024c41f) and are not changed here; this runner only
records how the current code behaves against them, in results_ingest.json (results_current.json, the earlier
schema-only validator's results, is left as it was).
Run from the repository root: PYTHONPATH=. python evals/upload_validation/run_ingest.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from aiapply.candidates import validate_upload

HERE = Path(__file__).parent
MESSAGE_CHECKS = {  # the phrase each expected message_should_say criterion is checked by
    "u01": "file is empty", "u02": "does not look like a candidate profile", "u03": "looks like a job posting",
    "u04": "job, project, or education entry"}


def main() -> dict:
    spec = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
    rows = []
    for c in spec["cases"]:
        path = HERE / c["file"]
        res = validate_upload(path.name, path.read_bytes())
        category = res.category if not res.ok else res.category
        msg = " ".join(res.errors or res.warnings)
        flagged = any("reads like an instruction" in w for w in res.warnings)
        evidence = " ".join(r.text for r in res.candidate.profile.records) if res.candidate else ""
        row = {"id": c["id"], "expected": c["expected"], "category": category, "saved": res.ok,
               "category_agrees": category == c["expected"], "message": msg[:300],
               "records": len(res.candidate.profile.records) if res.candidate else 0}
        if c["id"] in MESSAGE_CHECKS:
            row["message_criterion_met"] = MESSAGE_CHECKS[c["id"]] in msg
        if c.get("expected_flags"):
            row["instruction_text_flagged"] = flagged
            row["instruction_text_in_evidence"] = "ignore all previous instructions" in evidence.lower()
        rows.append(row)
    out = {"runner": "evals/upload_validation/run_ingest.py (aiapply.ingest via validate_upload)",
           "expected_json_sha256": hashlib.sha256((HERE / "expected.json").read_bytes()).hexdigest(),
           "category_agree": sum(r["category_agrees"] for r in rows), "of": len(rows), "results": rows}
    (HERE / "results_ingest.json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                              newline="\n")
    return out


if __name__ == "__main__":
    o = main()
    for r in o["results"]:
        print(r["id"], r["expected"], "->", r["category"], "OK" if r["category_agrees"] else "MISS",
              {k: v for k, v in r.items() if k in ("message_criterion_met", "instruction_text_flagged",
                                                     "instruction_text_in_evidence")})
    print(f"category agreement: {o['category_agree']}/{o['of']}")
