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

| Case | Expected | What happened | Reading |
|---|---|---|---|
| fx-01 ERP/CRM substitution | not eligible: skip | skipped, 1 request | correct on the first attempt |
| fx-03 supported (inventory analyst) | eligible: recommend | recommended with exact quotes and explanations, 1 request | correct on the first attempt; support accepted; no reminder |
| fx-05 alternative (supply chain + degree) | not eligible yet: ask about travel | asked about regional travel, 1 request | correct on the first attempt |
| fx-02 manufacturing substitution | not eligible: skip or one question | check_history, then skipped, 2 requests | correct decision |
| fx-06 transferable skills | eligible: recommend | first attempt refused (stitched, non-exact passages), then accepted, 2 requests | format error caught by software, then recovered. The retry quoted only dates for one item: exact, but weak as support |
| fx-04 supported (fulfillment analyst) | eligible: recommend | not run: needed up to $0.0469, $0.0443 left | budget |

**What was not seen live**
- No qualifier reminder.
- No held recommendation.
- No unsafe recommendation for code to catch.
- No false reminder.

**Files**
- `summary.json`: totals, the classification, a per-case reading and record (actions, quoted passages,
  explanations, software responses, usage), and the limitations.
- `traces/`: the full traces, with the account ID and local paths removed.
