# LIVE: light discovery, travel answer and preparation (2026-12-01)

All runs: the isolated `demo-test` account, real Greenhouse/Lever boards and real model calls. The Scout ran on
gpt-5.6-luna; the Preparer, Judge and comparison on gpt-5.4-mini. `summary.json` holds a sanitized summary per phase,
written from the runner's result files (no traces, credentials or account data). Details and analysis:
`docs/review/light_discovery_2026-12-01.md`.

| Phase | What | Requests | Spend |
|---|---|---|---|
| L1 | Samwise fresh start, first light version (`search-20261201T054752Z-f083c1`) | 6 | $0.009105 |
| L1b | Samwise fresh start, occupation-share version (superseded) | 6 | $0.009373 |
| L1c | Samwise fresh start, final selection (`search-20261201T055217Z-93b8c6`): 10 active | 4 | $0.005502 |
| L2 | Renata fresh start (`search-20261201T055259Z-2139df`): 10 active | 4 | $0.006128 |
| L3 | Samwise: 3 dismissed, one refill click (`search-20261201T055401Z-4c178f`): 7 → 10, no repeats | 4 | $0.006035 |
| L4 | Labelled SYNTHETIC test answer "Yes" to a travel question; applied without a model call | 0 | $0 |
| L5 | Preparation attempt 1 (`prep-20261201T055513Z-8e889c`): stopped at 16 steps (INC-016, fixed) | 19 | $0.116582 |
| L5b | Preparation attempt 2 (`prep-20261201T055958Z-f77730`): QUEUED, Judge CLEAR; comparison invalid (INC-017, fixed) | 14 | $0.097409 |

The live phases total $0.250134. Together with the Scout model comparison ($0.112527,
`evals/scout_models_2026-12-01/`), the task spent $0.362661 known and $0 uncertain, starting from a ledger total of
$6.515421 and ending at $6.878082.

The test answer was written by Claude Code and labelled synthetic. It exists only in `demo-test`. No live candidate
answer was invented or changed. **Do not rerun.**
