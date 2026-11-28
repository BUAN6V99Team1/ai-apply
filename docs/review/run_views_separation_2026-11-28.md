# Run views show recorded in-app activity; experiment review workspace (2026-11-28, offline)

No model calls, discovery or preparation; paid execution OFF; no historical artifact or spending record changed.

## Separation
- **Judge page.** It shows only the selected run's recorded Judge reviews, validation failures, correction requests,
  the Preparer's recorded response and rechecks, plus the run's recorded rule-based versus agentic comparison.
  - Removed from the page: "Found during later review", the incident references and the human-agreement caption.
  - A preference is labelled as separate from the factual review: it does not make a pair factually acceptable or
    approved for submission.
- **Evaluation page.** It now has a static explanation (what is evaluated, metrics and baseline, published results,
  limitations, measured live costs) and one dynamic section: the selected run's recorded comparison.
  - Removed from the page: the incident catalogue, the "misses" tables and the safeguard-experiment panels. They
    remain in `docs/incident_log.md` and the evidence folders.
  - No accuracy or superiority is claimed.
- **One comparison component** (`comparison_view`) is used on Preparer, Judge and Evaluation.
  - It shows both pairs: the released package, or else the latest drafts labelled "Unreleased", plus the baseline.
  - It shows the recorded preference (tie and neither included), reasons, factual concerns and cost. The preference
    stays hidden until revealed (one shared setting per run).
  - It states plainly when no comparison was generated or the reviewer was not requested.
  - It reads saved files only. The human-feedback form appears once, on Preparer.
- **Scout page.** It shows only the run's own recorded stop reason; the INC-009 note is removed.
- **Saved packages with a known claim problem** (Dana's Flexport package; the M2 demo run) show "Review this claim
  before using the document (…)". The specific claim is available under "What to check", with no incident ID and no
  attribution to the Judge.
  - The run's own Judge verdict is unchanged.
  - Current dispositions, corrections and saved answers are unchanged.
- Developer records (`story.KNOWN_JUDGE_MISSES`, `story.KNOWN_RUN_ISSUES`, the incident log) are kept, not
  rewritten.
- Older runs without a recorded selection still say "not recorded"; no reasons are invented.

## Experiment review workspace
- **Data.** A byte-identical copy (SHA-256 per file) of the isolated data root in which the two live Samwise
  preparations ran. It sits under `runs/review/samwise-experiments-20261128/` (gitignored), and the original is
  untouched.
  - Contents: both runs' traces, all draft versions and renders, plans, recorded reviews and baselines.
  - Comparison records: "not requested".
- **Bridge.** No new loader was needed: the app already reads this root. The only addition is a labelled mode: when
  `AIAPPLY_REVIEW_WORKSPACE` is set, the page and the sign-in screen show "EXPERIMENT REVIEW WORKSPACE" with the
  given description, stating that paid execution is off and nothing there is a real application.
- **Launch.** It is started with no key, no `.env`, paid execution off, and port 8502.

## Verification
- Tests: `tests/test_review_separation.py` (7) and updated `tests/test_app.py`. Full offline suite: 516 OK.
- Chrome on the review workspace: desktop 26/26 and phone 22/22.
  - Both runs open, showing "Stopped at the spending limit / No application was saved", the plan, unreleased
    drafts, and recorded reviews without audit sections.
  - The Judge and Evaluation pages show the same "not requested" record. There is no prepared application.
  - Downloaded drafts and baselines are byte-identical to the saved files.
- Chrome on a disposable copy of the normal data (password changed on the copy only): 12/12.
  - Dana's package shows the short notice, with details on demand.
  - Renata's recorded comparison is hidden first, then shows the same preference and reasons on Judge and
    Evaluation.
  - Dana's run shows "No comparison was generated".
- Spending ledgers before and after browsing: unchanged (225 requests, $1.007076; review root 8 rows, $0).
