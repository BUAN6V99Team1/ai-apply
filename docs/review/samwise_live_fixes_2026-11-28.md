# Fixes for the defects exposed by the live Samwise preparations (2026-11-28, offline)

No model calls, no discovery, no live preparation; paid execution OFF. The saved runs
(`evidence/experiments/samwise-live-preparations-20261128/`) are read, never changed. Every check below is a
**software check**. Whether a live model now drafts or reviews qualifications correctly is a **semantic judgment
that still needs a live test**.

## 1. Budget setup
- **Fix:** the harness (`evals/samwise_live/run_live_preparations.py`) now uses one shared $0.25 cap, as authorized.
  There is no per-attempt split. Shared accounting, conservative reservations and account/application limits are
  unchanged.
- **Regression** (`tests/test_saved_run_fixes.py::TestSharedCap`):
  - With the $0.125 split, both observed Judge refusals are reproduced exactly: $0.0645 needed with $0.0402 left,
    and $0.0661 needed with $0.0601 left.
  - With the shared cap, the same two requests could be reserved at those two points: $0.165 left after attempt 1,
    and $0.100 left after both attempts' recorded spend.
  - This does **not** show what finishing either attempt would have cost; further reviews and revisions are
    unknown.
- **Status:** no authorization carries forward, and neither experiment is resumed.

## 2. Checks before a paid review; posting context
- **Release checks before the review:** `request_review` now runs the same plan and citation checks that release
  applies. If a pair already fails them, no Judge call is made and no review is counted.
- **Replayed on the saved runs** (`evals/samwise_live/replay_2026-11-28.json`):
  - The analytics review ($0.017806; CLEAR) and the production review ($0.022031; INVALID) would both have been
    refused before purchase.
  - Analytics: the pair cited Pinecrest lines its plan did not list. Production: the résumé cited a skills group
    (`skill-08`) absent from the plan.
- **Exact-version review is kept.** The Judge receives each passage's cited refs (`writer_cited_refs`), so a
  citation-only change alters the Judge-visible input. Reuse is therefore never permitted, and a fresh review stays
  required.
- **Posting supplied with the handoff:**
  - The Preparer's opening now includes the posting: its text and the listing's title, employer and location, with
    provenance. It is recorded as a workflow event (`posting_supplied`).
  - This removes the "read the posting before queuing" failure without prescribing the tool sequence.

## 3. A truthful selection plan
- **Line decisions:**
  - A record whose lines the documents cite individually must be decided line by line in the latest plan.
  - Every selectable line of such a record (location and date lines are context) needs include, condense or omit,
    with a short reason.
  - A whole record can still be left out with one entry.
  - The representation is unchanged: one ref, a decision and a reason per entry, with no repeated source text.
  - Plan versions and their changes are kept.
- **Existing rules kept:** cited lines must be planned for use, and a parent record cannot bypass a line decision.
  An included item need not appear word for word; condensing and combining supported evidence remain legitimate.
- **UI:** "Evidence selected for this job" now separates evidence planned for use, evidence cited (in the released
  documents, or else "in the latest drafts (not released)"), evidence left out, and evidence planned but not cited.
- **Replay of the saved plans** (no reasons invented for anything the model left out):
  - Analytics plan-v2 would be refused (Pinecrest lines 3, 4, 5, 8 and 9 undecided).
  - All four saved review requests cite individual lines of records that their plans decide only as a whole, so
    each would now be refused before review.

## 4. Material qualifications
- **Baseline:**
  - An education or certification record's dated first line ("University of Texas at Dallas; expected 2026") is now
    the entry's subheading, so it is never dropped. Rendered and inspected.
  - A project entry keeps its line saying the data was generated, created or simulated.
  - Version `baseline-rules-2026-11-30b`.
- **Agent instructions (Preparer and Judge):**
  - These are four qualifications: degrees in progress, generated/simulated/created datasets, project analysis
    versus workplace implementation, and proposals versus realized results.
  - Each must stay clear wherever dropping it materially changes the claim, including summaries and cover letters.
  - A heading or nearby context is enough, and ordinary phrasing and faithful paraphrase stay acceptable.
  - The Judge checks claims against the whole cited record, as blocking `missing_qualifier` findings. Policy
    `material-2026-11-28b`.
- **Regression cases** (`evals/samwise_live/qualification_cases_2026-11-28.json`):
  - 5 misleading or borderline passages and 4 truthful contrasts, as exact spans from the saved drafts.
  - Labels are developer-authored, for a future live test.
  - An exact quote, or a qualifier somewhere in the evidence, is never treated as proof.

## 5. Judge input completeness
- **Fix:** the Judge's input now carries the posting's title, employer and **location**, marked as the listing's
  authoritative fields, alongside its text.
- **The Dallas review, replayed:**
  - It was **structurally invalid** because the Judge listed coverage for cover-letter paragraph 3 twice; code
    validation rejected the whole review, so its finding was never accepted.
  - Its concern was **factually mistaken**: the listing's location is "Dallas, TX", but the Judge's input then
    contained only the posting text, which never says Dallas.
  - The historical review is unchanged.

## Verification
- **Tests:** `tests/test_saved_run_fixes.py` (12 tests; 8 of the first 11 fail on the previous code, while the other
  3 document facts) and the updated `tests/test_samwise_selection.py`. Full offline suite: 509 tests OK.
- **Browser (Chrome):** the two saved live runs served from their own isolated data root (browse only). "Planned /
  cited in the latest drafts (not released) / left out" displays correctly on desktop (5/5) and phone (5/5).
- **Baseline:** the analytics baseline résumé rendered and inspected (2 pages; "expected 2026" under the M.S.;
  completion lines under the other degrees).

## Cost impact (no new model calls; estimates at 4 characters per token)
- Preparer instructions: +783 characters (about 195 tokens) per request, mostly cached.
- Posting in the handoff: about 265 tokens per request, mostly cached. It previously arrived only if the model read
  the posting.
- Judge instructions and input: about +210 tokens of instructions and about +40 tokens of posting metadata per
  review.
- Line-complete plans: for the saved citations, about 42 (analytics) and 46 (production) line entries, about
  1,600-1,700 extra output tokens per plan version (about $0.007-0.008), within the 4,000-token output cap.
- Savings: no review is bought for a pair that fails the release checks. In the saved runs that would have avoided
  $0.039837 of Judge spend.

## Remaining model-quality limitations (need a live test)
- Whether the live Preparer keeps the four qualifications in summaries and letters, and whether the live Judge
  flags them when it does not.
- Whether line-complete plans are written reliably without excessive output or extra revision cycles.
- Strong evidence omitted and weak evidence retained (for example the completed M.S. in Systems Engineering, and
  website tools in a production résumé) are judgment issues, not software checks.
- The baseline summary still reads "Research & Analytics Office — Data Scientist at …" and lists all skill groups;
  this was not in scope.

## Smallest useful live test (not run; needs authorization)
- **What:** rerun only the production preparation (the posting with both the qualification and the Dallas issues)
  under a shared $0.15 cap, with the same isolated harness, baseline, and no comparator.
- **What to observe:**
  - whether the plan is line-complete;
  - whether the posting context removes the read failure;
  - whether the summary and letter keep "generated dataset" for the SPC project;
  - whether the Judge flags it if not, and whether it still raises a location finding;
  - the actual cost.
- **Second step:** the analytics posting (the expected-degree case) can follow if that run is informative.
