# LIVE: fit policy, retrieval and rechecks (2026-12-01)

Normal service path (`Workspace.find_more`, `resume_job`, `prepare`, `dismiss`/`restore`, the clearing controls) in the
isolated `demo-test` account with the unchanged built-in Samwise Gamgee profile (`pv-2ce2ebec0cdeb22f`) and Renata
Okafor. Model `gpt-5.4-mini`. Databases backed up before each phase; paid execution restored to its earlier state after
each; 0 open reservations afterwards. Answers given in this account are FICTIONAL test answers, labelled as such in
their text. Traces stay in the gitignored account workspace. **Do not rerun.**

| Phase | Run | Requests | Cost | Result |
|---|---|---|---|---|
| F1 fresh start, click 1 | `search-20261201T020134Z-199c47` | 24 | $0.190369 | 1 match, 2 questions |
| F2 click 2 | `search-20261201T020740Z-dc3fe5` | 35 | $0.191252 | +3 matches, 3 questions, 4 skips; 0 re-decided, 0 re-read |
| F3 click 3 | `search-20261201T021519Z-bcc63f` | 31 | $0.187856 | +6 matches; 10 active |
| F4 recheck (clearance, fictional answer) | `search-20261201T022120Z-fbde05` | 4 | $0.025909 | recommended; overstated scope, corrected (correction 2) |
| F4 recheck (U.S. person, fictional answer) | `search-20261201T022140Z-fedec6` | 4 | $0.031136 | reasonable match |
| F5 preparation | `prep-20261201T022350Z-e5e9f2` | 14 | $0.116130 | queued; Judge invalid then clear; comparison AI Apply for both |
| F6 refill after dismissing two | `search-20261201T022619Z-3e365e` | 8 | $0.052712 | +2 matches; dismissed not rediscovered; restore -> 12 |
| F7 Renata fresh start | `search-20261201T022719Z-939a30` | 18 | $0.174081 | 3 matches, 1 question; stopped after a looping response was cut off twice |
| F8 Samwise fresh start (final code) | `search-20261201T023159Z-6f8350` | 31 | $0.213294 | 5 matches, 1 held, 1 question, 2 skips |
| **Total** | | **169** | **$1.182740** | $0 uncertain |

Corrections recorded in `demo-test` (originals kept): 2 (clearance scope), 3-4 (Zipline Production Test items marked met
from adjacent evidence). Details and analysis: `docs/review/fit_retrieval_recheck_2026-12-01.md`.
