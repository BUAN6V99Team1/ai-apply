# Review layout, Memory usage, a malformed Judge reference, and a repeated comparison failure (INC-022, 2026-12-02)

The live runs named here are kept as recorded. Their run files are personal run data and are not in Git. The
committed tests use fictional profiles and reproduce the recorded shapes.

## 1. Priya Raman, Supply Chain Engineer at Formlabs (`prep-20261202T001519Z-643b79`)

- **What happened:** review 1 was invalid. Its only finding cited
  `"pv-91fa0825f6470e0f:job-01; pv-91fa0825f6470e0f:job-02"`, and its quote joined two quotes with "; ".
- **Why:** the finding format had one `evidence_ref` string and one `source_quote` string. The claim (a "supply
  chain" background) rested on two records, and the format had no way to cite two, so the model joined them. The
  joined string never resolves.
- **Recovery:** it worked as designed.
  - Review 2 corrected the output and validly blocked the unsupported wording.
  - The Preparer wrote résumé v2, and review 3 passed résumé v2 and cover letter v1.
  - Review 1's rejected findings were withheld from the Preparer (the INC-021 rule).
- **Kept as recorded:** the run's files have the same SHA-256 before and after this work.

**Changes:**

- **Review format `evidence-list-2026-12-02`:** each finding has `evidence`, a list of `{ref, quote}` entries. Each
  entry holds one record and a quote from that record. The instructions say never to join two refs in one string.
- **Validation:**
  - every entry's ref must resolve in this candidate's profile version or the run's saved-answer snapshot;
  - each quote must occur in its own record;
  - a ref that names several records (`;`, `,`, `and`, spaces) is rejected with the fix ("give each record as its
    own entry"). Coverage refs get the same check;
  - nothing is split or guessed, and an unsupported finding is never accepted.
- **Earlier reviews:** recorded reviews and scripted fixtures in the old single-ref format are still read and
  validated.
- **The Judge page:**
  - an invalid review now says why in plain words, for example "The review had an incorrectly formatted evidence
    reference (several records joined into one), so it couldn't be used";
  - it then says whether the bounded correction recovered, for example "Recovery succeeded: Review 2 was a valid
    review of the same documents";
  - the raw validation errors are under Technical details.

## 2. Samwise Gamgee, Data Scientist at Waymo (`prep-20261202T002006Z-87bd1d`)

Both attempts compared the same exact documents: résumé v2 (`b724832c492787c6`), cover letter v1
(`2fb62c1a7e9b6650`), and the rule-based pair (`97337c778420808c`, `fa803d4dfd416499`). Both used the mapping
A = rule-based, B = AI Apply. The validation text was the same passages that were sent.

| Attempt | When | What the reviewer returned | Why it was rejected |
|---|---|---|---|
| 1 | During preparation | Verdicts and reasons, but **empty example lists** | "examples must list one to 4 excerpts" |
| 2 | "Run the comparison again" | Six examples, all labelled B | Every excerpt was copied **exactly**, but **wrapped in literal quotation marks** (`"\"Build and maintain…\""`) |

- **Cause of attempt 2's failure:** after removing the wrapping quotes, all six excerpts occur verbatim in side B.
  None occurs in side A. There was no wrong-side attribution, no changed mapping, no stale version, no paraphrase
  and no invented quote.
- **What made it worse:** the retry's correction message only repeated "exact excerpt copied", which the model
  answered by quoting.

**Changes:**

- **Matching:** ignores quotation marks or ellipses wrapped around a whole excerpt, as well as whitespace, typographic
  quotes and dashes. Any other difference is still rejected.
- **Wrong side:** an excerpt found only in the other side's document is reported as mislabelled, never relabelled.
- **Locations:** examples now name their passage (`location`, output format `per-document-2026-12-02`).
- **Correction notes:** these are specific to the problems found (for example "as plain text: do not add quotation
  marks").
- **Per-attempt record:** each attempt records the content hashes of exactly what was compared as A and B (`sides`).
- **Retry checks:** a retry refuses, with no request, if the saved files no longer hash to their recorded versions.
- **Attempt history:** earlier attempts are listed under Technical details.

**Recovery (live account, normal comparison-only action):**

- `Workspace.retry_comparison` completed on attempt 3: 1 request, $0.014622, $0 uncertain.
- The reviewer returned plain excerpts with locations, four per document, from both sides.
- It preferred AI Apply for both documents.
- The package and rule-based files are byte-identical. The rejected attempt 2 is kept as
  `comparison-attempt-2.json`.

## 3. Memory usage labels

- **What the old counts measured:**
  - "Given to an agent as context in N runs" counted the runs that have a `memory_uses` row, meaning the answer was
    in an agent's input.
  - Explicit citations counted only detailed Scout assessments (`candidate_confirmed`). Light discovery decisions
    that cite an `ae:` ref were missed.
  - Automatic, no-model applications were not shown at all.
- **The blanket statement was wrong:** "every answered question is supplied to the agents in later runs" is not
  true.
  - The Scout receives answers only when it looks up the candidate's evidence or a job's history.
  - Each lookup carries at most 12 active answers. This job's own answers come first, then the most related.
  - Replaced, unconfirmed and job-only legacy answers are excluded.

**The new labels** come from records only and are shown per answer, with links to the job or documents:

- **Requirement confirmed by your answer** (shown as "Applied automatically" before the 2026-12-02 wording change):
  from the `answer applied (no model call)` corrections. New ones record the answer IDs; older ones are matched by the
  exact quoted question. "Moved into Matches" is shown only when the recorded disposition is `recommended`.
- **Cited:** from accepted decisions that cite the answer (detailed or discovery) and from current documents that
  cite it.
- **Shared:** "Shared with the Scout in 1 run." Without a citation it adds "No explicit citation recorded". It never
  says "ignored" or "relied on".
- **Available:** saved and available, not yet shared.

**The uploaded profile's two saved answers:**

- **A travel condition (Anduril):** cited by the Scout in its recheck decision.
- **A required condition of a Databricks posting:** requirement confirmed by the answer. It was also shared with
  the Scout in 1 run, with no explicit citation.

## 4. Layout

**The Preparer page keeps:**

- the application result with its downloads;
- the evidence plan and document usage;
- the decision trace, which still shows requesting reviews and responding to them;
- the draft versions.

It gains a one-line "Review and comparison" summary with **View review and comparison**. The link opens the Judge
page for the same candidate and run.

**The Judge page now has:**

- the Feedback and revision paragraph, above the reviews;
- **Final checks**, the posting availability check;
- the complete comparison, shown only here: both downloads, verdicts, examples, factual concerns, status, the retry,
  exact versions and attempts.

## Verification

- **Offline:**
  - `tests/test_review_reliability.py` (19): several refs, joined refs in both formats, nonexistent and
    other-candidate refs, quotes from the wrong record, and joined coverage refs. It also replays the invalid →
    corrected → revised → passed sequence, scripted, with release;
  - both blind orders, harmless normalization versus changed and invented excerpts, and wrong side reported;
  - the recorded Waymo shape;
  - the exact-version retry, which refuses changed files and does not rerun a completed comparison;
  - the automatic, citation and shared labels.
- **Updated existing tests:** `test_app`, `test_judge`, `test_review_recovery` and `test_review_separation`.
- **Saved responses:** on the recorded outputs, attempt 1 is still invalid (no examples) and attempt 2 now validates.
  With the mapping swapped, attempt 2 is rejected as mislabelled.
- **Browser** (isolated copy of the data, paid off): desktop 26/26, phone 26/26.
  - Priya Preparer → link → Judge (the same run, recovery shown);
  - Samwise Waymo comparison completed;
  - Sathya Memory labels.
- **Real model:** the one comparison-only recovery above, $0.014622 of the $0.25 authorized.
