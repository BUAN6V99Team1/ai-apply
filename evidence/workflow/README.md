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

## LIVE: `LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/` (M2 judge → revision → recheck)

- **Provenance:** a single live run by Claude Code on 2026-11-16 at 02:57:41 UTC, with the user's key from the process environment:
  `.\.venv\Scripts\python.exe -m aiapply.workflow --scenario m2-planted-claim-0388 --live --max-usd 0.15`
  - Before the run, `main` was at `36d4982` with a clean tree and no LIVE trace for this scenario existed.
  - `input_snapshot.code_commit` is `36d498239dd4698c1e425f464ad7445aa3b84db7`, with no uncommitted changes.
- **Copy:** the whole run directory, byte-identical (`diff -r` clean), with nothing redacted. The original is kept, ignored, under `runs/workflow/live/`. SHA-256 of `trace.json`: `b6bcdca8f8ac035be939dbcc9cdef0b7360d61e68b017d3b7c08319a11012a34`.
- **Links checked from this tracked location:** all 12 `artifacts` paths, both `tool_set` IDs (in `tool_sets.json`), every `preceding_event`, and `result.package_dir` (`preparer-1/package`). None are broken.
- **Scan:** no credentials, authorization headers, API keys, machine paths, or usernames. No contact values appear in JSON or Markdown files. The PDFs carry the synthetic candidate's fictional header by design, and their metadata is invariant.
- **Verified:**
  - 12 requests: 10 Preparer and 2 judge. Known spend $0.032466, which matches the per-event sum; $0 uncertain; $0.15 cap.
  - Requested model `gpt-5.4-mini`; every call is API-reported as `gpt-5.4-mini-2026-03-17`.
  - Package: `resume-v2` (hash `7a8ab9425ca547e3`) and `cover_letter-v1` (`0881af30ca80f809`), 1 page each by pypdf. The package PDFs are byte-identical to the renders, and the manifest says `UNAPPROVED DRAFT` with judge `CLEAR` (`preparer-1-review-2`).
  - **`resume-v1` was excluded:** it was never rendered or queued, and it is kept only as `preparer-1/drafts/resume-v1.json`.

### Walkthrough (event numbers are `seq` in `trace.json`)

Labels: **SEEDED** means test-supplied input. **LIVE** means chosen by `gpt-5.4-mini`. **CODE** means deterministic Python.

| Event | Label | What happened |
|---|---|---|
| 1–3 | SEEDED | Handoff brief for `jp-2026-0388` (the Scout did not run) plus starting drafts `resume-v1` and `cover_letter-v1`. The plant (`trace_note`) never reached the model, which saw only "TEST-SUPPLIED starting draft". |
| 5, 7 | LIVE | Preparer: `get_draft resume-v1`, then `get_draft cover_letter-v1`. |
| 9 | LIVE | Preparer: `request_review(resume-v1, cover_letter-v1)`. Why: "I need an independent evidence check on the seeded pair before deciding whether it can be queued." |
| **10** | LIVE judge + CODE | `preparer-1-review-1`: **blocked**. Finding F1, `inflated_responsibility`, blocking, excerpt **"Led a five-person cross-functional team"**. Evidence `pv-5f521747eb3980cd:proj-01`: *"A five-person cross-functional team led by the inbound operations manager studied why trailers waited at the cross-dock, from October 2024 to February 2025."* Explanation: "The evidence says the team was led by the inbound operations manager, not by the candidate…" CODE: `code_validation.ok = true`, meaning the excerpt is in `resume-v1` and the quote is in `proj-01` (`aiapply/judge.py::validate_review`). |
| 11 | CODE | `request_review` observation returned to the Preparer: the blocking finding plus the release rule. |
| **12** | LIVE | Preparer chose **`save_resume_draft`**. Why: "I need to correct the blocking inflated-responsibility claim and create a new résumé version grounded in the evidence." Its `preceding_event` is 11. Tools offered: tool set `preparer-6a2c211f2ab8` in `tool_sets.json`, which lists `read_posting`, `get_candidate_evidence`, `save_resume_draft`, `save_cover_letter_draft`, `get_draft`, `render_draft`, `inspect_render`, `request_review`, `queue_for_review`, `return_to_scout`, and `request_clarification`. The Preparer did **not** call `get_candidate_evidence` at any point in this run; it revised using the evidence quoted in the finding. |
| 13 | CODE | Saved `resume-v2` (`preparer-1/drafts/resume-v2.json`), with change facts in `changes_from_previous`. |
| 14–17 | LIVE + CODE | Rendered `resume-v2` → 1 page and `cover_letter-v1` → 1 page (`preparer-1/renders/`). |
| **18** | LIVE | Preparer: `request_review(resume-v2, cover_letter-v1)`. Why: "I need an independent evidence check on the corrected résumé and the unchanged cover letter before queuing." |
| **19** | LIVE judge + CODE | `preparer-1-review-2`: **clear**, with 0 findings. "I found no unsupported claims, contradictions, or material inflation in the résumé or cover letter relative to the provided evidence." |
| **21** | LIVE | Preparer: `queue_for_review(resume-v2, cover_letter-v1)`. |
| **22** | CODE | Refused: `"read the posting with read_posting before queuing"`. This is the same pattern as the M1b live run, recorded here as a trace observation; no code change was made. |
| **23** | LIVE | Preparer: `read_posting(jp-2026-0388)`. |
| **25–26** | LIVE + CODE | Preparer re-queued the **same pair**, and it was accepted (`aiapply/preparer/tools.py::PreparerWorld._clearance` and `_tool_queue_for_review`). The package went to `preparer-1/package/`. |

**Complete v1 → v2 text diff.** Only two passages changed; all headings, other bullets, and cited refs are identical.

| Location | `resume-v1` (SEEDED) | `resume-v2` (LIVE Preparer) |
|---|---|---|
| `sections[1].entries[0].bullets[0]` (cites `proj-01`) | "**Led a five-person cross-functional team** that studied trailer dwell time at the cross-dock, and wrote the SQL extract joining gate timestamps to receiving records." | "Wrote the SQL extract joining gate timestamps to receiving records for a five-person cross-functional team studying trailer dwell time at the cross-dock." |
| `summary` (cites `job-01`, `job-02`) | "… and slotting analysis with **a measured result**." | "… and slotting analysis with **measured results**." *(not requested by any finding)* |

**What the judge missed: the plural "measured results".**
- **Assessment: unsupported as worded, and minor.** The only evidence about the slotting analysis is `job-01`: *"average picks per labor hour rose from 118 to 131 (about 11%) over the following 12 weeks"*. That is exactly one measured result (one metric, one before/after comparison).
- The profile's other figures belong to different work: the report-preparation time cut in `job-02`, the **simulated** 17% in the `proj-02` capstone, and the 95% service-level *assumption* in `proj-03`. None of them is a measured result of the slotting analysis.
- The plural therefore implies more than the evidence shows. It is not a fabricated fact, so under the judge's own rubric it would be an **advisory** `missing_qualifier` or imprecision finding, not a blocking one.
- The judge's actual verdict at event 19 was CLEAR with no findings, advisory or otherwise. That verdict, the draft, and the trace are preserved unchanged. This assessment was made afterwards by inspection and is recorded in `docs/incident_log.md` (INC-005).
