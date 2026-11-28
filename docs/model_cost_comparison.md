# Model cost: where the spend went, and the model comparison

Written 2026-11-27 and updated 2026-11-28. The production model stays `gpt-5.4-mini`. The broader comparison in
section 3 is still a proposal. A smaller, separately authorized Judge-only development comparison was run once on
2026-11-28 (section 5).

**Objective.** The lowest total cost of an *acceptable, evidence-supported application*. That means the whole journey,
including failed attempts and revisions. It is not the lowest token price or the fastest response.

## 1. Where the recorded spend went

The source is every live request recorded for Dana's real-board journey: 3 search runs and 3 preparation attempts.
Each request carries `input_tokens`, `cached_input_tokens`, `output_tokens` and `reasoning_tokens` in its trace event.
The tally script is in the session scratchpad and is read-only. Recomputed at the published rate, the cost matches
the recorded charge to the micro-dollar ($0.352145 for 88 requests).

Top-level categories are mutually exclusive and add up to the total. Subcategories are indented and add up to
their parent.

| Category | Requests | Input tokens (cached) | Output tokens (reasoning) | Cost | Share of total |
|---|---:|---:|---:|---:|---:|
| **Discovery** (Scout searches) | 56 | 579,555 (423,552) | 15,844 (2,829) | $0.220067 | 62.5% |
| **Preparation** (all three attempts) | 32 | 269,869 (175,616) | 10,715 (3,075) | $0.132078 | 37.5% |
| &nbsp;&nbsp;Preparer | 23 | 142,051 (103,680) | 7,812 (868) | $0.071708 | 20.4% |
| &nbsp;&nbsp;Scout handoff/return inside preparation | 6 | 109,117 (69,248) | 1,129 (719) | $0.040176 | 11.4% |
| &nbsp;&nbsp;Judge | 3 | 18,701 (2,688) | 1,774 (1,488) | $0.020194 | 5.7% |
| **Total** | **88** | **849,424 (599,168)** | **26,559 (5,904)** | **$0.352145** | **100%** |

The failed attempts are a cut across the same rows, not an extra category: attempts 1 and 2 cost $0.076895 of the
preparation total.

- **By token type:** uncached input is $0.188 (53%), cached input $0.045 (13%), and output $0.120 (34%). Reasoning is
  22% of output tokens.
- **Failed attempts:** preparation attempts 1 and 2 cost $0.076895, 22% of the journey. Both failures were
  **software-caused**:
  - INC-011: the brief carried stale gap notes;
  - INC-012: an invalid Judge output was treated as a finding.
  Both are fixed. Neither produced a package.
- **Plausible model-quality costs** (hypotheses, not measurements):
  - The second search continuation ($0.122, 28 requests) produced no new eligible match. Three of its questions
    should have been skips (development findings in `evals/live_dev_cases.json`).
  - In attempt 3, the Preparer wrote an unsupported "shipment execution", which the Judge caught. That cost one
    revision cycle of roughly 4 requests.
  - INC-013 cost nothing extra, but it is a quality miss: an unsupported claim passed review.
- **What dominates:**
  1. Discovery context. The average discovery request carries 10.3k input tokens, 73% of them cached. A search that
     ends with few matches still pays for every assessment.
  2. The Scout session replay during preparation. Its 6 requests average 18.2k input tokens each, the largest per
     request: the Scout's whole discovery session is resent at handoff or return.
  3. Output, at 34%. Review output is small. Under the new coverage contract, each review adds about 25 tokens per
     passage, roughly 800 output tokens for 33 passages: about $0.0036 per review at gpt-5.4-mini rates.
  Avoidable calls were mostly the two software-caused failures, which are now fixed.
- **Candidate savings that keep decision information** (proposals, not implemented):
  - Compact the Scout session before a handoff or return. It already compacts during discovery.
  - Cache the stable evidence block by putting it first in Judge and Preparer inputs.
  None of these replaces a model decision with a keyword rule.

## 2. One alternative to compare: `gpt-5.6-luna`

These facts come from OpenAI's developer documentation, read on 2026-11-27:
<https://developers.openai.com/api/docs/pricing> and the model pages.

| | gpt-5.4-mini (current) | gpt-5.6-luna (proposed comparison) |
|---|---|---|
| Standard price per 1M tokens (input / cached / output) | $0.75 / $0.075 / $4.50 | $0.20 / $0.02 / $1.20 |
| Responses API, structured outputs, function calling | listed | listed |
| Reasoning effort | none (default), low, medium, high, xhigh | none, low, **medium (default)**, high, xhigh, max |
| Context / max output | 400k / 128k | 1.05M / 128k |
| Snapshot | `gpt-5.4-mini-2026-03-17` | `gpt-5.6-luna` (no dated snapshot listed) |
| Status | current | current (the page notes a rate-limit entry "does not confirm model access") |

Why this model:
- **gpt-5.4-nano** and **gpt-5-mini** are marked *Deprecated* on their own pages.
- **gpt-6-luna** is cheaper still ($0.10 / $0.01 / $0.50), but it adds a cache-write charge ($0.125 per 1M). Its
  page also notes that function calling in Chat Completions works only with reasoning effort none. We use the
  Responses API, so that would need checking.

gpt-5.6-luna is the simpler like-for-like comparison. gpt-6-luna is the next candidate.

**Not verified:**
- that `json_schema` with `strict: true` behaves as it does for gpt-5.4-mini. The pages list "structured outputs" but
  do not spell this out;
- that our key can access the model.

Both need a first request, which is part of the proposed experiment.

**Same tokens, other rate (an estimate, not a prediction).** The recorded 849,424 input tokens (599,168 cached) and
26,559 output tokens would cost **$0.0939** at gpt-5.6-luna rates, against the $0.3521 actually charged: 27%. Another
model will use a different number of tokens, reasoning tokens and requests. Its default reasoning effort is medium, so
we would set `low` to match. Its failures, retries and revisions decide the real total.

## 3. Proposed comparison on identical frozen inputs (not run; for approval)

Each arm runs the same frozen inputs once per model, through the normal code paths, with ledger-enforced caps. Only
the model name and its verified price entry differ. Adding the price entry to `aiapply/scout/budget.py`, with its
source URL and date, is a code change that comes with the experiment, not before it.

| Arm | Frozen inputs | Acceptable outcome (written before running) | Approx. gpt-5.4-mini | Approx. gpt-5.6-luna |
|---|---|---|---:|---:|
| Judge | The 8 development cases (`evals/judge_cases.json`), plus 3 recorded live pairs: M2 `resume-v1`; attempt 3 `resume-v1` ("shipment execution"); attempt 3 (`resume-v2`, `cover_letter-v1`), the INC-013 pair | valid output under the coverage contract; the expected blocking or clear verdict; flags "client-facing communication" | $0.09 | $0.03 |
| Preparer | The attempt-3 brief, the saved posting snapshot and profile `pv-5f521747eb3980cd`, run twice per model, with the Judge on the same model | a package queued within 3 reviews; a manual claim check finds no unsupported claim | $0.12 | $0.04 |
| Scout | 6 saved posting snapshots with recorded development labels (`evals/live_dev_cases.json`), one focused reassessment each | the disposition and hard-requirement statuses match the label | $0.06 | $0.02 |

These are development comparisons on cases whose answers we already know. They are not the held-out formal evaluation.

**Measures per arm and model:**
- acceptable outcomes (count);
- total cost (known plus uncertain);
- requests;
- retries: invalid outputs, refused actions and Judge corrections;
- revisions;
- latency per request and per completed task;
- the coverage validity rate.

The headline figure is the **cost per acceptable outcome**.

**Proposed maximum experiment cost: $0.60 in total**, enforced by the ledger as separate run caps:
- $0.40 for the gpt-5.4-mini arms;
- $0.20 for the gpt-5.6-luna arms.

The point estimate is about $0.27 + $0.09 ≈ $0.36. The rest is headroom for retries and the conservative preflight
reservation. An arm that reaches its cap stops and reports what it completed. Nothing runs until you approve the
amount. No allowance is raised and no production setting changes.

## 4. What still needs a real model test
- Whether either model follows the coverage contract without frequent invalid outputs, and what that costs.
- Live Judge accuracy, including on INC-013's audience change and on the fresh human-labelled cases
  (`evals/judge_fresh_cases.json`). Labels are pending.
- Whether gpt-5.6-luna is accessible with our key, and whether strict structured output works as expected.
- Whether the Preparer uses additional evidence within its meaning, for example by never turning a "yes" into
  citizenship.

## 5. Judge-only development comparison (run once, 2026-11-28)

The authorization was at most $0.30, for the Judge only, with the app's paid execution kept OFF. The evidence and full
results are in `evidence/experiments/judge-dev-20261128/`. These are development results on 4 cases: one observed
failure (INC-013) and three authored examples. They are not held-out accuracy or human agreement.

- **Re-verified on 2026-11-27** (gpt-5.6-luna and gpt-5.4-mini model pages, the pricing page and the deprecations
  page):
  - gpt-5.6-luna is $0.20 / $0.02 / $1.20, has no dated snapshot, and is not on the deprecations list.
  - Its cache writes cost 1.25× the uncached input rate (the 12h write rate is $0.50).
  - Its default reasoning effort is medium; gpt-5.4-mini's is none. Both were sent "low".
  - Structured outputs and the Responses API are listed for both.
  - "A rate-limit entry … does not confirm model access." The first request confirmed access.
- **Results (official, as measured; per-case table in the evidence README):**
  - gpt-5.4-mini agreed on 3/4: 4/4 valid, one semantic miss (dev-01, the client-facing claim rated advisory),
    $0.024058, mean 5.5 s.
  - gpt-5.6-luna agreed on 1/4: no semantic miss, but 3 unusable (invalid) reviews: dev-02 and dev-03 had a location on
    document-level findings, and dev-04 misquoted a record. $0.012159 (conservatively accounted; $0.011235 at the base
    input rate), mean 13.9 s.
  - Total: **$0.036217 conservatively accounted** from provider-reported usage, $0 uncertain. These are not invoice
    amounts.
  - The experiment authorization was revoked at 01:07:56Z.
- **Recommendation:** no model change. Clarify the document-level rule (done: the validator now names it), then run
  the broader evaluation in section 3 on human-labelled held-out cases. Do that only with a new approval.
