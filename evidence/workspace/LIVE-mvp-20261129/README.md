# MVP demonstration task, 2026-11-29 (LIVE, normal account, run once each)

Sanitized summary. There are no account IDs, no local paths and no answer text. The raw traces stay in the
gitignored account workspace.

- Authorization: **$2.00 total**, measured from a ledger total of $1.212790 (279 requests).
- The account allowance was raised once, from $2.00 to $3.21279 (start + $2.00).
- Model: `gpt-5.4-mini` (reported `gpt-5.4-mini-2026-03-17`).
- Every phase ran under the exclusive-run procedure:
  - no app process running and the databases backed up first;
  - no test doubles;
  - paid execution switched on only inside `try` and off in `finally`;
  - no reservations left afterwards.

| Phase | Work | Spend (USD) | Task total |
|---|---|---|---|
| A | Samwise (original profile `pv-2ce2ebec0cdeb22f`): closed the old session ($0.044286 recorded unused), opened a normal session, then made targeted rechecks of the two answered jobs | 0.030149 | 0.030149 |
| B | Samwise discovery in that session | 0.148695 | 0.178844 |
| C | Dana (`pv-5f521747eb3980cd`): closed the old session ($0.029933 unused), opened a new one and ran discovery | 0.144153 | 0.322997 |
| D | Preparation attempt 1: Flexport Global Operations Specialist | 0.088027 | 0.411024 |
| E | Preparation retry 1, after the diagnosed fix | 0.062547 | **0.473571** |

Uncertain spend: $0. Remaining authorization: $1.526429, which was not spent; the milestone is complete. Ledger
total after the task: $1.686361 over 384 requests.

## A: answered-job rechecks (Samwise)
- **Oscar Health, Senior Data Scientist (`greenhouse:oscar:8346730`):** the decision was saved to that job as a
  supported skip.
  - The saved answer was cited as `candidate_confirmed` for the SQL/R/Python requirement, read as written:
    professional and educational Python use.
  - The skip rests on a different requirement: "3+ years building data models" is not shown in dated records.
    Software refused a recommendation that lacked a dated quote.
- **Anduril:** skipped, with the saved answer cited as contradicting the complex-assembly requirement. The answer
  separates production-line design from building assemblies.
- The profile and memory were unchanged, and the answers were not rewritten.

## B: Samwise discovery
- 11 postings were assessed: 0 recommended, 9 skipped, 2 questions (Secret clearance and U.S.-person status).
- Stop: `model_finished_low_budget`.
- Diagnosis: the catalog skews toward defense and test engineering, there are genuine evidence gaps, and the model
  chose senior titles.
- The profile was **not** expanded. No citizenship or clearance was added, and nothing was tailored to a rejected
  posting.

## C: Dana discovery
- 8 postings were assessed: 1 recommended (Formlabs Warehouse Associate), 3 questions, 4 skipped.
- Active matches: 2, both verified open on their boards.

## D: preparation attempt 1 (`prep-20261129T221912Z-77b257`), STOPPED, kept
- 18 requests (16 Preparer, 2 Judge).
- The first review was blocked ("and site leadership", unsupported). The second review was clear, but no step was
  left to queue the package (step limit 16).
- Cause: five steps went on the pre-review plan and citation gate. The drafts cited the same records both whole and
  by line, and each refusal named only one of the two rules.
- Fix (`2e0d696`): one message now names both choices, and the check is reported when a draft is saved.
- Regression test: `tests/test_saved_run_fixes.py::TestMixedCitationsFromTheDanaRun`.
- The step limit was not raised.

## E: retry 1 (`prep-20261129T222842Z-6ca5f6`), QUEUED
- 12 requests: 10 Preparer, 1 Judge and 1 comparison.
- Step 3: the save-time check reported the mixed citations. The model re-planned at step 4 and saved a consistent
  résumé at step 5.
- Judge: **CLEAR** at the first review. Availability: open (2026-11-29 22:29 UTC).
- Documents: `resume-v2` is 2 pages and `cover_letter-v1` is 1 page. Every page was inspected.
- Every claim checked against the profile records: the re-slot result, the dwell-time study described as a
  contribution, the dispatch and customer-service requests, and the pilot presented to site leadership by the team
  lead. The letter says "helped support a recommendation that was presented to site leadership", which is accurate.
- The answer snapshot was empty: Dana has no saved answers that apply to this job.
- Baseline: `baseline-rules-2026-11-30b` (2 + 1 pages).
- Blinded comparison (`compare-2026-11-29`): the reviewer preferred the agentic version for **both** the résumé and
  the cover letter. Both versions were factually acceptable.
  - Its reasons: the baseline is a keyword-dense inventory, and its letter reads like pasted résumé bullets.
  - This is one comparison by one model reviewer, not an evaluation.

## UI verification (copy of the real data, read only)
- Desktop 11/11 and phone (393 px emulation) 10/10 checks passed:
  - the Prepared tab;
  - downloads byte-identical to the package;
  - History shows the stopped attempt and the queued attempt with their true outcomes;
  - "Included in your documents" with reasons, and no internal IDs;
  - separate résumé and letter verdicts, plus the A/B key;
  - the Judge page;
  - Samwise: nothing left to recheck, and both saved answers shown with their full questions;
  - no exceptions and no sideways scrolling.
