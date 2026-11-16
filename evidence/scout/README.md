# Scout demo evidence

Hand-curated traces. Routine run output goes to `runs/`, which is gitignored.

## LIVE: `LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json`

- **Provenance:** a single live run by the user in PowerShell, on 2026-11-16 at 00:27:37 UTC:
  `python -m aiapply.scout --scenario duplicate-history --live --max-usd 0.10`
- **Copy:** byte-identical to the original local file (`runs/scout/live/…`, which is kept and ignored). SHA-256 `f80f9ef291d194edfdc6857904f8f991c3a3f736be84349332522e0697d5f57a`. **Nothing was redacted.**
- **Pre-commit scan:** searched for credentials, authorization headers, API-key patterns, local machine paths or usernames, and the candidate's contact name, phone, and email. Nothing was found. The trace stores observations and model actions, not raw HTTP requests or headers.
- **Checked against the terminal output:** model `gpt-5.4-mini`, status `clarification_requested`, 5 requests, $0.009108 known spend, $0 uncertain. All match. The five per-step costs sum to exactly $0.009108.

**Seeded vs. live.** `seeded_observations[0]` was produced by scenario setup code before the loop started. It is the Brightwater search showing `jp-2026-0388` as `previously_reviewed: true`, and the model did not choose it. Steps 1–5 are live: each `model_action` was selected by the model, and each `observation` is the real tool result that was returned to it.

| Step | Model-selected tool | Observation returned |
|---|---|---|
| 1 | `list_employers` | 3 configured employers |
| 2 | `search_postings` (Keystone Ridge Foods) | `jp-2026-0317`, `previously_reviewed: false` |
| 3 | `read_posting` (`jp-2026-0317`) | Full text, including "Lean Six Sigma Green Belt certification (required)" |
| 4 | `get_candidate_evidence` (all) | 12 records at `pv-5f521747eb3980cd`. None mentions the credential. |
| 5 | `request_clarification` (terminal, accepted) | Question recorded. The run is paused. |

**Recording limits of this trace format (v1):**
- `model` is the model name that was requested; the API's echoed `response.model` is not stored.
- Cached input tokens are not stored. Steps 3–5 cost less than their uncached price would be, consistent with about 1,152, 1,152, and 1,664 cached tokens at the $0.075/1M rate. These figures are inferred, not recorded.
- The model chose not to call `check_history`. It relied on the `previously_reviewed` flag in the seeded observation.

## SCRIPTED: `SCRIPTED-duplicate-history-scout-20261115T234524Z-8ee19f.json`

An offline test double. The actions were written by `tests/scout_scripts/duplicate_history.json`, not chosen by a model. It shows the trace format only and is **not** evidence of a model decision.
