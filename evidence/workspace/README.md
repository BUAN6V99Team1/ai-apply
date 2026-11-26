# Live workspace evidence (sanitized)

`LIVE-dana-continuation-20261126.json` summarizes the first live workspace search (run `search-20261126T200704Z-7d3c2e`, 3 boards, 16 requests, $0.052179) and its single continuation (run `search-20261126T205844Z-227fe9`, 24 boards, 12 requests, $0.045407), both with the synthetic profile Dana Whitcombe and `gpt-5.4-mini`.

- Source: the operator's local account workspace (`runs/app/…`, gitignored). Only public job-board identifiers, titles, the Scout's recorded decisions and requirement statuses, counts, stop reasons, and the spending figures are copied. No account identifiers, contact details, candidate answers, or posting texts.
- The continuation was run once with `python -m aiapply.admin continue-search --owner <operator> --profile dana-whitcombe --max-usd 0.10`; it was not repeated.
- The original run's eight files were checksummed before the continuation and verified unchanged afterwards.
- The review flag on `greenhouse:flexport:8011615` was added after the fact (`python -m aiapply.admin review-flag`); the original assessment is unchanged. It is a development finding for the later formal evaluation.
- INC-009 in `docs/incident_log.md` describes why the original search stopped early.

`LIVE-dana-continuation2-20261126.json` is the second continuation (run `search-20261126T233106Z-b9c700`), made after the INC-010 fixes with the search's own remaining share ($0.152415) and no test cap: 28 requests, $0.122481 (cumulative discovery $0.220067); stopped when the next request's $0.0315 reservation exceeded the $0.0299 left in the share. It resumed the unfinished Formlabs posting from saved text, received six batches, assessed 9 postings (5 questions, 4 skips, 0 new eligible matches), and twice the tool refused a recommendation whose own assessment left a hard requirement unresolved, after which the model asked a focused question. The earlier runs' files were verified unchanged.
