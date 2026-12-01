# Fresh-start search stopped by an output cut-off (2026-12-01)

Incident: INC-014 (`docs/incident_log.md`). Limit for this fix: $0.50 of the remaining authorization; spent
**$0.390678, 53 requests, $0 uncertain** (two verification searches). The failed run is kept unchanged.

## The failed run (Sathya's account, Samwise, `search-20261201T000746Z-3ebb34`)

| | |
|---|---|
| Requests | 9, $0.073944 known, $0 uncertain (ledger rows 771-779) |
| Recorded before the stop | listing screen of 40 titles, 4 postings read, 3 finalists; Databricks AI Engineer assessed (refused once: the travel requirement was not covered), then a travel question saved |
| Request 9 | $0.019888 = 4,000 output tokens x $4.50/M ($0.018) + about $0.0019 of mostly cached input; status `incomplete`, reason `max_output_tokens` |
| Scout output allowance | 4,000 tokens in discovery (`DISCOVERY_MAX_OUTPUT_TOKENS`), reasoning included, effort low |
| What it was writing | not recorded: only completed calls were written to the timeline. Open finalists: Stripe AI Engineer (17 stated required items) and DoorDash (6). The Databricks assessment (8 required items, quoted support for each) had used 2,133 output tokens, 496 of them reasoning, so a full Stripe assessment would not fit; this is an inference |
| Why the whole search ended | the loop stopped on any incomplete response (correct not to act on it, but no recovery) |
| Covered before? | one unit test (stop at once); browser checks used scripted doubles; no earlier live search reached the cap |

## What changed in the normal search

- `aiapply/scout/agent.py::run_scout`: a cut-off response is recorded as an `incomplete_response` event (usage,
  reasoning tokens, the partial tool name and text, `executed: false`) and never executed or added to the model's
  history. In a discovery session the Scout gets a short note (cut off, nothing used, earlier decisions stand, answer
  more briefly) and chooses again **once** with 6,000 output tokens (`DISCOVERY_RECOVERY_MAX_OUTPUT_TOKENS`); the next
  request returns to 4,000. A second cut-off in a row, or a third in one session (`MAX_OUTPUT_RECOVERIES = 2`), stops
  the search. The retry is an ordinary request: it counts toward the step limit and the same search share, and the
  ledger must authorize its reservation (+$0.009 over a normal one). Nothing starts another search.
- `recommend_posting` asks for a one-sentence explanation per supported requirement (was one or two). Fit standards,
  support checks and limits are otherwise unchanged.
- Wording (`aiapply/story.py`, `streamlit_app.py`): "The assistant's response was cut short at its length limit, so
  the search stopped there. Nothing from that cut-off response was used; results and questions recorded earlier in
  the search are kept. This was not a spending limit or a lack of suitable jobs: click Find more jobs to continue with
  jobs not checked yet." The Jobs message also shows what the search spent. The old recorded phrase ("no tool call
  was executed") is shown in the same words; the Scout timeline lists the cut-off and the retry.

## Verification

- Offline: `tests/test_output_limit.py` (7 tests: the observed condition, one retry with the larger allowance and the
  note, the partial call never executed, a stop after a second cut-off with usage recorded, the per-session limit,
  non-discovery unchanged, the normal service path with earlier decisions kept and a following search, the wording of
  the failed run). Focused suites 152 OK; full suite **654 tests, OK, 0 skipped** (Windows, Git checkout).
- Live, normal service path (`Workspace.find_more`, the button's handler), built-in Samwise profile (same version
  `pv-2ce2ebec0cdeb22f`) in the isolated `demo-test` account, which had no Samwise jobs, answers, assessments or
  discovery progress; databases backed up first; the 8501 app was stopped during the runs and restarted on the new
  code afterwards (paid ON, as before):

| Run | Requests | Cost | Result |
|---|---|---|---|
| `search-20261201T002226Z-961bdf` (first click) | 26 | $0.207786 | 2 recommended (Databricks Sr. Automation Engineer – IT Asset Management; Stripe IT Support Engineer), 1 held (Fictiv IT Operations Engineer), 1 question (Anduril); stopped at the search's $0.25 share (next reservation $0.0549, $0.0422 left) |
| `search-20261201T002517Z-f1f417` (second click) | 27 | $0.182891 | 10 new decisions: 2 recommended (Zipline Mechanical Engineer, Production Equipment; Anduril Manufacturing Process Engineer, Supply Chain Material Flow), 4 questions, 4 skips; earlier results kept, 0 postings decided or read again, 0 duplicates; the Scout ended it (low budget) |

  No response reached the output cap in either run (largest output 2,637 tokens), so the retry path is verified
  offline only. Observations, not changed: in the first run the Scout twice re-submitted a recommendation that had
  just been accepted (refused as already decided; about $0.015); several recommendations were refused once for
  over-long or inexact support quotes and then accepted.

## Spending and limits after this fix

| | |
|---|---|
| This fix (verification) | $0.390678, 53 requests, $0 uncertain (limit $0.50) |
| Sathya's failed search | $0.073944 (before this fix) |
| Ledger total | $5.084652, 832 requests, $0 uncertain |
| Application allowance left (binds all accounts) | $8.51743 |
| `sathya` / `demo-test` allowance left | about $5.97 / $8.94 |
| Open reservations | 0 |
| Paid | normal app ON; review workspace OFF |
