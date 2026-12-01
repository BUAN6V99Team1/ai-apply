# Scout-only model comparison (2026-12-01)

Same light-discovery workflow (`aiapply/scout/light.py`), same frozen postings in the same order, same unchanged
candidate profiles (Samwise Gamgee, Renata Okafor), same starting state and tools; only the Scout model differs. The
Preparer and Judge were not changed. Reasoning effort `low`, output cap 4,000 tokens for every model. Labels in
`cases.json` were written by Claude (AI) from the posting text and the record **before any run**; the `holdout` group
was not used to change instructions. Every request was charged to the spending ledger through a capped experiment
journey in the isolated `demo-test` account. Raw results: `results/`. Harness: `run_compare.py`.

Models (prices verified 2026-12-01 at developers.openai.com/api/docs/pricing and each model page; per 1M tokens,
input / cached input / output): `gpt-5.4-mini` (current) $0.75 / $0.075 / $4.50; `gpt-5.6-luna` $0.20 / $0.02 / $1.20
(cache writes 1.25x input); `gpt-6-luna` $0.10 / $0.01 / $0.50 (cache writes 1.25x input). `gpt-5.4-nano` was not
tested: its model page marks it Deprecated. The key cannot list models (HTTP 403); availability was confirmed by the
runs themselves.

| Round | Model | Group | Requests | Cost | Time | Correct | Useful surfaced | Plausible excluded | Travel asked | Undecided |
|---|---|---|---|---|---|---|---|---|---|---|
| C1 | gpt-5.4-mini | samwise (15) | 5 | $0.026686 | 25 s | 12 | 8 | 0 | 2/2 | 3 |
| C1 | **gpt-5.6-luna** | samwise (15) | 7 | $0.008164 | 44 s | **15** | 9 | 0 | 2/2 | 0 |
| C1 | gpt-6-luna | samwise (15) | 7 | $0.003096 | 22 s | 11 | 4 | 1 | 0/2 | 0 |
| C2 | gpt-5.6-luna | renata (8) | 3 | $0.003268 | 20 s | 6 | 4 | 0 | 1/1 | 2 |
| C2 | gpt-5.4-mini | renata (8) | 4 | $0.013977 | 12 s | 5 | 3 | 1 | 1/1 | 2 |
| C2 | gpt-6-luna | renata (8) | 5 | $0.001709 | 13 s | 7 | 2 | 1 | 1/1 | 0 |
| C2 | **gpt-5.6-luna** | holdout (6) | 3 | $0.002907 | 19 s | **6** | 5 | 0 | 1/1 | 0 |
| C2 | gpt-5.4-mini | holdout (6) | 3 | $0.010930 | 13 s | 6 | 5 | 0 | 1/1 | 0 |
| C2 | **gpt-5.6-luna** | samwise repeat | 7 | $0.008046 | 49 s | **15** | 9 | 0 | 2/2 | 0 |
| C2 | **gpt-5.6-luna** | samwise repeat | 7 | $0.007514 | 43 s | **15** | 9 | 0 | 2/2 | 0 |
| C3 | **gpt-5.6-luna** | renata, after the finish fix | 5 | $0.004083 | 26 s | **8** | 4 | 0 | 1/1 | 0 |
| C3 | gpt-5.4-mini | renata, after the finish fix | 7 | $0.022148 | 20 s | 5 | 3 | 1 | 1/1 | 2 |

No output cut-offs and no unrelated job recommended in any run; no eligibility condition was missed (conditions in
required lines are asked by software, whatever the model).

Findings:
- **gpt-6-luna** is cheapest but skipped plausible roles for ordinary gaps (5+ years, a missing specialty), against the
  fit policy, and never surfaced the two Samwise travel jobs. It fails the quality bar.
- **gpt-5.4-mini** twice ended a search "because no prospects remain" with postings unread (a reminder added after C2
  did not change that) and skipped a plausible DoorDash capacity-planning role for Renata.
- **gpt-5.6-luna** matched every label in its five runs after the fix (59 decisions, the holdout included), with
  reasons grounded in the record, at about a quarter of gpt-5.4-mini's cost. Three Samwise runs gave identical
  outcomes (not a lucky result).
- C2's early finish on Renata (both models) found a product defect: the Scout was not told how many prospects remained.
  Fixed (record_decisions reports it; one reminder before an early finish), confirmed in C3.

**Selected: gpt-5.6-luna** for the light-discovery Scout (`aiapply/scout/light.py::SCOUT_MODEL`, app setting
`scout_model`). No automatic fallback model was added.

Workflow change, measured separately (no rerun of the old workflow): the last fresh-start search on the detailed
workflow found 5 matches for $0.213294 in 31 requests (about $0.043 and 6 requests per match,
`evidence/workspace/LIVE-fit-retrieval-20261201/`); the light workflow with gpt-5.6-luna decided 15 postings in 7
requests for $0.008 (9 surfaced, about $0.0009 per useful opportunity) on the frozen Samwise set.
