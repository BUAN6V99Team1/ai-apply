# Live workspace evidence (sanitized)

`LIVE-dana-continuation-20261126.json` summarizes the first live workspace search (run `search-20261126T200704Z-7d3c2e`, 3 boards, 16 requests, $0.052179) and its single continuation (run `search-20261126T205844Z-227fe9`, 24 boards, 12 requests, $0.045407), both with the synthetic profile Dana Whitcombe and `gpt-5.4-mini`.

- Source: the operator's local account workspace (`runs/app/…`, gitignored). Only public job-board identifiers, titles, the Scout's recorded decisions and requirement statuses, counts, stop reasons, and the spending figures are copied. No account identifiers, contact details, candidate answers, or posting texts.
- The continuation was run once with `python -m aiapply.admin continue-search --owner <operator> --profile dana-whitcombe --max-usd 0.10`; it was not repeated.
- The original run's eight files were checksummed before the continuation and verified unchanged afterwards.
- The review flag on `greenhouse:flexport:8011615` was added after the fact (`python -m aiapply.admin review-flag`); the original assessment is unchanged. It is a development finding for the later formal evaluation.
- INC-009 in `docs/incident_log.md` describes why the original search stopped early.

`LIVE-dana-continuation2-20261126.json` is the second continuation (run `search-20261126T233106Z-b9c700`), made after the INC-010 fixes with the search's own remaining share ($0.152415) and no test cap: 28 requests, $0.122481 (cumulative discovery $0.220067); stopped when the next request's $0.0315 reservation exceeded the $0.0299 left in the share. It resumed the unfinished Formlabs posting from saved text, received six batches, assessed 9 postings (5 questions, 4 skips, 0 new eligible matches), and twice the tool refused a recommendation whose own assessment left a hard requirement unresolved, after which the model asked a focused question. The earlier runs' files were verified unchanged.

`LIVE-dana-preparation-20261127.json` records the clarification review of 2026-11-27 (8 pending questions reconciled to 5 active; 3 superseded with reasons; relocation accepted by the preference) and the first live preparation in the account workspace (Global Operations Associate at Flexport, run `prep-20261127T001449Z-2e6c88`, $0.15 cap): 5 requests, $0.022645, no Judge call and no drafts; the Preparer returned the job on stale gap notes in its brief (INC-011). The original search's results.json and allowance.json, rewritten by that run, were restored byte-identically from pre-run checksums. No second attempt was made.

`LIVE-dana-preparation-retry-20261127.json` records the reassessment of the held Global Operations Associate job (the first return came from superseded gap notes; the degree is preferred; correction 17 cites INC-011) and the single authorized retry (run `prep-20261127T003204Z-c6a024`, $0.15 cap): 13 requests, $0.05425; drafts rendered within limits; one Judge review was invalid (an advisory finding cited no record), and the Preparer returned the job (INC-012). No package. Journey spend $0.296962 of $0.50. The search's files were checked unchanged after the run.

`LIVE-dana-package-20261127/` is the first real discovered job to reach a queued package (run `prep-20261127T010203Z-d6de3b`, $0.15 cap, 14 requests, $0.055183). The LIVE Judge blocked an unsupported "shipment execution" phrase in resume-v1; the LIVE Preparer saved resume-v2, rendered it, and requested a new review, which was CLEAR; a queue attempt was refused because the posting had not been read, the Preparer chose read_posting, and the release-time availability check found the posting open. `package/` holds byte-identical copies of the PDFs, drafts, and manifest; `summary.json` lists every decision and observation. The Judge missed one characterization in the letter (INC-013). Journey spend $0.352145 of $0.50.

`LIVE-renata-journey-20261128/` is the single authorized live Renata journey: search `search-20261128T053817Z-30f043`
(44 requests, $0.219884) and preparation `prep-20261128T054038Z-9f84db` (12 requests, $0.063938), for a journey total
of $0.283821 with $0 uncertain.
- **Search:** it stopped on the $0.25 discovery share, with 2 recommended, 1 question pending and 11 skipped. One
  recommendation is held by code.
- **Preparation:** queued with resume-v1 (2 pages) and cover_letter-v1 (1 page). There was one evidence plan, with no
  change after rendering, and the Judge returned CLEAR.
- **Baseline:** `baseline-rules-2026-11-30`, 2 pages and 1 page.
- **Comparison:** blinded, A = agentic; it preferred the agentic pair.
- **Files:** `package/` and `baseline/` hold byte-identical PDFs and JSON. `comparison.json`, `evidence_plans.json`,
  `search_results.json` and `discovery_baseline.json` are byte-identical copies. `summary.json` lists the plan with the
  model's reasons, the costs, and Claude Code's own PDF inspection, kept separate from the Judge's findings.
