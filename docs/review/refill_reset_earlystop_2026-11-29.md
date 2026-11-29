# Refill to 10 active matches, profile reset, Samwise's answers, and the early stop (2026-11-29)

Part 1 (offline) is committed before any paid call. Part 2 (the bounded live reassessment and continuation) is
reported in its own section once it has run.

## The early stop of `search-20261129T180234Z-964e0b` (diagnosis from saved records; no model calls)

**What the Scout saw.**
- **Inputs.** One opening message (date, profile version, target of 10 recommendations, a pool of 652 postings, the
  search preference). Then 9 `next_candidates` batches of 12 summaries each (108 offered), 10 full postings, and the
  profile.
- **No budget figure.** No input ever contained a budget or cost figure. The only "budget"/"cost" text it saw was
  inside posting descriptions.
- **Batches.** Each batch reported `eligible_recommendations_so_far: 0, target: 10`.

**What it did.**
- **Pattern.** In every batch it read one posting, recorded one decision, then asked for the next batch. It read 10
  postings: 8 skipped, 2 questions.
- **Its stop.** It called `finish_search` with reason `other`, saying the remaining postings "would require
  additional reading or candidate answers beyond the current budget".
- **The facts at that point.** No budget refusal had happened. $0.119709 of the $0.25 share was left; recent requests
  cost about $0.002–0.011 each, with reservations of about $0.03–0.04.

### Causes
1. **Concrete defect: the instructions referred to a budget the Scout could not observe.**
   - "Keep investigating … while … the budget allows" was in the instructions, but no tool reported the budget, so
     the model guessed.
   - The finish was accepted as a voluntary stop, and the Scout page then quoted the budget claim without saying no
     limit had been reached.
2. **Concrete defect in the ranking explanations.** `_why` joined plain-text components character by character, so
   the Scout saw "generic: h, e, l, d, , r, o, l, e …" in batch 9. This garbled the signal it was given; it is
   unclear whether it changed any choice.
3. **Seniority not judged by role.**
   - The ranker compared a title's level with the highest level held in any role. "Senior Data Scientist" was
     therefore judged against Samwise's engineering levels, not against his months as a data scientist.
   - It did not boost senior titles: the batches offered many non-senior roles (Manufacturing Engineer I/II, Material
     Flow Engineer, Production Planner, Production Associate).
   - The Scout chose to read senior titles (8 of 10) and passed over the non-senior ones it was offered. That choice
     was the model's.
4. **Target versus assessments (uncertain).** The Scout stopped after exactly 10 assessments with a target of 10
   recommendations. The records cannot prove it confused the two; the coincidence is noted, not asserted.

### Fixes (smallest general changes)
- **Budget in `next_candidates`.** It now reports the real remaining budget from the ledger-backed budget object: what
  is left, recent cost and reservation, and about how many more requests fit.
- **`budget_low` finish reason.** `finish_search` gains `budget_low`, which is accepted only when that report shows
  too little left for another read and decision (an estimate of fewer than 2 requests at the recent reservation size;
  a heuristic, not a ledger refusal); otherwise it is refused with the figures. A voluntary stop for any real reason
  is still accepted.
- **Instructions.** They say not to estimate the budget, and that the target counts eligible recommendations, not
  assessments.
- **Scout page.** A voluntary stop now adds "No spending limit stopped this search: $X of its budget was still
  available when the Scout chose to end it."
- **Ranking explanations.** Text components are kept whole.
- **Seniority by role.** A senior/staff/lead/principal title in a role the candidate has held for under 3 years ranks
  lower (−2). A role held for years is not penalized, so Samwise's senior production and manufacturing engineering
  titles (about seven years as an engineer) are unaffected.
- Nothing forces the Scout to spend the remainder, and the ranker is not tuned to any employer.

## Staleness after saved answers
- **Over-broad rule.** The cross-job rule (an answer is relevant to a job when its question shares two keywords with
  one of the job's unresolved required items) matched on filler words. Oscar's Senior Data Scientist, Fraud was marked
  stale by the manufacturing answer through "data" and "include" (from "Did your past work include …").
- **Fix.** Filler words (`include`, `where`, `past`, …) are now stop words.
- **Result on Samwise's data.** Four jobs are flagged:
  - the two answered jobs;
  - two manufacturing roles whose unresolved requirements genuinely share the assembly or manufacturing-environment
    wording (Relativity Senior Manufacturing Test Engineer; Anduril Manufacturing Engineer, Avionics).

## Jobs refill to 10 active matches
- **One definition** (`live.is_active_match`): recommended now, and not prepared, dismissed or waiting on an answer.
  Questions, held jobs, dismissed jobs and prepared applications never count.
- **How the target is set.**
  - The session target is the list target minus the active matches. No search is needed at 10 or more: `find_jobs`,
    `continue_search` and `start_new_session` refuse before anything is built or charged.
  - A focused reassessment of one answered job is still allowed.
  - Restoring a dismissed job can take the list above 10; nothing is hidden or deleted.
- **Unchanged.** Reuse, invalidation, offered-not-assessed handling and the explicit new-session confirmation.
- **UI.** "Find up to N more", "Your list holds up to 10 matches; you have K", and "You have K active matches, so no
  search is needed".

## Job lifecycle
- **Tabs.** Matches, Needs your answer, Needs attention (held jobs and unfinished preparations, with drafts), Prepared,
  Dismissed. "Mark as applied" remains the only way to record applying; prepared is never called applied.
- **Dismiss and restore.** They write to the job's history (`job_events`), shown under History as "Your actions on
  jobs" together with prepared, approved and applied events. Restore keeps the job's identity and history and returns
  it to wherever its current state puts it; it never makes an ineligible job a match.

## Reset this profile's activity
- **Where.** Jobs → View profile → "Reset this profile's activity". It requires the exact profile name and states
  what is removed and kept. It is refused while a search runs, a request is unsettled, or a preparation reservation is
  active. A repeated click is safe (`request_id`).
- **Removed** (one database transaction for this profile only):
  - runs and their files;
  - jobs, job history and dismissals;
  - assessments and corrections, and review flags;
  - questions, answers, their revisions, uses, links and evidence metadata;
  - prepared and superseded packages and preparation reservations;
  - comparison feedback, discovery locks, and the profile's cached rule-based documents.
- **Kept:**
  - the profile, its versions and the uploaded originals;
  - other profiles, account settings and search preferences;
  - the whole spending ledger (app database) and this profile's spending mirror (`spend`).
- **Session.** The open search session is closed first, with its unused allowance recorded as unused and nothing
  transferred. A later search starts through Find jobs as usual, within the remaining balances.
- **Audit references left internally.** Ledger rows keep their run IDs, journeys keep the profile ID, and a
  `profile_resets` row records what was removed and which sessions were closed.
- **Failure handling.** Files are moved aside first and deleted only after the transaction commits; if it fails, they
  are moved back. Leftovers from an interrupted reset are removed by the next reset.
- **Tests.** Verified on isolated data, including in the browser on a fixture copy (Renata reset; Dana untouched).
  **Samwise and the live data were not reset.**

## Samwise's saved answers (from the application's records)
- **Ownership.** Both answers belong only to `samwise-gamgee`. Each is attached to its full question; they were
  answered on 2026-11-29, are active, have no limit, and have no links to other jobs. The uploaded profile version is
  unchanged.
- **What the Scout receives.** The snapshot gives it each answer verbatim as "Question: … / Answer: …". This
  includes the Oscar answer ("… python throughout my educational and professional work experience …") and the Anduril
  answer that begins "No." with its explanation of designing and setting up the line.
- **Resume note.** The note for reassessing an answered job now says to read the answer exactly as written, together
  with the dated records. The decision stays the model's.
- **Same snapshot downstream.** The fixed answer snapshot is shared by the Preparer, Judge, rule-based version and
  comparison. This is covered by the existing end-to-end test (`test_renata_selection`) and unchanged.

## Verification (offline)
- **Tests.** `tests/test_refill_reset.py` (15) covers:
  - refill at 0, 5, 10 and more than 10 active matches;
  - dismiss and restore;
  - an ineligible restore;
  - prepared and failed transitions;
  - reset scope, preservation, repeated requests, refusal while running, and rollback;
  - `budget_low` and the budget facts;
  - explanations, seniority by role, and filler words.
  
  Updated `test_app` wording. Full suite OK.
- **Browser** (desktop and phone):
  - **Fixture copy:** tabs, refill wording, dismiss and restore in History, the reset panel, and a fixture-only
    reset.
  - **Disposable copy of the normal data:** Samwise's two answered jobs, Memory with full questions and answers, and
    the Reset location.

## Cost impact
- **Calls.** No new model calls.
- **Tokens.** `next_candidates` results carry a small budget block (about 60 tokens). The instructions grow by about
  80 tokens, cached.

## Part 2: bounded live reassessment and continuation (run once, 2026-11-29)

### Run
- **Procedure.** No other app process was running; databases were backed up first. Paid execution was on only inside
  `try` and off in `finally`. Everything ran in the existing journey's discovery phase, starting from $0.119709, with
  no new session, cap or retry.
- **Spend.** 23 requests; $0.075423 known, $0 uncertain. $0.044286 of the discovery share is left. Milestone discovery
  total: $0.205714 over 54 requests.
- **After.** Paid execution is off and no reservations are open. Earlier ledger rows, earlier run files, the profile
  and both answers are unchanged.

### Results
- **Oscar reassessment.** It stopped at the 8-step limit. It spent 4 steps finding the job because the reassessment
  could not open it by ID. Its one recommendation was refused for a support passage over 300 characters (a model error
  under an existing rule).
- **Anduril reassessment.** It stopped at the 8-step limit for the same reason. It read a different posting
  (Industrial Engineer, Supply Chain Material Flow). Its skip, which cited the saved answer, was refused because the
  validator did not accept answer references for a contradicted requirement.
- **Continuation.** The target was 10 because 0 matches were active. It stopped after 3 invalid actions: the same
  answer-reference refusal three times while recording a skip of the Anduril job.
- **Outcome.** No disposition was recorded in any of the three runs. Statuses are unchanged: 0 active matches, both
  answered jobs still waiting to be checked again, 8 skipped.

### Fixed offline afterwards (no rerun)
1. **Saved postings are opened by ID.** Reassessments receive the job's saved posting, and `check_history`,
   `read_posting` and the decision tools load a saved snapshot by ID without a board search.
2. **Answers can be cited for unmet requirements.** An answer supplied in the session can be cited for a contradicted
   or not-established requirement. Conflicting answers are refused, and a requirement an answer establishes stays
   `candidate_confirmed`.

Tests: `TestReassessmentDefectsFromTheLiveRun`. Evidence: `evidence/workspace/LIVE-samwise-reassess-continue-20261129/`.
