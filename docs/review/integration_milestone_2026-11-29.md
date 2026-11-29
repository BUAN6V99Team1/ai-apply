# Final integration milestone (2026-11-29)

Part 1 (offline) is complete and committed before any paid call. Part 2 (one real Samwise discovery in the normal
workspace) is reported in its own section once it has run.

## Part 1: offline implementation and verification

No model calls, no discovery and no preparation in this part; paid execution was OFF throughout. Historical traces,
artifacts and spending records are unchanged.

### A. Language for people
- **Statuses.** Recorded run statuses are translated: a budget stop reads "Preparation stopped before the next review
  because it would exceed this run's spending limit." The exact reservation figures move to a collapsed "Spending
  details".
- **Unfinished work.** An unfinished review shows "Review didn't finish". Incomplete runs say "Your application isn't
  ready yet" and keep their drafts visibly unreleased.
- **Wording.** "your experience" replaces "the candidate's evidence"/"evidence records". Repeated caveats are reduced.
  "Returned/Check" badges and decision labels are plain.
- **Technical details.** Raw review-validation messages, rule identifiers, scores, tool names, IDs, blind order and
  spending figures sit under collapsed Technical details.
- **Recorded text.** Model-facing text shown in the main view (refusal messages, reasons) has internal names
  translated: field indices become "requirement 2", snake_case becomes words, and saved-answer IDs are dropped. The
  recorded originals are unchanged in the traces.

### B. One evidence section
- **The section.** "Included in your documents" (a released package) or "Included in the latest drafts" (an
  incomplete run) lists what the selected document versions actually refer to. The versions come from the package
  manifest, else the latest saved drafts. Entries are grouped under their job or project, with each referenced
  accomplishment line visible.
- **Each item.** It shows the information used, the source ("Candidate profile" / "Saved answer"), where it appears
  (résumé, cover letter or both), and the Preparer's recorded reason.
  - A line-level reason is shown only for that line.
  - A whole-entry reason is shown only as "Why this entry".
  - An entry the documents use as a whole shows the passages that use it.
  - Runs without recorded plans say so; no reason is reconstructed.
- **Removed.** The Included/Condensed/Left-out columns, cited/not-cited badges and mixed-unit counts are gone. The full
  plan, omissions and plan history are under Technical details.
- **Limits of the list.** It notes that a reference doesn't prove support (the Judge reviews that).

### C. Saved answers
- **Display.** A saved answer always appears with its question beside it, so a bare "yes" never stands alone. The
  limit and version come from the run's own snapshot (`preparer-1/additional_evidence.json`), never today's answers.
- **Instructions.** The Preparer's instructions add: rewording must not widen meaning (work authorization is not
  citizenship; relocation is not travel; a proposal is not an implementation), and sensitive eligibility details are
  not included merely because they are available.
- **Pipeline.** Same-version delivery to the Scout, Preparer, Judge, rule-based version and comparison reviewer was
  already covered end to end (`tests/test_renata_selection.py::TestSavedAnswersEndToEnd`, scripted). It is unchanged
  and still passes.

### D. Comparison rubric `compare-2026-11-29` (output `per-document-2026-11-29`)
- **Separate verdicts.** The résumés and the cover letters are compared separately. Each gets a preference (A, B,
  tie, neither acceptable), one to three plain reasons, and one to four examples quoting that side's document.
- **Criteria.** Factual faithfulness, job relevance, evidence selection, readability, natural language and flow,
  concision, and editing needed.
- **Software checks.** Score ranges, excerpts that must occur in the named document, and a preferred side that must be
  factually acceptable (neither acceptable only when both fail; a tie only when both pass). The aptness of a reason is
  not machine-checkable.
- **Unchanged.** Still one blinded call with a recorded random order. Factual acceptability stays separate from
  preference, and nothing is released, substituted or submitted.
- **Old records.** Records made with `compare-2026-11-28` keep their single pair-level verdict and are labelled "one
  verdict for both documents"; nothing is re-split.
- **Display.** One component on Preparer, Judge and Evaluation. The verdict stays hidden until revealed, and you can
  record your own per-document view first.

### E. Evaluation
- **Explanations.** Adds "How the rule-based version works", checked against `aiapply/baseline.py`: matching weights,
  selection rules, verbatim wording and the fixed letter template, conservative saved-answer use, and page fitting. It
  also adds an equally plain "How AI Apply writes its version" and "The practical difference", with no claim of
  general superiority.
- **Layout.** The page stays static except the selected run's recorded comparison.

### F. Experiment presentation
- **Labels.** "Scripted" (with what was scripted), "Live model" and "Fictional job posting" (fixture boards) now
  appear on the Scout, Preparer and Judge pages. The Samwise experiments show a scripted Scout setup, a live Preparer
  and Judge, and fictional postings.
- **"Recommended 'None' at None".** Newer Scout results are compact; the story now names the job from the run and
  reads the Scout's own recorded call. This also fixes "The Scout's decision for this job isn't recorded".
- **Other fixes.** The raw `not_completed` label is gone. "No revision was saved after this feedback" became an exact
  account of what was saved after each review ("Afterwards the Preparer saved Cover letter v2"). An unfinished review
  is no longer called a software refusal.
- **Crash found in the browser and fixed.** The fictional-posting check crashed on older runs whose events store plain
  text results. It is fixed, and a test was added.

### G. Verification
- **Tests.** The full offline suite passes. New tests: `test_baseline_comparison` (per-document verdicts, excerpt
  validation) and `test_review_separation::TestRunLabels`. Updated wording assertions are in `test_app`,
  `test_story` and `test_review_separation`.
- **Browser** (Chrome, desktop 1280 px and phone 393 px; isolated data only):
  - **Fixture root** (scripted preparations; 42/42 on each size): AI Apply preferred, rule-based preferred, tie, neither
    acceptable, mixed per document, an invalid comparison, a review unusable on every attempt, and a saved answer cited
    in a cover letter with its question, answer and limit. Preparer, Judge and Evaluation show identical per-document
    verdicts.
  - **Samwise review workspace and a disposable copy of the normal data** (password changed on the copy only; 25/25 on
    each size):
    - labels, "not ready" wording, the saved-revision account, and "not compared";
    - Dana's older run without recorded reasons;
    - Renata's record-level plan, with reasons shown per entry only;
    - the earlier pair-level verdict;
    - the corrected package's short notice.
- **Output limits** (complete representative responses, not increments):
  - **Preparer plan.** A complete line-by-line Samwise plan measured about 3,000–3,300 output tokens for 64–68 entries
    (3.7 characters per token, from saved live calls). With a reasoning allowance it did not fit reliably in 4,000.
    The Preparer cap is now 6,000; observed reasoning per Preparer call so far is at most 164 tokens.
  - **Comparison.** Complete v2 output is estimated at about four times the observed v1 output (323 tokens including
    136 reasoning), about 1,300 tokens; the cap is 4,000 (was 2,000).
  - **Incomplete output.** An incomplete response is still never acted on; it is recorded as invalid.

### Cost impact
- **Calls.** No new model calls.
- **Preparer reservations.** The worst-case reservation per Preparer request rises by 2,000 output tokens × $4.50/M
  = $0.009. Actual cost changes only if the output is used. The instructions grow by about 90 tokens per request,
  mostly cached.
- **Comparison.** Its reservation rises by $0.009. Expected actual output rises by about 1,000 tokens (about $0.0045)
  for the per-document verdicts.
- **Safeguards.** Unchanged: the same ledger, reservations, allowances and per-run caps.

### Still limited
- The language pass covers the run, job, memory and evaluation views. Some model-written reasons are shown verbatim
  (in quotes) and may contain the model's own terms.
- Whether reasons and examples are apt is a model-quality question; the software checks only structure and quotations.
- Fixture verifications use scripted outputs; they test the display and mechanics, not model quality.

## Part 2: one real Samwise discovery (normal account, 2026-11-29)

### Run
- **What ran.** `Workspace.find_jobs` (the Find jobs path) on the built-in, fictionalized Samwise Gamgee profile in the
  normal account. It searched real Greenhouse/Lever boards with live Scout decisions (`gpt-5.4-mini`). Run
  `search-20261129T180234Z-964e0b`.
- **Procedure.** No other app process was running. Databases were backed up first. Test doubles were off, paid
  execution was off before the run, and there were no open reservations. Paid execution was turned on only inside
  `try` and off in `finally`. There was no extra per-run cap (the journey's $0.25 discovery share applied) and no
  retry.

### Outcome
- **Spend.** 31 requests; $0.130291 known, $0 uncertain. After the run, paid execution was off, there were no open
  reservations, and earlier ledger rows and run files were byte-identical.
- **Boards.** 5,726 listings were fetched from 24 boards (no model); 610 were excluded as outside the U.S. The Scout
  received 9 batches and read 10 postings in full.
- **Decisions.** 0 recommended; 2 questions; 8 skipped (each skip names undocumented required items, such as years of
  experience, specific platforms or standards).
- **Stop.** The Scout ended the search itself (`model_finished`) with $0.119709 of its share unused and 523 promising
  listings not reviewed. Its recorded reason: the remaining postings "would require additional reading or candidate
  answers beyond the current budget, and no recommendations can be supported yet".
- **Pending questions (genuine; not answered for Samwise):**
  1. Oscar Health, Senior Data Scientist, Oswell: "Did you have at least 3 years of professional work experience using
     SQL, R, and/or Python to query, manipulate, and analyze data?"
  2. Anduril Industries, Manufacturing Process Engineer, Supply Chain Material Flow: "Did your past work include 3+
     years in a high-rate manufacturing or supply chain environment where complex mechanical and/or electrical
     assemblies were being built?"

### Observations (not changed)
- The shortlist the Scout chose from was dominated by senior roles: 8 of the 10 postings it read have "Senior" in the
  title.
- The Scout stopped with budget remaining, judging further reading unaffordable. Neither observation is evaluated.
