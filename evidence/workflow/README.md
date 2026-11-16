# Workflow evidence (Scout → Preparer)

All traces here are **SCRIPTED**. The model actions were written by test scripts, not chosen by a model. The tools, the evidence checks, the PDF renderer, and the page counts are real. No LIVE workflow run exists yet.

## `SCRIPTED-strong-fit-0388-wf-20261116T013006Z-d8c94e/`

Reproduce with `python -m aiapply.workflow --scenario strong-fit-0388 --scripted tests/workflow_scripts/strong_fit_e2e.json`. Run IDs and timestamps will differ.

- `trace.json` is the workflow trace. Its `timeline` separates `scout model`, `preparer model`, `deterministic tool`, and `workflow` events under one `workflow_run_id`.
- Flow: the Scout makes 4 scripted steps, ending in `handoff_to_preparer`. The workflow hands off the brief. The Preparer makes 7 scripted steps: it saves `resume-v1`, which renders to **1 page**, and `cover_letter-v1`, which renders to **1 page**, then calls `queue_for_review`.
- `preparer-1/package/` is the human-review package: `resume.pdf`, `cover_letter.pdf`, the matching draft JSONs, `evidence_brief.md`, `posting.md`, and `manifest.json`.
  - The package status is *unapproved draft*, and the independent judge is *PENDING (M2)*.
  - The posting is the fictional fixture `data/jobs/jp-2026-0388.md`, not a verified live opportunity.
  - The PDFs carry the synthetic candidate's fictional contact header. The traces and JSON files do not.
- `preparer-1/drafts/` and `preparer-1/renders/` hold every saved version and every render.

## `SCRIPTED-fresh-return-path-wf-20261116T013007Z-6248a4/trace.json`

This is the Preparer → Scout return through the normal interfaces. Reproduce with `python -m aiapply.workflow --scenario fresh --scripted tests/workflow_scripts/return_path.json`.

**What was planted:** the scripted Scout hands off `jp-2026-0342` with an intentionally wrong requirement status. "6+ years of SAS programming in pharma/biotech clinical trials" is marked `met`, citing `skill-01`, which lists SQL, Python, and Excel but not SAS. The brief's `recommendation_reason` says it is PLANTED.

The scripted Preparer then calls `return_to_scout` with that gap. The workflow appends `RETURNED BY PREPARER …` to the **Scout's own session** as a new observation and records `handoff` and `returned_by_preparer` in the Scout's in-run history. The scripted Scout then calls `check_history`, which shows both entries, and `record_rejection`. Outcome: `rejected` by the Scout, with 1 handoff and 1 return.
