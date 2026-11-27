# Live workspace evidence (sanitized)

`LIVE-dana-continuation-20261126.json` summarizes the first live workspace search (run `search-20261126T200704Z-7d3c2e`, 3 boards, 16 requests, $0.052179) and its single continuation (run `search-20261126T205844Z-227fe9`, 24 boards, 12 requests, $0.045407), both with the synthetic profile Dana Whitcombe and `gpt-5.4-mini`.

- Source: the operator's local account workspace (`runs/app/…`, gitignored). Only public job-board identifiers, titles, the Scout's recorded decisions and requirement statuses, counts, stop reasons, and the spending figures are copied. No account identifiers, contact details, candidate answers, or posting texts.
- The continuation was run once with `python -m aiapply.admin continue-search --owner <operator> --profile dana-whitcombe --max-usd 0.10`; it was not repeated.
- The original run's eight files were checksummed before the continuation and verified unchanged afterwards.
- The review flag on `greenhouse:flexport:8011615` was added after the fact (`python -m aiapply.admin review-flag`); the original assessment is unchanged. It is a development finding for the later formal evaluation.
- INC-009 in `docs/incident_log.md` describes why the original search stopped early.

`LIVE-dana-continuation2-20261126.json` is the second continuation (run `search-20261126T233106Z-b9c700`), made after the INC-010 fixes with the search's own remaining share ($0.152415) and no test cap: 28 requests, $0.122481 (cumulative discovery $0.220067); stopped when the next request's $0.0315 reservation exceeded the $0.0299 left in the share. It resumed the unfinished Formlabs posting from saved text, received six batches, assessed 9 postings (5 questions, 4 skips, 0 new eligible matches), and twice the tool refused a recommendation whose own assessment left a hard requirement unresolved, after which the model asked a focused question. The earlier runs' files were verified unchanged.

`LIVE-dana-preparation-20261127.json` records the clarification review of 2026-11-27 (8 pending questions reconciled to 5 active; 3 superseded with reasons; relocation accepted by the preference) and the first live preparation in the account workspace (Global Operations Associate at Flexport, run `prep-20261127T001449Z-2e6c88`, $0.15 cap): 5 requests, $0.022645, no Judge call and no drafts; the Preparer returned the job on stale gap notes in its brief (INC-011). The original search's results.json and allowance.json, rewritten by that run, were restored byte-identically from pre-run checksums. No second attempt was made.
