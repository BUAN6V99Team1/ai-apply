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

`LIVE-renata-session2-20261128/` is the single authorized new Renata discovery session, `search-20261128T142136Z-35ac4a`.
It ran under a $0.15 cap, discovery only: 37 requests, $0.129487, $0 uncertain.
- **Start:** it began through the supported transition (`Workspace.start_new_session`, commit `a703328`). That closed
  the earlier session with its charges unchanged ($0.219884 over 44 requests) and recorded its unused $0.030116 as
  unused. Nothing was charged for that remainder or transferred.
- **Stop:** the session stopped on its own $0.15 run cap ($0.020513 of it unused, now lapsed; the session's $0.25
  discovery share has $0.120513 left, which authorizes nothing), because the next request needed up to $0.0219 and $0.0205 was left.
- **Reuse:** the 14 earlier assessments were reused as recorded; none was read or decided again. They predate the
  current Scout policy and were not reverified. The unfinished posting resumed first from saved text and was skipped.
- **Assessed:** 14 new postings: 1 recommended, 2 questions (travel; TS clearance), 11 skipped. No shared question was
  linked.
- **The new recommendation:** Anduril Senior Material Planner, 5165121007. On Claude Code's reading it credits
  manufacturing, hardware-process, ERP/CRM and travel requirements that the cited records do not support. On
  review the four items are not established; the correction was applied on 2026-11-28 (corrections 25–29, job
  held, original kept), so the session found **zero new confirmed eligible matches**. See
  `docs/review/unsupported_recommendation_5165121007_2026-11-28.md`.
- **Input size:** input per request stayed at or below 14,530 tokens, with 76% of all input tokens served from cache.
- **UI check:** on an isolated copy, Jobs, Scout and History agree with these records.
