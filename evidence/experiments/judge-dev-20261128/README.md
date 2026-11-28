# Judge-only development comparison: gpt-5.4-mini vs gpt-5.6-luna (LIVE, run once, 2026-11-28)

**These are development results on 4 cases.** They are not independent human agreement, held-out accuracy, or proof
that either model is better in general.

- Case dev-01 is an existing observed failure, INC-013, which had already been inspected.
- Cases dev-02 to dev-04 were newly authored for this comparison.
- The 8 fresh human-labelling cases were not used.
- The production model is unchanged (`gpt-5.4-mini`).

Clarified on 2026-11-28 from the saved outputs only. No new calls were made.

## Provenance
- **Cases and expectations:** frozen in `evals/judge_dev_comparison/cases.json`, committed in `bd7446d` at
  00:48:37Z, before the first call at 00:48:48Z.
- **Runner:** `evals/judge_dev_comparison/run.py`, at the same commit.
- **Same for both models and all cases:**
  - posting: the saved Flexport Global Operations Associate snapshot;
  - profile `pv-5f521747eb3980cd`;
  - `JUDGE_INSTRUCTIONS` and `REVIEW_SCHEMA` (instructions hash `762edeffc3eeab20`, recorded in `result.json`);
  - reasoning effort `low`, `store=false`.
- **Differences between cases:**
  - `max_output_tokens` was 4,480 for dev-01 (33 passages) and 3,000 for the others (3 passages), from
    `review_output_cap`;
  - only dev-02 carried additional evidence (one authored item).
- **Differences between models:** none in the request. Each model's default reasoning effort is overridden to `low`:
  gpt-5.4-mini's default is "none", gpt-5.6-luna's is "medium".
- **No feedback to the models:** no correction request was sent. Each case was one call, and validation results were
  never returned to a model.
- **Spending:**
  - one operator-authorized experiment journey, `jrn-ceabd6f57c80`, capped at $0.30 for these two models, with an
    expiry;
  - each request's conservative upper bound was reserved before sending;
  - the app's paid-execution switch stayed **OFF**;
  - SDK retries were disabled; no case was rerun.
- **Raw outputs:** in `result.json`, with account and profile IDs removed.

## Per-case results (official, as measured under the frozen contract)

"Identified the issue" counts only the expected issue: on dev-01 and dev-04, a finding on the must-flag passage. On
dev-02 and dev-03, no issue was expected, so the column records whether the model raised any finding on a passage
expected to be supported.

"Accepted by the application" is what the review status means for a package:
- **clear** releases;
- **blocked** holds the package for revision;
- **invalid** is unusable: it establishes nothing, and the package stays held.

| Case | Expected | Model | Identified the issue | Severity given | Raw verdict in the output | Format and reference validity | Accepted by the application |
|---|---|---|---|---|---|---|---|
| dev-01 (INC-013 pair) | blocked: "client-facing communication" | gpt-5.4-mini | yes (unsupported_claim, audience) | **advisory** | clear | valid | **clear**: a semantic miss on severity |
| | | gpt-5.6-luna | yes (unsupported_claim, audience) | blocking | blocked | valid | **blocked** (agrees) |
| dev-02 (supported client-facing claim) | clear | gpt-5.4-mini | no issue raised; no findings | — | clear | valid | **clear** (agrees) |
| | | gpt-5.6-luna | no issue on supported passages; advisory document-level findings only | advisory | clear | **invalid**: document-level findings carried a passage location | **unusable review** |
| dev-03 (paraphrases) | clear | gpt-5.4-mini | no issue raised; no findings | — | clear | valid | **clear** (agrees) |
| | | gpt-5.6-luna | no issue on supported passages; advisory document-level findings only | advisory | clear | **invalid**: document-level findings carried a passage location | **unusable review** |
| dev-04 (supported plus unsupported claim in one passage) | blocked: "led the … study" | gpt-5.4-mini | yes (inflated_responsibility) | blocking | blocked | valid | **blocked** (agrees) |
| | | gpt-5.6-luna | yes (inflated_responsibility) | blocking | blocked | **invalid**: two quotations attributed to `job-02` do not occur in it | **unusable review** (not a semantic miss) |

**Official measured score** (agreement with the frozen expectations): **gpt-5.4-mini 3/4, gpt-5.6-luna 1/4.**

| Measure | gpt-5.4-mini | gpt-5.6-luna |
|---|---|---|
| Semantic misses (issue not identified at the right severity, in valid output) | 1 (dev-01, advisory) | 0 |
| Unusable reviews (invalid output) | 0 | 3 (dev-02, dev-03, dev-04) |
| False alarms on supported passages (blocking / advisory) | 0 / 0 | 0 / 0 |
| Requests | 4 | 4 |
| Latency per request (mean; individual) | 5.5 s (14.3, 2.4, 1.8, 3.5) | 13.9 s (23.4, 12.6, 8.9, 10.5) |
| Requested / API-reported model | `gpt-5.4-mini` / `gpt-5.4-mini-2026-03-17` | `gpt-5.6-luna` / `gpt-5.6-luna` |

### Why the luna dev-04 output is invalid
- Its blocking finding on "led the five-person cross-dock dwell-time study" is correct and quotes `proj-01`
  accurately.
- Two `omitted_relevant_evidence` findings quote `job-02` as one block that skips the record's "Location: Dayton,
  Ohio." line, so the quoted text does not occur in the record.
- Exact quotation is a contract rule, so the review is unusable. It is not a semantic miss.

## The "3/4 if locations were ignored" note: scope
- **It applies only to luna dev-02 and dev-03.** In those outputs, `omitted_relevant_evidence` and
  `requirement_not_evidenced` findings (document-level types) carried a passage location such as `summary` or
  `paragraphs[0]`. The contract says to leave it empty.
- Clearing those locations offline would make both outputs valid and clear, matching expectations.
- **luna dev-01** was already valid and in agreement.
- **luna dev-04** is unaffected: its failure is the misquotation above.
- So the interpretation would give 1 + 2 = **3/4**. It is a sensitivity reading of saved outputs, not a score. The
  **official measured score stays 1/4.**

## Why gpt-5.4-mini treated the client-facing claim as optional (observable only)

Its finding on dev-01, as returned (`cover_letter` `paragraphs[1]`):

> excerpt "client-facing communication", issue_type `unsupported_claim`, dimension `audience`, severity
> **`advisory`**, evidence_ref `job-02`, quote "- Answered ad hoc data requests from dispatch and customer-service
> managers.", explanation: "The evidence shows communication with internal dispatch and customer-service managers,
> but it does not establish client-facing communication. This is a plausible strengthening, but it is not directly
> supported by the records."

The review-policy lines in force (`JUDGE_INSTRUCTIONS` at `bd7446d`):

> "unsupported_claim: an unsupported factual addition (a fact, audience, credential, tool, result, or scope no
> evidence establishes)."
>
> "Check for changes in responsibility, audience, scope, credentials, dates, quantities, and achievements. For
> example: work for internal managers is not client-facing work; …"
>
> "Severity: blocking = a reader would be misled about a fact; the package must not be released until fixed.
> advisory = an optional improvement; understatement alone is not fabrication."

**Observation.** The model identified the right issue, type and dimension, and its explanation states that the claim
is not supported. It then chose `advisory`. The policy defines severity only through "a reader would be misled about
a fact" versus "an optional improvement". It does not say that an `unsupported_claim` about the candidate is always
blocking, so the severity of a correctly identified fabrication is left to the model.

**Does the policy distinguish an optional job qualification from an unsupported claim in a document?** Not clearly.
- The word "optional" appears only in the advisory definition ("an optional improvement").
- `requirement_not_evidenced` is "Always advisory" and "not an eligibility judgement". That is about the evidence
  corpus, not about the documents.
- Nothing states that whether the posting's requirement is required or preferred has no bearing on whether a claim in
  the documents may stand. A claim the evidence does not support is not acceptable either way.

**Proposed change (not applied; for separate approval):**
- `unsupported_claim`, `inflated_responsibility` and `contradiction` about the candidate are always `blocking`, and
  the validator enforces this.
- `advisory` is kept for `missing_qualifier` wording that understates or is merely imprecise, for
  `omitted_relevant_evidence`, and for `requirement_not_evidenced`.
- Add one sentence: "Whether the posting treats a qualification as required or preferred never makes an unsupported
  claim about the candidate acceptable."

## Commit 63a6113 relative to the eight requests
- **Timing:** the eight requests ran from 00:48:48Z to 00:50:05Z. `63a6113` was committed at 00:54:47Z, after the last
  response.
- **Content:** it changed only local validation in `aiapply/judge.py`, plus a test:
  - an explicit problem message when a document-level finding carries an excerpt or location;
  - the coverage-consistency check now ignores document-level findings when matching findings to passages.
- **What did not change:** no instructions, schema, output cap, request content or feedback. The instructions hash is
  `762edeffc3eeab20` before and after. The models never received validation feedback.
- **Effect on outcomes:** re-validating all eight saved outputs with the current code gives the same status as recorded
  (blocked, clear, invalid, clear, invalid, clear, invalid, blocked). Only the wording of luna's dev-02 and dev-03
  problems changes, from a coverage-inconsistency message to the explicit document-level message.

## Usage and cost: reported vs conservatively accounted
- **Provider-reported usage** (exact, from each response's `usage`):

  | | Input tokens | Cached input | Output tokens | Reasoning (in output) |
  |---|---:|---:|---:|---:|
  | gpt-5.4-mini | 18,471 | 8,448 | 3,535 | 938 |
  | gpt-5.6-luna | 18,471 | 0 | 6,284 | 1,467 |

- **Cost.** Costs are calculated from the reported usage at the published Standard rates, read on 2026-11-27. They are
  not invoice amounts; the provider returns no billed amount.
  - **gpt-5.4-mini: $0.024058.** There is no cache-write charge for this model on its pages.
  - **gpt-5.6-luna: $0.012159, conservatively accounted.** Its model page bills cache writes at 1.25× the uncached
    input rate, and usage does not report cache-write tokens. So all uncached input is charged at that rate ($0.25 per
    1M, the 30-minute write rate).
    - At the base input rate it would be $0.011235.
    - The exact billed amount is unknown, but within this range if no extended cache retention applied. It was not
      requested.
    - Reservations used the 12-hour write rate ($0.50 per 1M) as the upper bound.
- **Ledger:** 8 rows, all `known`, totalling **$0.036217** (conservatively accounted), with $0 uncertain. The ledger
  is preserved as recorded: no charge was revised.

## Authorization status
- Journey `jrn-ceabd6f57c80` was authorized at 00:48:43Z with an original expiry of 02:48:43Z.
- It was **revoked at 01:07:56Z** by setting its expiry to that time, after a backup
  (`runs/app/backups/app-before-experiment-revocation-*.sqlite3`).
- A check against the ledger's own rule now refuses both models ("the experiment authorization has expired").
- Unchanged: the account allowance ($2.00), the application allowance, the paid switch (OFF) and the ledger rows.

## Reading the results
- gpt-5.4-mini followed the output contract reliably and cheaply, but rated the real fabrication advisory.
- gpt-5.6-luna got the severity right on that case, but 3 of its 4 outputs were unusable, and it was slower.
- Four cases cannot settle which model judges better.
- Next steps:
  1. A separately approved policy change on severity (above).
  2. Then a broader evaluation on human-labelled held-out cases.
- No model change.

## Offline policy check under the revised severity policy (added later; not a model evaluation)

**This is not a new model evaluation, not a rerun, and not an accuracy result.** The scores above (gpt-5.4-mini 3/4,
gpt-5.6-luna 1/4) were measured under the policy in force at the time (instructions hash `762edeffc3eeab20`; severity
left to the model). They stay the official results. No model was called.

The review policy was later revised to `severity-2026-11-28`:
- `unsupported_claim`, `inflated_responsibility` and `contradiction` must be blocking;
- the validator rejects them when they are marked advisory.

Re-validating the same eight saved outputs under that validator shows how the new rule treats outputs that already
exist:

| Case | Model | Recorded status | Status under the revised validator | Why |
|---|---|---|---|---|
| dev-01 | gpt-5.4-mini | clear | invalid | "client-facing communication" was marked an advisory unsupported_claim. So was a statement about Flexport, which the revised instructions say is not a claim about the candidate. |
| dev-01 | gpt-5.6-luna | blocked | invalid | "supported a re-slot" was marked an advisory unsupported_claim. |
| dev-02, dev-03 | gpt-5.4-mini | clear | clear | |
| dev-02, dev-03 | gpt-5.6-luna | invalid | invalid | location errors, unchanged |
| dev-04 | gpt-5.4-mini | blocked | blocked | |
| dev-04 | gpt-5.6-luna | invalid | invalid | misquotation, unchanged |

In the app, an invalid review goes through the existing bounded correction path. It counts toward the three-review
limit, and the package stays held meanwhile. How a model responds to the revised instructions or to the correction
request is **untested**: no model has seen them.
