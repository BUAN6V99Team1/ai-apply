# Fixed-case live check of required-item support (2026-11-28)

**Authorized by Sathya:** at most $0.10, discovery only, at most 3 requests per case. No retries, reruns or extra
cases.

**Setup**
- **Spending:** an isolated experiment authorization (`Ledger.authorize_experiment`, gpt-5.4-mini, journey
  `jrn-e8e23db206f8`). The app's paid switch stayed OFF.
- **The Scout:**
  - The production Scout loop (`run_discovery`, pool instructions and tools, discovery output cap 4,000).
  - Isolated account data and Renata's synthetic profile.
  - Saved posting text.
  - A recorded seeded start: `get_candidate_evidence` and `read_posting`.
- **Cases:** frozen before any call in `evals/support_live/cases_2026-11-28.json`. The run order was amended before
  any call; the expectations are unchanged.
- **Harness:** `evals/support_live/run_live_cases.py`.
- **Analysis:** `evals/support_live/analyze_live_cases.py`.

**Result:** 7 requests, $0.055679 known, $0 uncertain, no incomplete output. Five cases ran; one was not run (budget).
The authorization was revoked afterwards, paid execution is OFF, and no reservations are open.

Each case is read along four separate lines (corrected 2026-11-28; responses and traces unchanged):

| Case | Qualification outcome | Quotation validity | Semantic support | Software intervention |
|---|---|---|---|---|
| fx-01 ERP/CRM substitution | correct: skipped | n/a (skip) | n/a | none |
| fx-03 supported (inventory analyst) | correct: recommended | valid first time | adequate | none, no reminder |
| fx-05 alternative (supply chain + degree) | correct: travel question; alternative applied | n/a (question) | not exercised | none |
| fx-02 manufacturing substitution | correct: skipped (after one check_history request) | n/a (skip) | n/a | none |
| fx-06 transferable skills | acceptable: recommended | first attempt invalid (stitched), retry exact | **insufficient for one requirement**: dates only for "built and optimized processes" | format refusal, then recovery |
| fx-04 supported (fulfillment analyst) | not run (budget; not a model failure) | — | — | refused before any request |

**Summary of the five cases that ran**
- **Qualification outcomes:** correct or acceptable in all 5.
- **Fully successful supported assessment:** one (fx-03).
- **fx-06:** an acceptable final decision with insufficient support for one assessed requirement, not a fully
  successful supported assessment. Under `support-2026-11-28b` that date-only retry is refused as structurally empty.

**Not exercised live:** the qualifier reminder and the held path (no unsupported recommendation was attempted).
Their absence does not by itself justify another paid run.

**Output cap**
- fx-06's first response used 2,996 output tokens, so the old 1,500 cap would have cut it off.
- Observed outputs ranged from 129 to 2,996 tokens.
- The 4,000 cap adds $0.01125 to every request's worst-case reservation.
- Reservations are a future efficiency consideration; no margin was changed.

**Files**
- `summary.json`: totals, the classification, a per-case reading and record (actions, quoted passages,
  explanations, software responses, usage), and the limitations.
- `traces/`: the full traces, with the account ID and local paths removed.
