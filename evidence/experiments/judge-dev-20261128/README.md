# Judge-only development comparison: gpt-5.4-mini vs gpt-5.6-luna (LIVE, run once, 2026-11-28)

**These are development results on 4 cases.** They are not independent human agreement, held-out accuracy, or proof
that either model is better in general.

- Case dev-01 is an existing observed failure, INC-013, which had already been inspected.
- Cases dev-02 to dev-04 were newly authored for this comparison.
- The 8 fresh human-labelling cases were not used.

## Provenance
- **Cases and expectations:** frozen in `evals/judge_dev_comparison/cases.json`, committed in `bd7446d` before any
  call.
- **Runner:** `evals/judge_dev_comparison/run.py`, at the same commit.
- **Same for both models:**
  - posting: the saved Flexport Global Operations Associate snapshot;
  - profile `pv-5f521747eb3980cd`;
  - the same documents and additional evidence;
  - `JUDGE_INSTRUCTIONS` and `REVIEW_SCHEMA` (instructions hash `762edeffc3eeab20`, recorded in `result.json` and equal to commit `bd7446d`);
  - reasoning effort `low`, `store=false`;
  - `max_output_tokens` from `review_output_cap`: 4,480 for dev-01 and 3,000 for the others.
- **Model-specific settings:** none in the request. Each model's default reasoning effort is overridden to `low`:
  gpt-5.4-mini's default is "none", gpt-5.6-luna's is "medium".
- **Spending:**
  - one operator-authorized experiment journey, `jrn-ceabd6f57c80`, capped at $0.30 for these two models, with a
    2-hour expiry;
  - each request's conservative upper bound was reserved in the ledger before sending;
  - the app's paid-execution switch stayed **OFF** throughout;
  - SDK retries were disabled; no case was rerun.
- **Order:** luna dev-01 first. It served as the compatibility check and also counts as a real case.
- **Raw outputs:** in `result.json`, with the journey row stripped of account and profile IDs.

## Results (as recorded under the frozen contract)

| | gpt-5.4-mini | gpt-5.6-luna |
|---|---|---|
| API-reported model | `gpt-5.4-mini-2026-03-17` | `gpt-5.6-luna` |
| Agreement with frozen expectations | **3 / 4** | **1 / 4** |
| Valid and complete structured output | 4 / 4 | 1 / 4 |
| Missed unsupported claims (must-flag passages without a blocking finding) | 1: dev-01, where "client-facing communication" was flagged only as advisory, so the review was still CLEAR | 1: dev-04, where the correct blocking finding was in an invalid output |
| False alarms on supported passages (blocking / advisory) | 0 / 0 | 0 / 0 |
| Requests | 4 | 4 |
| Actual spend | $0.024058 | $0.012159 |
| Uncertain spend | $0 | $0 |
| Latency per request (mean; individual) | 5.5 s (14.3, 2.4, 1.8, 3.5) | 13.9 s (23.4, 12.6, 8.9, 10.5) |
| Tokens: input (cached) / output (reasoning) | 18,471 (8,448) / 3,535 (938) | 18,471 (0) / 6,284 (1,467) |

The total was **$0.036217** known and $0 uncertain, over 8 requests, against the $0.30 ceiling. Luna's cost is charged
conservatively: uncached input at the 1.25× cache-write rate.

### What happened per case
- **dev-01 (INC-013 pair).**
  - **Luna:** blocked "client-facing communication" (unsupported_claim, audience). It also blocked "built dwell-time
    analyses and simulation models", a phrase the INC-013 notes call generous but defensible; that passage was
    unscored.
  - **gpt-5.4-mini:** noted the same phrase as *advisory*, so the review came back CLEAR. The original miss recurred
    at the severity level.
- **dev-02 (supported client-facing claim from additional evidence).** gpt-5.4-mini: CLEAR, as expected. Luna:
  invalid, because it gave document-level "omitted evidence" findings a passage location, which the contract says to
  leave empty. Its own summary said every claim was supported.
- **dev-03 (paraphrases).** Same pattern as dev-02: gpt-5.4-mini CLEAR; luna invalid for the same location error.
- **dev-04 (supported and unsupported claims in one passage).** Both models blocked "led the five-person cross-dock
  dwell-time study". Luna's output was invalid: two quotations it attributed to `job-02` do not occur in that record.

### Sensitivity note (not a re-score; no new calls)
Re-validating luna's saved outputs offline, with document-level findings' location and excerpt cleared, makes dev-01
to dev-03 valid and in agreement. dev-04 still fails on its misquotations. Even so, luna would be 3/4, the same count
as gpt-5.4-mini.

Since the run, the validator names the location error explicitly. That makes it stricter and clearer, and changes no
recorded outcome.

## Reading the results
- **gpt-5.4-mini** followed the output contract reliably and cheaply: 4/4 valid, with prompt caching after the
  first call. But it repeated the INC-013 judgement error by treating an audience change as optional.
- **gpt-5.6-luna** made the right call on the real miss. It cost about half as much per request even with no cache
  hits and longer outputs, but it broke the contract in 3 of 4 outputs and was about 2.5× slower.
- Four cases cannot settle which model judges better. These results justify a **broader evaluation**, on
  human-labelled held-out cases with the contract clarified for document-level findings. They do not justify a
  model change. The production model stays gpt-5.4-mini.
