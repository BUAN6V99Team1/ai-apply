# Workflow evidence (Scout → Preparer)

## LIVE: `LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/`

- **Provenance:** a single live workflow run by the user in PowerShell, on 2026-11-16 at 01:41:29 UTC:
  `python -m aiapply.workflow --scenario strong-fit-0388 --live --max-usd 0.15`
- **Copy:** the whole run directory, byte-identical (`diff -r` clean), with nothing redacted. The original is kept, ignored, under `runs/workflow/live/`. The relative layout is unchanged: `trace.json`, plus `preparer-1/drafts/`, `preparer-1/renders/`, and `preparer-1/package/`.
- **Original path inside the trace:** the `package_dir` field in timeline event 30 records the original location (`runs/workflow/live/…/preparer-1/package`). In this copy the same files are at `preparer-1/package/`.
- **SHA-256 of `trace.json`:** `8b99f683698d75d269dfc34db371f6e38968a26df698337b6eeefe657f0e698c`.
- **Pre-commit scan:** no credentials, authorization headers, API-key patterns, machine paths, or usernames. The JSON and Markdown files contain no contact values. The PDFs carry the synthetic candidate's fictional header (`example.com` email, 555 phone number) by design. PDF metadata is invariant: no creation time and no timezone.

**Checked against the terminal output and the package manifest (all match):**
- Outcome `queued` by the Preparer: 1 handoff, 0 returns, 14 model steps.
- Budget: 14 requests, known spend $0.034695, uncertain $0, cap $0.15. The 14 per-request costs, each rounded to 6 decimals, sum to $0.034698; the $0.000003 difference is rounding only.
- Models: `requested_model` is `gpt-5.4-mini`. Every step records `api_reported_model` as `gpt-5.4-mini-2026-03-17`.
- `resume-v1`: 2 pages measured by pypdf, matching the manifest and the render event. `cover_letter-v1`: 1 page.
- The package PDFs are byte-identical to `renders/resume-v1.pdf` and `renders/cover_letter-v1.pdf`, and the content hashes `aa074a9fe48bb4e9` and `31c10eccb29b9eb7` match the drafts.
- `posting.md` contains the fixture text verbatim.

**Scout (LIVE).** Decision point: `aiapply/scout/agent.py::run_scout`.
```
event 8  OBSERVATION get_candidate_evidence → 12 records at pv-5f521747eb3980cd
event 9  MODEL-SELECTED handoff_to_preparer(jp-2026-0388): 5 required items "met", each citing refs
         (e.g. "2+ years of analytics experience…" → pv-…:job-01, pv-…:job-02); unresolved_gaps: []
         why: "I have enough verified evidence to recommend preparing tailored application materials for this posting."
event 10 RESULT accepted (brief)  →  event 12 WORKFLOW handoff to the Preparer
```

**Preparer (LIVE).** Decision point: `aiapply/preparer/agent.py::run_preparer`.
```
event 25 MODEL-SELECTED queue_for_review(resume-v1, cover_letter-v1)
         why: "I have finalized a valid résumé and cover letter pair within the required page limits and am queueing them for review."
event 26 RESULT (Python-enforced contract): {"error": "queue_for_review was not accepted; the run continues",
         "problems": ["read the posting with read_posting before queuing"]}
event 27 MODEL-SELECTED read_posting(jp-2026-0388)
         why: "I need to read the posting before reattempting queueing, as required by the system."
event 28 RESULT full posting text (Operations Analyst II, source: synthetic)
event 29 MODEL-SELECTED queue_for_review(resume-v1, cover_letter-v1)   (same versions, same note)
         why: "The posting has now been read, and I am queueing the validated résumé and cover letter for review."
event 30 RESULT accepted → package queued (unapproved draft; independent judge PENDING)
```

**Who decided what.** The model chose to queue at event 25, chose `read_posting` after seeing the refusal at event 26, and chose to queue again at event 29 with the same versions. It neither re-rendered nor re-saved. Each choice's only recorded reason is its one-line `why`; no other reasoning is stored. Python enforced the precondition that the posting must be read before queuing (`PreparerWorld._tool_queue_for_review`). It also re-checked that both exact versions had successful renders with matching content hashes and were within the page limits. Both attempts used `resume-v1` (`aa074a9fe48bb4e9`) and `cover_letter-v1` (`31c10eccb29b9eb7`).

The model also corrected itself without being prompted to, at events 13–15. It first asked `get_candidate_evidence` for full versioned refs (`pv-…:edu-01`). The tool replied `unknown evidence IDs [...]; known: ['edu-01', …]`, and the model retried with bare IDs.

**Not shown by this run:** this run did not need a page revision, because `resume-v1` rendered to 2 pages, which is within the limit. The 3-page → 1-page revision and the Preparer → Scout return remain SCRIPTED demonstrations, listed below.

**Notes for the M2 judge.** These are observations only; nothing was changed.
- The Skills line "Power BI, Tableau, KPI reporting…" drops the evidence's "Tableau (coursework only)" qualifier.
- The summary's "4+ years" understates the evidence (June 2021 to present).
- The Scout marked "Experience with labor planning or engineered labor standards" as `met` through labor planning (`job-01`, `skill-03`). That is a valid reading of the posting's "or", while the human expectation assessed engineered labor standards on their own.
- The Scout's action, `handoff`, matches the expected `prepare` for `jp-2026-0388`.

## SCRIPTED examples

The traces below are **SCRIPTED**. The model actions were written by test scripts, not chosen by a model. The tools, the evidence checks, the PDF renderer, and the page counts are real.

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

## `SCRIPTED-m2-planted-claim-0388-wf-20261116T022123Z-061467/` (M2 judge cycle)

Reproduce with `python -m aiapply.workflow --scenario m2-planted-claim-0388 --scripted tests/workflow_scripts/judge_cycle.json`.

- **SEEDED:** the handoff brief (the Scout did not run) and two TEST-SUPPLIED starting drafts.
- **PLANTED:** `resume-v1` `sections[1].entries[0].bullets[0]` says "Led a five-person cross-functional team …" and cites `proj-01`, whose record says the team was "led by the inbound operations manager". The plant is described only in the trace (`trace_note`); the model sees the neutral label "TEST-SUPPLIED starting draft".
- **SCRIPTED:** every Preparer selection and both judge outputs.
- **REAL:** code validation of the judge output (the excerpt is in `resume-v1`, the quote is in `proj-01`), the release refusal, version and hash binding, the renderer, and page counts. `resume-v1`, `resume-v2`, and `cover_letter-v1` each measured 1 page.
- **Trace format v2:** `tool_sets.json`, `preceding_event`, `selected_by`, `artifacts`, `input_snapshot`, and a code-derived `judge_cycles`. `input_snapshot.code_commit` reads `5a821c0…+uncommitted-changes` because the run was made before the M2 judge commit existed.
- **Package:** `preparer-1/package/` holds `resume-v2` and `cover_letter-v1`. The manifest shows the judge as CLEAR and the status as UNAPPROVED DRAFT.
