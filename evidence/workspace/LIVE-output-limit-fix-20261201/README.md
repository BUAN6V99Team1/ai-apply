# LIVE: output-limit fix verification (2026-12-01)

Two normal "Find more jobs" clicks (`Workspace.find_more`) for the built-in Samwise Gamgee profile
(`pv-2ce2ebec0cdeb22f`) in the isolated `demo-test` account, which had no Samwise jobs, answers, assessments or
discovery progress. Model `gpt-5.4-mini`. Databases backed up first; no open reservation afterwards. Traces stay in the
gitignored account workspace (they contain board data and full model inputs); this summary is from the ledger and
the saved results. **Do not rerun.**

| Run | Requests | Cost | Result |
|---|---|---|---|
| `search-20261201T002226Z-961bdf` | 26 | $0.207786 known, $0 uncertain | 2 recommended, 1 held, 1 question; stopped at the $0.25 search share |
| `search-20261201T002517Z-f1f417` | 27 | $0.182891 known, $0 uncertain | 10 new decisions (2 recommended, 4 questions, 4 skips); earlier results kept; none decided or read again; no duplicates |

No response reached the 4,000-token output cap (largest 2,637). The failed run that prompted the fix,
`search-20261201T000746Z-3ebb34` in Sathya's account (9 requests, $0.073944), is described in
`docs/review/output_limit_fix_2026-12-01.md` and INC-014; its files are unchanged.
