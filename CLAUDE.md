# CLAUDE.md: session handoff for AI Apply

## Current state
- **Repository:** `https://github.com/BUAN6V99Team1/ai-apply.git` (private; transferred from `kzarkamanaya/ai-apply` on 2026-11-29 at checkpoint `bf68547`). See "Repository and Git workflow".
- **M0** is published as `6a8c90d` on `origin/main` (then in `kzarkamanaya/ai-apply`).
- **M1a, the Scout loop, is complete and pushed.** It has the implementation commit `eb9bd5c` and the evidence/docs commit `3fc1751` (on `origin/main`).
- **Scout decision point:** `aiapply/scout/agent.py::run_scout`, at `# >>> MODEL DECISION`.
- **Live evidence:** `evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json` (provenance is in `evidence/scout/README.md`). It is a single user-run live smoke test with `gpt-5.4-mini`: 5 requests, $0.009108 known spend, $0 uncertain.
  - After a SEEDED observation showing that Brightwater's only posting was already reviewed, the model chose `list_employers`, then `search_postings("Keystone Ridge Foods")`, `read_posting("jp-2026-0317")`, and `get_candidate_evidence([])`.
  - It then chose `request_clarification` with "Do you hold a Lean Six Sigma Green Belt certification?" and marked the credential `not_established` with no refs. This matches the expected `clarify`, and it is a success, not an incident.
  - **Do not rerun this scenario live.** The guard (`aiapply/liveguard.py`) now checks both `runs/` and `evidence/`.
- **M1b, the Preparer and the Scout → Preparer workflow, is complete and pushed.** It has the implementation commit `8a6f73d` and an evidence/docs commit on top of it.
  - Preparer decision point: `aiapply/preparer/agent.py::run_preparer`, at `# >>> MODEL DECISION`.
  - Handoff entry point: `aiapply/workflow.py::run_workflow`. It has one run ID, a shared `Budget`, and a shared `StepCounter` (`aiapply/agentcore.py`), with at most 2 handoffs and 32 steps. A return is appended to the Scout's own session.
  - Renderer: `aiapply/preparer/render.py` (ReportLab with pypdf measurement; fixed layout; no auto-fit).
  - Limits are enforced at `queue_for_review`: résumé 1–2 pages, letter 1, on the exact rendered version and hash.
- **Live evidence (M1b):** `evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/` (provenance and excerpts are in `evidence/workflow/README.md`). It is a single user-run live workflow: 1 handoff, 0 returns, 14 requests, $0.034695 known, $0 uncertain, $0.15 cap. The requested model is `gpt-5.4-mini`; the API-reported model is `gpt-5.4-mini-2026-03-17`.
  - The LIVE Scout selected `handoff_to_preparer` (event 9).
  - The LIVE Preparer saved `resume-v1`, which rendered to 2 pages, and `cover_letter-v1`, which rendered to 1. It tried to queue (event 25) and was refused by Python because the posting had not been read (event 26). It then chose `read_posting` (event 27) and queued the same versions (events 29–30).
  - **Do not rerun this scenario live.**
- **Still SCRIPTED only (with real tool execution):** the 3 → 1 page revision, the Preparer → Scout return, refusal of an unsupported credential claim, and every non-success stop path.
- **Test command:** `pip install -r requirements.txt`, then `python -m unittest discover -s tests -t . -v` from the repo root (use `.venv/Scripts/python` on Windows or `.venv/bin/python` on Linux). Expect 792 tests, OK (1 skipped outside a Git checkout; `test_reservations` two-thread race can rarely report the equally valid "already queued" refusal under load).
- **Traces:** `runs/` holds routine output and is gitignored. Curated traces are copied into `evidence/`, byte-identical, with provenance and redaction notes. Do not edit earlier traces. New traces record `requested_model`, `api_reported_model`, and `cached_input_tokens`, with `null` meaning unknown.
- **M2, the independent judge and revision cycle, is complete and pushed.** It has three commits: the policy commit `5a821c0`, the judge commit `36d4982`, and an evidence/docs commit on top of them.
  - Judge entry point: `aiapply/judge.py::review_pair`, made by `make_reviewer`, reachable only through the Preparer tool `request_review`. It is a separate call with its own instructions, fresh input (posting, the 12 evidence records with refs, the exact pair as passages), and strict JSON output.
  - Code validation (`validate_review`): document and version, excerpt in document, ref resolves, quote in record. Any failure → `invalid`. Status: invalid → blocked → clear.
  - Release (`PreparerWorld._clearance`): `queue_for_review` needs successful in-limit renders **and** a `clear` review bound to the exact versions and hashes, the posting-text hash, the profile version, and the judge-instructions hash. Edits invalidate both. A passing package is still an unapproved draft.
  - Limits: judge calls use the shared `StepCounter` and `Budget`. An unfundable or uncertain-cost judge call stops the Preparer at once (`ToolResult.stop`), with its drafts kept.
  - Trace v2 for replay: `tool_sets.json`, `preceding_event`, `selected_by`, `session`, `at`, `response_id`, `artifacts` (relative to the run dir), `input_snapshot`, `model_input` events, and code-derived `judge_cycles`. See `docs/replay_ui_requirements.md`.
  - Dev eval fixture: `evals/judge_cases.json` (8 frozen development cases). Fresh cases are needed for the final evaluation.
  - SCRIPTED replay: `evidence/workflow/SCRIPTED-m2-planted-claim-0388-wf-20261116T022123Z-061467/`.
  - INC-004 (induced): a mutation experiment found a test gap (an ignored judge stop signal); fixed.
- **Live evidence (M2):** `evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/`. It is the single live judge run (12 requests: 10 Preparer and 2 judge; $0.032466 known, $0 uncertain), with the walkthrough in `evidence/workflow/README.md`.
  - SEEDED brief and `resume-v1` with "Led a five-person cross-functional team" citing `proj-01`.
  - LIVE judge, event 10: blocked (`inflated_responsibility`, quote "led by the inbound operations manager").
  - LIVE Preparer, event 12: chose `save_resume_draft` → `resume-v2` with the supported SQL contribution. It used the finding's quote and did not reopen `proj-01`.
  - Events 18–19: recheck of (`resume-v2`, `cover_letter-v1`) was CLEAR. Events 21–26: queue refused because the posting was unread, then `read_posting`, then the same pair was re-queued. The package is unapproved, and `resume-v1` was excluded.
  - **The judge missed** the Preparer's unrequested summary edit "a measured result" → "measured results". It is unsupported as worded (`job-01` documents one measured result) but advisory-level. The CLEAR verdict is preserved; see INC-005.
  - The `read_posting` queue refusal repeated (also in M1b). It is recorded as an observation, with no code change.
  - **Do not rerun this scenario live.**
- **Evaluation status:** the release controls worked on one live example. Judge accuracy on the 8 dev cases and on fresh held-out cases is **unmeasured**. Induced incidents: 4 of the 4 required (INC-004, INC-005, INC-007, INC-008).
- **M3, real job boards, job history, and release-time verification, is complete and pushed.** Commits: `6c42c40` (sources), `3e16ae6` (history), `a289ecb` (availability check), `991b818` (INC-006 fix and demos), `347a1cb` (evidence and docs), then the reservation follow-up.
  - **Connected to the normal entry points:** `run_scout` (Scout tools), `run_workflow`, and the Preparer's `queue_for_review`. The model still chooses employers, postings, and decisions.
  - Sources: `aiapply/sources/` (`http.py` bounded client and fixture client; `adapters.py` Greenhouse/Lever; `registry.py`; `availability.py`; `__main__.py` smoke CLI). Boards are in `data/sources/employers.json`: Flexport and Samsara (Greenhouse), Loadsmart (Lever), and 4 fixture boards. Live boards need `--allow-network`.
  - Identity is `provider:board:posting_id`. Greenhouse descriptions are fetched per posting on read (INC-006).
  - Availability (`check_availability`): (1) the official board's posting endpoint (404 = closed; errors = unverified); (2) the provider's own application link, which must answer 200 at a URL that still identifies the posting (a generic redirect = unverified). Only open results are queued; held results keep drafts and record the reason.
  - History: `aiapply/history.py` (SQLite; `--db`, `$AIAPPLY_DB`, or `runs/history.sqlite3`; `:memory:`). `discovered` suppresses nothing. `rejected`, `awaiting_review`, `approved`, and `applied_confirmed` suppress. `approved` and `applied_confirmed` are human-only. One queue row per job; the package is written and renamed before the row is inserted, and duplicates or failed writes are set aside as NOT_QUEUED.
  - Evidence: `evidence/sources/` (LIVE read-only HTTP: smoke before and after the fix, plus a negative control) and `evidence/m3/` (SCRIPTED/SIMULATED walkthrough and the INC-007/008 experiments).
  - **No paid model call in M3.** No LIVE agent has chosen a real job-board posting yet.
  - **Preparation reservation (INC-008 follow-up):** `HistoryStore.reserve/renew/release` (token + 15-minute expiry) is acquired at the Scout's handoff before any Preparer or judge request. The owner renews it before every paid call (the Preparer loop and the judge guard), and `try_queue` checks the token. Another run sees "preparation in progress (run …)" and makes 0 Preparer and 0 judge requests (`evidence/m3/concurrent-reserved/`). The table is created on open, so older databases upgrade in place. Tests: `tests/test_reservations.py` (controlled clock).
  - **Grader examples:** (1) Samsara, 2026-11-16T03:41:22Z: employer page 302 → generic page **200**; 03:41:24Z: the official posting endpoint returned **404**, so the job is CLOSED (`evidence/sources/LIVE-generic-page-vs-endpoint-20261116T034124Z.json`). A published posting can still be closed in practice if the employer leaves it online. (2) Duplicate spending: before the fix, each process made 8 Preparer and 1 judge requests; after, the loser made 0 and 0.
  - **Evidence labels:** LIVE HTTP verified the boards and posting links; the board counts are dated snapshots. SCRIPTED choices exercised the Scout and queue paths. A live model choosing a real posting is **unverified**.
- **M4a, the public read-only demo, is complete and pushed (`88844d9`).** Its views were folded into the workspace below.
  - Launch: `.venv\Scripts\python -m streamlit run streamlit_app.py` (Windows), then http://localhost:8501.
  - Read-only adapter: `aiapply/replay.py`. `CATALOG` is the allowlist of tracked runs (`m1b-live` = Demo A, `m2-live` = Demo B, `scripted-overlong` and `scripted-return` = Demo C, plus M1a, the M2 scripted run, and M3 runs). `decisions()` normalizes trace formats v1 and v2. `resolve_artifact()` maps refs, including old `runs/` paths and backslashes, only to allowlisted files inside each bundle. `queue_items()` builds the review queue; `availability_example()` builds the Samsara case.
  - App: `streamlit_app.py`, with views for the Review queue, Agent activity, Job-board check, and About. Deep links are `?page=&run=&seq=`, validated. `.streamlit/config.toml` sets viewer mode.
  - Guarantees, tested in `tests/test_ui_replay.py`: no API key needed; no OpenAI SDK, judge, provider, or history import while browsing; no evidence writes; no database created.
  - Browser check: Playwright with installed Chrome clicked through the queue, both live packages' downloads (SHA-256 matched the tracked files), Demos A/B/C, the job-board check, and a phone profile (36/36 desktop and 5/5 phone checks; the tooling was kept outside the repo). The PDF preview is text-only, because the `st.pdf` component did not render in headless Chrome. The original PDFs download.
- **M4 workspace redesign (pushed: `db274a1`, `24f0fd5`, handoff `1f5a3d5`): discovery/preparation split.** Its sample-mode UI was replaced by the live workspace below; the code paths remain for tests.
  - `aiapply/workspace.py`: `run_discovery` (Scout in discovery mode: `recommend_posting`, `skip_posting`, `ask_candidate`, terminal `finish_search`; up to 10 recommendations; **no Preparer or judge request, no reservation**) and `prepare_selected` (the Preparer starts from the selected posting's saved brief and the same profile version). One `Allowance` ($0.50) spans both; discovery may use at most $0.25. `run_workflow` is unchanged for the regression tests and historical demos.
  - Reuse before paid work: the same candidate, profile version, posting identity, and posting text reopen the queued package with no request. Changed evidence or posting text keeps the older package (`superseded_packages`) and needs an explicit new version. `purge_run` removes one run's files and reuse entry (never an active run, never a stale version, never outside the workspace root); the `spend` table is append-only, so purging refunds nothing.
  - Candidates: `data/candidate/candidates.json` (Dana, Priya Raman, Marcus Oyelaran; all synthetic) and uploads via `aiapply/candidates.py::validate_upload` (actionable errors; unknown sections refused, not dropped; uploads get a random `upload-…` ID and never enter Git). Profiles may now have a `## Certifications` section (Dana's version is unchanged).
  - Job history is scoped by candidate (`HistoryStore(candidate=…)`, `for_candidate`); older databases migrate in place and their rows are assigned to Dana.
  - SCRIPTED samples: `aiapply/samples.py` (written plans; real tools). Tests: `tests/test_workspace.py`.
  - Its five-tab sample app and 53/53 browser check were superseded by the live workspace (below).
- **M4 live workspace (implemented 2026-11-26; commits after `1f5a3d5`):** the agreed live journey. Sign in -> select/upload a named profile -> Find jobs (real Greenhouse/Lever, U.S.) -> preview -> select -> Prepare application -> preview/download.
  - Accounts and sessions: `aiapply/accounts.py` (argon2-cffi 25.1.0, server-side session tokens, throttling, settings `paid_enabled`, `global_allowance_usd`). Operator CLI: `python -m aiapply.admin` (add-user, set-password, disable/enable, allowance, list, paid on|off|status, global-allowance, spend, migrate-legacy --owner). Data root `$AIAPPLY_DATA_ROOT` or `runs/app` (gitignored).
  - Account workspaces: `aiapply/accountspace.py` (per-account `workspace.sqlite3` + `runs/`; profiles with stable IDs, unique names per account, kept versions keyed by full-text hash; runs index; dismissals; `resolve_artifact` confines downloads to the account). HistoryStore takes `base_dir`, so package paths are relative to the account root.
  - Spending: `aiapply/ledger.py` (`LedgerBudget`: atomic per-request reservation against journey $0.50 / discovery share $0.25 / account / application / paid switch; known, uncertain, released; additional preparation from the same search = new $0.25 journey). `call_model` releases never-sent requests and reports the ledger's refusal.
  - Service: `aiapply/live.py::Workspace` (authorize before every call; only `find_jobs`, `prepare`, `resume_job` can spend; `runtime_problems` reports a missing key or paid switch instead of substituting). Verification doubles only via `AIAPPLY_PROVIDER_FACTORY` / `AIAPPLY_SOURCES_FACTORY` (`tests/live_fixture.py`), labelled TEST DOUBLE.
  - Scout: U.S. filter (`aiapply/sources/location.py`, unknown stays visible), `fit_strength`, memory in `check_history`/`get_candidate_evidence` (`memory_retrieval` events), memory-backed `ask_candidate`, focused reassessment after an answer, discovery context compaction. Results ordered by fit; fetched/listed/read/assessed/recommended counted separately.
  - Preparer: memory in the handoff, shared two-question limit, at most 3 completed judge reviews -> status `needs_attention` with exact unresolved claims; technical failures keep their real reason (`technical_failure`).
  - Memory: `aiapply/memory.py` (two distinct questions per profile/job; job or profile scope; revisions; uses with run and event; confirmation after a related profile update; skipped/pending never facts).
  - UI: `streamlit_app.py` (Jobs, Scout, Preparer, Judge, History & Memory, Evaluation, Deployment) and `aiapply/story.py` (plain-language stories from recorded events; replaced `aiapply/explain.py` in the UI redesign).
  - Bounded paid smoke test: `python -m aiapply.smoke --user USERNAME` ($0.15 total, synthetic profile). **Not run yet:** no key was available to Claude Code. No paid model call has been made in this milestone.
  - Verified: 242 offline tests (no key); real browser 41/41 (desktop + Pixel 5) against a verification server with offline doubles; real legacy data migrated into a verification account (52 files, repeatable, source unchanged); read-only live board check on 2026-11-26 (Flexport 212, Samsara 299, Loadsmart 13 postings; availability "open" on a sample of each).
  - **Pending UI corrections (requested by Sathya 2026-11-26; next focused change, not yet implemented):**
    - When search is disabled, the empty state must not tell the user to click Find jobs. (Done 2026-11-26 with the discovery change.)
    - Ordinary users see a concise availability message; environment-variable names and administrator commands go in an admin-only expandable section.
    - Replace the long spending paragraph under Find jobs with a short search-cost limit plus an expandable balance explanation.
    - Show the selected profile name once in the page header (today it appears in the selector and again in a "Profile:" line).
  - **Broader discovery (2026-11-26, commits after `850a113`):** first real search (Sathya, Dana, `search-20261126T200704Z-7d3c2e`, 16 requests, $0.052179) stopped after 4 assessments because the LIVE Scout chose `finish_search` ("enough strong matches") while search results were cut at 25 by posting ID with no paging (INC-009, discovered; run kept as evidence). Now: 25 verified boards in `data/sources/employers.json`; `aiapply/sources/pool.py` (prefetch with cache, concurrency 6, retries; local ranking; batches); Scout tools `next_candidates`, paged `search_postings`, `finish_search(reason)` (target_reached refused below target); `POOL_DISCOVERY_INSTRUCTIONS` (target 10, assess every hard requirement, implied requirements met, adjacent evidence not met); stop categories; `Workspace.search_overview` / `continue_search` (same journey, never re-assesses); compact Jobs rows and a Scout-tab coverage table. Setting `search_target` (default 10). Tests: `tests/test_catalog.py`, `tests/test_discovery_pool.py` (SCRIPTED doubles in `tests/pool_fixture.py`). **No paid rerun yet.**
  - **First live continuation (2026-11-26, run once):** Dana's original search continued against 24 boards (Spotify excluded: no employer-controlled evidence) with `continue-search --max-usd 0.10`: 12 requests, $0.045407; cumulative discovery $0.097586 (28 requests). Stopped `budget_exhausted`: the next request's conservative upper bound ($0.0554) exceeded the $0.0546 left of the run's $0.10 limit. Two batches requested; 4 newly assessed (1 recommended: Flexport Senior Financial Analyst, with two hard requirements not established; 1 skipped; 2 questions pending: ITAR U.S.-person status and relocation to Costa Mesa), 1 more read but undecided; 711 candidates remain. Cumulative: 4 recommendations, all Flexport. Sanitized summary: `evidence/workspace/`. Review flag on `greenhouse:flexport:8011615` (freight-procurement economics unresolved). Observation: the byte-based cost upper bound (~10x actual) is what limits a capped continuation, not actual spend.
  - **Qualification and cost fixes (2026-11-26, INC-010):** `recommend_posting` refuses an assessment with an unresolved hard requirement; stated material requirements omitted from an assessment are flagged (`aiapply/scout/requirements.py`); status `candidate_confirmed` cites an answered memory id; preparation refuses unresolved jobs. Current states = historical assessment + `assessment_corrections` (`python -m aiapply.admin correct-assessment`; originals never edited). Setting `search_preferences` (default U.S.-wide, no relocation restriction): a preference, not evidence; location questions refused; legal-eligibility questions allowed; memory status `resolved_by_preference` (`resolve-memory`). Cost: `InputAnchor` (previous reported input count + byte bound of new/changed items; never above the byte bound); Scout output cap 1,500; compact tool JSON; stops name the binding limit; `run_cap` (test cap) separate from the search's remaining share. Ranking: core matches capped at 2, seniority/early-career/role-family adjustments from the profile; read-but-undecided postings resumed first from saved text. Dana's current states corrected: 2 eligible (Flexport Global Operations Specialist and Associate), transportation strategy and supplier quality await one focused question each, ITAR question pending, Senior Financial Analyst skipped. Dev cases: `evals/live_dev_cases.json`. Remaining search share $0.152414.
  - **Second live continuation (2026-11-26, run once, no test cap):** `search-20261126T233106Z-b9c700`, 28 requests, $0.122481; cumulative discovery $0.220067 of the $0.25 share ($0.029933 left; the next request needed up to $0.0315). Formlabs resumed from saved text; 6 batches; 9 assessed: 5 questions (NetSuite certification, Coupa, Top Secret clearance, ERP master data, healthcare/finance/insurance experience), 4 skips, 0 new eligible matches; one DoorDash posting read but undecided. Consistency check refused 2 recommendations (#38, #76) and the model then asked. Anchored reservations on 27/28 requests (1.2-2.4x reported input). Development findings (three questions should have been skips; one skip listed relocation despite the preference) are in `evals/live_dev_cases.json`. Search can no longer be continued usefully within its share. Eligible matches: 2.
  - **Clarification review and first live preparation (2026-11-27):** refusals now state only the inconsistency; ask_candidate is refused with more than one unresolved or any contradicted hard requirement; absent means absent in a comprehensive profile; `accepted_by_preference` for location conditions; memory status `superseded`. Dana: 3 questions superseded (Formlabs, Coupa, Oscar; jobs skipped), 5 active. One live preparation of Flexport Global Operations Associate (`prep-20261127T001449Z-2e6c88`): returned to the Scout after 5 requests, $0.022645, no Judge, no package, on stale gap notes (INC-011, fixed; no retry). Journey spend $0.242712 of $0.50. Original search files restored byte-identically. Eligible now: Global Operations Specialist only; the Associate role is held with its return reason.
  - **Retry (2026-11-27):** clarification rule corrected (up to two focused questions; no count-based refusal; "not documented" is a screening reason). Reassessment: the Associate hold came solely from stale notes; the degree is preferred (correction 16); recommended again (17, cites INC-011). One authorized retry `prep-20261127T003204Z-c6a024`: 13 requests, $0.05425, drafts 2 + 1 pages, one Judge review INVALID (advisory finding without a cited record), the Preparer returned the job (INC-012). No package; job held; drafts downloadable as unreleased. Journey $0.296962 of $0.50. Open question for review: whether an invalid advisory finding should invalidate the whole review.
  - **First real package (2026-11-27):** review recovery (INC-012 fix: invalid reviews are not findings; bounded Judge correction within 3 calls; requirement_not_evidenced; Preparer instructions separate wording from evidence) and the letter's Re: line no longer shows the internal posting ID. Attempt 3 `prep-20261127T010203Z-d6de3b` (correction 18 cites INC-012): QUEUED, 14 requests, $0.055183; Judge BLOCKED "shipment execution" -> Preparer saved resume-v2 -> CLEAR; resume-v2 2 pages, cover_letter-v1 1 page. Journey $0.352145 of $0.50. Evidence `evidence/workspace/LIVE-dana-package-20261127/`. Judge miss INC-013.
  - **UI redesign (2026-11-27, local commit, not pushed; awaiting Sathya's visual review):** plan in `docs/ui_redesign_plan.md`. Stateful `st.tabs` navigation (programmatic switches set `ss.page`, `ss.jobs_sub` + `jobs_force`, `ss.hist_sub` + `hist_force`; never the `default` argument). Jobs: Your profile / Find jobs / Your jobs with Matches, Needs your answer (questions and jobs needing another look), Prepared, Dismissed. Scout/Preparer/Judge share `ss.view_run`; a preparation run's Scout page shows the search run that assessed that job (Scout events only). `aiapply/story.py` builds every explanation from recorded events (revisions from saved drafts, loops only when exercised, options from `tool_sets.json`, documented Judge misses INC-005/INC-013). Fixture mode `AIAPPLY_FIXTURE_JUDGE=revise`. Verified: 314 offline tests; browser 61/61 on a copy of the real data (no key, paid off). No paid calls.
  - **UI refinement (2026-11-27, local commit after `1ed9064`, not pushed):** compact header (profile selector + account menu with balances); Jobs: View/Upload profile under the header, one Find jobs card (cost or unavailable reason beside the button), Matches as 10 compact rows with a detail panel (desktop) or focused view with Back to matches (phone; containers keyed `desk-…`/`mob-…` are hidden by CSS per width), requirements collapsed and grouped by the posting's headings (`story.posting_sections`/`requirement_source`/`requirement_review`), question rows (`row-ans-…`), Prepared with both downloads visible. Preparer: Application result → Feedback and revision (`revision_block`, `story.repair_explanation`, LIVE-only "wasn't predefined") → Explore the decisions (left-aligned timeline `tl-…`; options via `story.option`, past tense via `story.did`: a refused save is "Tried to save the application"). Judge reuses `revision_block`. Scout: scoped counts and `story.KNOWN_RUN_ISSUES` (INC-009). Theme primary `#1f4f8f`. Tests: `tests/test_ui_refinement.py`, rewritten `tests/test_app.py`. Browser 121/121 (fixture + real-data copy, desktop + phone). Notes and remaining issues: `docs/review/ui_refinement_2026-11-27.md`.
  - **Correction 19 (live data, 2026-11-27):** Global Operations Specialist degree item recorded required; the posting says preferred. Recorded with `admin correct-assessment --preferred` after a backup (`runs/app/backups/workspace-sathya-before-correction-19-…`); type only, still recommended. The three "You will" duties were resolved later as corrections 20-22 (see the duty follow-up).
  - **Duty follow-up (2026-11-27, local commit, not pushed):**
    - **Corrections 20-22 (backup `runs/app/backups/workspace-sathya-before-duty-corrections-20261127T183155Z.sqlite3`):**
      the Specialist's three "You will" items are recorded as job duties (`admin correct-assessment --duty`, new
      column `assessment_corrections.category`). Shipment execution and external partner communications are not
      established as prior experience; metrics/data quality is met. The job is still recommended (the required
      spreadsheet and English items are met). Duties never gate.
    - **One classification:** the UI groups by `requirements.requirement_category` (the gate's classification), with
      heading disagreements shown as notes. Headings are read by the shared `requirements.posting_items`/`heading_kind`.
    - **Phone:** the profile selector has a full-width row, plus a full-name caption over 30 characters. View job scrolls
      to the heading, and Back to matches restores the list offset (`scroll_script`).
    - Verified in Chrome device emulation (not a physical phone). Notes: `docs/review/ui_refinement_2026-11-27.md`.
  - **Nested headings (2026-11-27, local commit, not pushed):** `requirements.posting_items` keeps the section's type
    through neutral sub-headings ("Requirements > Hard Skills" stays required; "Preferred qualifications > Hard
    Skills" preferred); typed headings change it; closing headings (About, Benefits, Salary, notices) end it; an
    unclear heading after a required section gives kind `review` (shown, not gating). Bullets under a trait
    sub-heading ("Soft Skills") are traits (existing policy). "What We Require" and "Core Responsibilities" are
    recognised. One item-level preferred rule (`item_preferred`) for gate and display. `current_state(...,
    posting_text)` re-reads the saved posting (recorded items never dropped); the display lists not-assessed and
    review lines from that same state. Saved data: no eligibility change. Tests: `tests/test_nested_headings.py`.
    Open limitations: "Excellent" can still match the `excel` pattern; the new tests fail on the old code only on
    import (not shown to detect the old behaviour); the review-lines table is unit-tested but not browser-checked.
  - **Evidence and review reliability (2026-11-27, local commit, not pushed):** notes in
    `docs/review/evidence_review_reliability_2026-11-27.md`; cost analysis and the proposed (unrun) model comparison
    in `docs/model_cost_comparison.md`.
    - INC-013 investigated: the Judge had all 12 records and no Scout or Preparer justification (input rebuilt from the
      recorded hashes). The Scout's "client-facing communication: met" rests on internal managers only. A proposed
      correction to not_established (the job would become held) is **not applied**.
    - Judge contract: per-passage `coverage` (supported / no_factual_claim / finding, with refs), finding `dimension`,
      `writer_cited_refs` labelled as claims. Software checks coverage, refs and quotes. Live output must include
      coverage; old scripted fixtures are exempt (scripted mode or `legacy_judge_fixture`).
    - Additional evidence (`aiapply/additional_evidence.py`, `memory.evidence_meta`): saved answers cited as
      `ae:<memory id>@v<n>`, always with their question. They are versioned, can carry the candidate's limit, and
      are active, conflicting or replaced. The old job-only scope is kept for old answers; there is no scope choice.
      Each preparation has a fixed snapshot shared with the Judge and bound into the review key and the package
      manifest; reuse reports a changed snapshot.
    - Tests: `tests/test_evidence_review.py` (expected outcomes first in `evals/evidence_review_mechanics.json`).
      Fresh Judge cases for human labelling are in `evals/judge_fresh_cases.json`, with labels blank.
  - **Closeout (2026-11-28, local commits, not pushed):**
    - INC-013 correction applied (corrections 23-24, question `mem-07a155d547`; backups `runs/app/backups/*-before-closeout-20261128T004640Z.sqlite3`).
    - Package views show the later-review notice.
    - Judge: complete-claim rule, `review_output_cap`, incomplete output treated as invalid.
    - Ledger: `authorize-experiment` (an isolated, capped, expiring journey; the app's paid switch is not changed).
    - Judge-only development comparison, run once: $0.036217 known, $0 uncertain. gpt-5.4-mini agreed on 3/4 and
      gpt-5.6-luna on 1/4; luna alone blocked the INC-013 claim. No model change.
      (`evidence/experiments/judge-dev-20261128/`).
    - Human labelling: `docs/evaluation/judge_fresh_cases_labelling.md`.
  - **Judge severity policy `severity-2026-11-28` (local commit, not pushed; no model calls):**
    - unsupported_claim, inflated_responsibility and contradiction must be blocking. The validator rejects them when
      advisory and never rewrites them.
    - Optional or preferred qualifications never excuse an unsupported claim.
    - New advisory-only `wording_suggestion`.
    - `review_policy` is recorded on each review event.
    - The development scores (3/4, 1/4) are unchanged; the offline policy check is labelled separately in the
      evidence README.
    - Tests: `tests/test_severity_policy.py`.
  - **Judge review policy `material-2026-11-28` (local commit, not pushed; no model calls):**
    - The standard is material factual misrepresentation, not literal wording.
    - Accepted: paraphrase, ordinary phrasing, contribution to team outcomes, coursework skills.
    - "Needs revision" in the UI (internal status `blocked`). New always-blocking `unsupported_employer_claim`, checked
      against the posting only.
    - The eight "fresh" cases are now a rubric-calibration set (AI-assisted human review,
      `evals/judge_calibration_2026-11-28.json`). fresh-08 is unsettled.
    - Independent labelling needs five new blind cases.
    - Tests: `tests/test_material_policy.py`.
  - **Evidence + baseline milestone (2026-11-28, local commits after `dee34a7`, unpushed; dee34a7 pushed):**
    - Ordinary uploads: `aiapply/ingest.py` + `upload_sources`. Renata Okafor is a 4th built-in synthetic profile.
    - "Excellent" no longer matches Excel.
    - Preparer tool `record_evidence_plan` (a release condition in the workspace: citations must match the plan).
    - `aiapply/baseline.py` (rules `baseline-rules-2026-11-28`; zero model calls; generated before the Preparer from
      the same snapshot; reused per inputs key; discovery keyword ranking).
    - `aiapply/comparison.py` (rubric `compare-2026-11-28`; one blinded A/B request under the preparation budget;
      results in `comparison.json`; human feedback table `comparison_feedback`).
    - UI: Preparer "Evidence selected for this job" and "Compare approaches"; Scout rule-based ranking.
    - Tests: `tests/test_ingest.py` and `tests/test_baseline_comparison.py` (SCRIPTED; mechanics only).
    - No paid calls.
  - **Offline gaps closed (2026-11-29, local, unpushed):**
    - Saved answers end to end: `tests/test_renata_selection.py`.
    - Baseline rules `baseline-rules-2026-11-29`: answer statements only, no Q/A markup.
    - Discovery: `listing_pool.json` plus `discovery-rules-2026-11-29`, with listing-level and read-subset scopes kept
      separate.
    - SCRIPTED Renata selection scenario (`AIAPPLY_FIXTURE_PREP=renata_selection`).
    - The experiment authorization does not cover the app's search or preparation flow (it needs the paid switch), so
      a live Renata test needs explicit approval to switch paid execution on briefly.
  - **Baseline presentation (`baseline-rules-2026-11-30`, local, unpushed):**
    - The summary uses "role at organisation"; one-line records are grouped as bullets.
    - Certifications and courses are kept only when relevant; older roles only when they score well.
    - Conservative answer rendering (no negation or hedge), with every answer logged in `selection.json`.
    - The shared renderer keeps headings with the text that follows them.
    - Tests: `TestBaselinePresentation`.
  - **Live Renata journey (2026-11-28, run once, authorized; local, unpushed):**
    - Search `search-20261128T053817Z-30f043`: 44 requests, $0.219884; stopped on the discovery share. 2 recommended
      (DashMart held by code: one required item not assessed), 1 question pending (U.S. person, Anduril), 11 skipped.
    - Preparation `prep-20261128T054038Z-9f84db` of DoorDash Merchant Onboarding: queued. 12 requests, $0.063938
      (Preparer $0.040160, Judge $0.015793, comparison $0.007985).
    - Plan: 5 included, 6 condensed, 11 omitted, with no change after render.
    - Judge CLEAR; the comparison preferred the agentic pair.
    - Journey total $0.283821, $0 uncertain. Paid execution is OFF again.
    - Evidence: `evidence/workspace/LIVE-renata-journey-20261128/`.
    - Defect fixed (`30a5998`): pool batches now record job metadata, and the Prepared card falls back to the
      manifest.
    - **Do not rerun.**
    - **Yield audit (2026-11-28, records only):** `docs/review/discovery_yield_audit_2026-11-28.md`.
      - The bottleneck is the title shortlist: polluted core terms, prefix collisions, and a 68-way tie broken
        alphabetically, so Anduril dominates.
      - Then eligibility-blocked defense reads ($0.121 of $0.220) and uncompacted decision context.
      - Three fixes are proposed; none is implemented.
  - **Discovery fixes (2026-11-28, local, unpushed; no model calls):**
    - Ranking `ranking-2026-11-28` (`aiapply/sources/pool.py`). Dev labels were frozen first in `177b583`
      (`evals/ranking_dev/`); Renata P@36 went from 0.17 to 0.44.
    - Persistent progress: `aiapply/progress.py`, with `Workspace.rows` aggregating every session. Discovery lock and
      request IDs live in `accountspace`.
    - Shared questions: `question_links` in `memory.py`.
    - Decision compaction and the `review_assessment` tool.
    - Truthful held results; materiality judged per sentence; `listed_as_preferred`.
    - Measurements: `evals/discovery_context/`. Tests: `tests/test_discovery_progress.py`.
    - Proposed live corrections are listed in the audit addendum; none is applied.
  - **Session closeout (2026-11-28, local, unpushed; no model calls):**
    - The $0.01 continue gate was replaced by an explicit, confirmed "end this session and start a new one".
    - `Ledger.close_discovery` / `discovery_closures` records the unused allowance, writes no spending row and
      transfers nothing.
    - `Workspace.start_new_session` / `close_discovery_session` are shared by the UI and `admin new-session` /
      `close-discovery` / `session-status`. A plain `find_jobs` is refused while the current session is open.
    - Tests: `tests/test_session_closeout.py`.
  - **Second Renata session (2026-11-28, run once):** `search-20261128T142136Z-35ac4a`, 37 requests, $0.129487;
    evidence in `evidence/workspace/LIVE-renata-session2-20261128/`. **Do not rerun.**
    - Its one recommendation (Anduril 5165121007) credited four undocumented required items. Corrections 25-29 held
      it (backup first; the original is kept), so the session found 0 confirmed eligible matches.
    - Cause and proposed fix: `docs/review/unsupported_recommendation_5165121007_2026-11-28.md`. "Met" currently needs
      only a resolvable reference. The proposal adds a support passage and connection, plus a one-time reminder for
      named systems, industry, legal status and travel. Development cases are in `evals/assessment_support/`.
    - Proposed, not applied: corrections for 5165232007 and 5270133007.
  - **Required-item support (`support-2026-11-28`, local, unpushed; no model calls):**
    - A recommendation's required "met" items must carry the posting's wording, support passages copied from the
      cited records, and an explanation (`aiapply/scout/support.py`, `_REQUIREMENTS_SUPPORTED`). Software checks
      quoting only.
    - Named systems, industries, credentials, legal status, travel and years get one reminder when not shown, then
      the recommendation is held.
    - The target is never a quota. The comparable-systems line was replaced.
    - Withdrawn questions no longer invalidate assessments.
    - Corrections 30-33 were applied to 5165232007 (skipped; clearance question superseded) and 5270133007 (still
      waiting on the U.S.-person question).
    - Development cases: 8/8 unsupported reminded, 5/6 supported accepted (con-04 needs the quoted alternative).
      These are scripted, not live accuracy.
    - Tests: `tests/test_assessment_support.py`.
  - **Fixed-case live support check (2026-11-28, run once, authorized $0.10):**
    - 7 requests, $0.055679. Evidence: `evidence/experiments/support-fixed-cases-20261128/`.
    - Five cases ran, all with correct or acceptable qualification outcomes. Only fx-03 was a fully supported
      assessment. fx-06 was refused for stitched quotes, then accepted with date-only quotes: an acceptable decision
      with insufficient support for one requirement.
    - One case was not run (budget; not a model failure).
    - No qualifier reminder or hold was observed live.
    - Discovery output cap is 4,000. `Ledger.revoke_experiment` and `admin revoke-experiment` exist.
    - **Do not rerun.**
  - **Structurally empty support (`support-2026-11-28b`):**
    - A required "met" item whose passages are only dates, an evidence ID or a generic heading is refused with a
      concise observation.
    - Short specific passages (degree, certification, role title, named system) are accepted.
    - This is structural only, not semantic validation.
    - Future efficiency consideration (not changed): the 4,000-token discovery output cap adds $0.01125 to each
      request's worst-case reservation.
  - **Samwise Gamgee demonstration profile (2026-11-28, offline, local, unpushed):**
    - Source: `resume-agent-demo` commit b6d665d; original kept; normal ingest. Built-in `samwise-gamgee`.
    - Ingest fixes: front matter is metadata, and "Contact header" is contact (never evidence). The ingest version
      string is unchanged.
    - Line refs `<record>.<n>` (with title and context) for the Preparer, Judge and plan/citation checks; the Scout
      view is unchanged.
    - SCRIPTED contrasting selections: `tests/samwise_fixture.py`, `tests/test_samwise_selection.py`.
    - Report: `docs/review/samwise_demo_profile_2026-11-28.md`.
  - **Samwise live preparations (2026-11-28, run once, authorized $0.25):**
    - 29 requests, $0.149727. Both attempts were incomplete: the 2nd Judge request did not fit the operator-chosen
      $0.125 per-attempt cap.
    - Pages: résumés 2, letters 1; no shortening was needed.
    - Model cited individual lines, but its plans stayed record-level.
    - Generated-data qualifiers were dropped and the expected degree was shown as completed; the Judge missed both.
    - The Judge input lacks the posting location (a false "Dallas" finding).
    - Evidence: `evidence/experiments/samwise-live-preparations-20261128/`. **Do not rerun.**
  - **Fixes from the Samwise live runs (2026-11-28, offline, local, unpushed):**
    - The harness uses one shared cap.
    - Release plan/citation checks now run before a paid review.
    - The posting and its listing metadata come with the Preparer handoff.
    - Line-cited records need line-complete plans.
    - The UI separates planned, cited and left-out evidence.
    - Baseline `baseline-rules-2026-11-30b` keeps dated education lines and data-provenance lines.
    - Judge policy `material-2026-11-28b`: four material qualifications, plus the posting location and provenance
      in its input.
    - Report: `docs/review/samwise_live_fixes_2026-11-28.md`.
  - **Run views and review workspace (2026-11-28, offline, local, unpushed):**
    - Judge/Scout/Jobs show recorded in-app activity only.
    - Evaluation is static, plus the selected run's recorded comparison.
    - One `comparison_view` is used on Preparer, Judge and Evaluation.
    - Known claim problems show "Review this claim before using the document".
    - Experiment review workspace: `runs/review/samwise-experiments-20261128/data` with `AIAPPLY_REVIEW_WORKSPACE`
      (port 8502).
    - Report: `docs/review/run_views_separation_2026-11-28.md`.
  - **Final integration, offline part (2026-11-29, committed before any paid call):**
    - Plain-language pass across the app (budget stops, unfinished reviews, "your experience"); technical details
      collapsed.
    - Evidence section: "Included in your documents" / "Included in the latest drafts", grouped by entry with each
      referenced line, its source, where it appears and the recorded reason. Saved answers are always shown with
      their question.
    - Comparison rubric `compare-2026-11-29`: per-document verdicts with reasons and quoted examples; old pair-level
      records are shown as recorded.
    - Evaluation explains the rule-based version and the AI Apply approach.
    - Scripted, live-model and fictional-posting labels; compact Scout results read correctly ("None at None" fixed).
    - Preparer output cap raised to 6,000 (a complete line-by-line plan did not fit 4,000); comparison cap 4,000.
    - Report: `docs/review/integration_milestone_2026-11-29.md`.
  - **Real Samwise discovery (2026-11-29, run once, authorized; normal account):**
    - `search-20261129T180234Z-964e0b`: 31 requests, $0.130291 known, $0 uncertain.
    - 10 postings read: 0 recommended, 2 questions pending, 8 skipped.
    - The Scout ended the search itself with $0.119709 of the discovery share unused and 523 listings not reviewed.
    - Evidence: `evidence/workspace/LIVE-samwise-discovery-20261129/`.
    - **Paused** at Sathya's request for the repository move to the BUAN6V99Team1 organization. No answers, no
      reassessment, no preparation, no further discovery. Keep both questions and the remaining allowance unchanged.
  - **Refill, reset, early-stop fixes (2026-11-29, offline checkpoint):**
    - Jobs refills to 10 ACTIVE matches (`live.is_active_match`). No paid discovery at 10 or more.
    - Tabs: Matches, Needs your answer, Needs attention, Prepared, Dismissed. Dismiss and restore are recorded in
      `job_events`.
    - "Reset this profile's activity" (`AccountSpace.reset_activity`, `Workspace.reset_profile_activity`): spending
      kept, open session closed, `profile_resets` audit row.
    - Early stop: the Scout now sees the real budget in `next_candidates`; `finish_search` `budget_low` is refused
      unless the budget is low.
    - Fixed character-split ranking explanations; senior titles are judged by years in the matching role.
    - Filler words no longer mark unrelated jobs stale.
    - Report: `docs/review/refill_reset_earlystop_2026-11-29.md`.
  - **Samwise reassessment and continuation (2026-11-29, run once):**
    - 23 requests, $0.075423; discovery total $0.205714; $0.044286 of the share left.
    - No decision was recorded: the two reassessments hit the 8-step limit, and the continuation hit 3 invalid
      actions.
    - Two defects were fixed offline afterwards: reassessments open the saved posting by ID, and saved answers can
      be cited for contradicted or not-established requirements.
    - Evidence: `evidence/workspace/LIVE-samwise-reassess-continue-20261129/`. **Do not rerun without approval.**
  - **Recheck reliability (2026-11-29, offline; no model calls):**
    - A targeted recheck gets the job's saved posting and full question and answer, decides only that job, and ends
      on its decision.
    - Answers can be cited against unmet requirements.
    - An identical repeated refusal stops the run (`repeated_invalid_action`).
    - `Workspace.recheck_answered_jobs` halts later stages after a stage that recorded nothing.
    - "Ready to recheck" tab.
    - End-to-end tests: `tests/test_recheck_answered.py` (`tests/recheck_fixture.py`).
    - Report: `docs/review/recheck_reliability_2026-11-29.md`. A live recheck within $0.044286 is not expected to
      reach its decision (reservation ~$0.047).
  - **Oscar live recheck (authorized $0.10, 2026-11-29): NOT run.**
    - The normal service cannot close the session and open a new one with a persistent $0.10 discovery cap for a
      targeted recheck only. `new-session` starts a broad search, and its `--max-usd` caps that one run only.
      `resume_job` refuses once the session is closed (a fresh journey would have the default $0.25 share).
    - Session not closed; nothing spent.
    - Budget-stop wording fixed: `budget_low` is a heuristic estimate, never a ledger refusal.
  - **MVP task (2026-11-29, $2.00 authorized; $0.473571 spent, $0 uncertain; pushed):** evidence
    `evidence/workspace/LIVE-mvp-20261129/`. Account allowance raised once, $2.00 -> $3.21279. Ledger total $1.686361
    (384 requests).
    - Sessions: `Workspace.open_session` (closes the current session, opens a normal one, makes no request);
      `start_new_session` = close + open + search; rechecks run in the open session (`tests/test_sessions_open.py`).
    - Samwise: Oscar recheck = supported skip (answer cited as candidate_confirmed; the years-of-modelling
      requirement is not shown); Anduril skipped; discovery 0 recommended. Profile not expanded.
    - Dana: discovery found 1 new match; Flexport Global Operations Specialist attempt 1 stopped at 16 steps
      (mixed whole and line citations; fixed in `2e0d696`); retry `prep-20261129T222842Z-6ca5f6` QUEUED; Judge
      CLEAR; comparison prefers agentic for both documents.
    - **Do not rerun.** Unused authorization is not to be spent.
    - Deployment package: `Dockerfile`, `.dockerignore`, `deploy/` (start, backup/restore, `fly.toml.example`),
      `docs/deployment.md`. Verified in Linux containers (557 tests, health, paid OFF, PDF, backup/restore).
      Recommended host: Fly.io (base configuration estimated at about $6.85/month; not a maximum bill, see docs/deployment.md). Nothing purchased or published.
  - **Discovery coverage milestone (2026-11-29, $1.00 authorized; $0.313247 spent, $0 uncertain; pushed):**
    evidence `evidence/workspace/LIVE-samwise-discovery-coverage-20261129/`; frozen checks `evals/discovery_coverage/`.
    Account allowance lowered once, $3.21279 -> $2.686361 (milestone cap). Ledger total $1.999608.
    - Ranking `ranking-2026-11-29` (occupation groups and adjacency, seniority by occupation, employer/occupation
      caps per batch); 15 verified boards added (39 live). Staged Scout tools: `screen_listings`, `read_postings`,
      `screen_postings`; finalists still go through `recommend_posting`. Listing verdicts persist
      (`listing_screening.json`).
    - Live G: 25 of 176 shown titles judged (fixed: every row needs a verdict). Live H (the one additional session):
      85/85 judged, 26 employers, 8 read, 1 recommendation (unsupported; held by corrections 34-35), 0 eligible.
    - Fixed after H, **not yet verified live**: requirement headings ("What You'll Bring", detached bullets, "What we
      look for"), empty-requirement recommendations refused, budget estimate, candidate role facts in every batch.
    - Acceptance: throughput, false exclusions, skip correctness and recommendation support **not met**. A third
      session needs Sathya's approval ($0.686753 of the milestone left). **Do not rerun without approval.**
    - Screening with candidate context `screening-2026-11-30` (`f06f325`): CANDIDATE SUMMARY in the opening; verdicts
      investigate_first / potentially_relevant / clearly_outside_scope + basis; in-field 'different occupation'
      refused; older title exclusions reopened; mixed 'X; Y preferred' clauses; held-for-review when no requirement
      is identifiable.
    - Live I `search-20261130T004042Z-408ca1` (authorized, $0.184595): 170 titles judged, 1 excluded, 17 read,
      11 decided, **0 eligible**, 2 questions. Remaining failure: prioritisation (164/170 'potentially relevant';
      reads went to senior/specialist roles; 27 realistic in-field roles never read) and one decision error
      (portfolio instruction treated as a requirement). Milestone total $0.497842; $0.502158 unspent and not to be
      spent. **Stopped; no further session without approval.**
    - Sessions J/K (2026-11-30, authorized remainder): saved-prospect shortlist + application-instruction fix
      (`0204b37`), support fixes (`c5c551b`: GD&T-type qualifiers, excerpt hint), credential heading fix (after K, not
      re-run). K read 24 saved prospects, decided 10: 0 eligible, 1 held (DoorDash Associate Manager: degree support
      quoted without the B.S. heading, fixed offline), 1 question; 7 skips catalog mismatch, 3 assessment errors.
      Milestone total $0.759637; $0.240363 unspent. **No further session authorized.**
    - **Fit policy fit-2026-11-30 (pushed):** strong / reasonable / stretch; ordinary unmet requirements are
      disclosed gaps (never marked met). Blocking: unknown or contradicted legal/licensing prerequisite, unsupported
      'met' claim, unassessed requirement. Travel is 'to confirm'. Judge policy material-2026-11-30 (truthful gap
      framing). Workspace.recheck_job (targeted reassessment with a reason). Fixes after live runs: problems reported
      at once, converging refusals, snapshot source for recheck briefs, plan revisions build on the latest plan.
    - Live (2026-11-30): DoorDash Associate Manager, Retail Strategy & Ops recommended (strong; Claude's inspection:
      reasonable); two Anduril skips became pending eligibility questions. Discovery authorization: $0.951253 of
      $1.00. Preparation (separate $0.25; allowance raised $2.686361 -> $2.887614, recorded):
      prep-20261130T031524Z-84428e stopped after 12 Preparer requests ($0.13178; plan revisions replaced the plan;
      fixed offline, not re-run). No package. **No automatic restart; a new attempt needs approval.**
    - **Discovery list ($2.00 authorization, 2026-11-30; allowance $2.887614 -> $4.769394):** 4 normal sessions,
      $0.572457, 75 requests, target reached. Samwise has 13 active opportunities (6 strong, 7 reasonable; 6 are
      DoorDash strategy/ops roles). Unsupported 'met' claims are rejected as claims and shown as gaps (not holds);
      requirements_not_identified holds in Jobs and the preparation gate. $1.427543 unspent, not to be used. No
      preparation.
  - **Final MVP integration (2026-11-30, $1.00 authorized; $0.121316 spent, $0 uncertain; pushed):**
    - One search action: `Workspace.find_more` ("Find more jobs — up to $0.25", a confirmed click; closes the previous
      session with its unused allowance recorded; seeks target minus active; refuses at 10+ with "Your list is full.
      Prepare or dismiss a job to make room."). Session controls are admin CLI only. Dismissed/cleared postings are
      excluded from the pool until restored or deleted. A recheck after a closed session opens a new $0.25 session.
    - Clearing: `clear_all_jobs` (moves cards to Dismissed), `delete_history` (all, or one run with its nested
      preparations and the jobs decided only there; preview `delete_history_preview`), `delete_all_memory`;
      `AccountSpace.purge(scope)`; `reset_activity` = purge all. Each names the candidate, needs confirmation, is
      refused while a run/lock is active, and is request-id idempotent. Answers deleted from Memory turn dependent
      `candidate_confirmed` items into gaps (`_without_deleted_answers`). Tests: `tests/test_clearing.py`.
    - PDF profile upload (`candidates.pdf_text`, pypdf; wrapped lines rejoined; scanned/protected PDFs refused).
      Fictional sample `data/demo/jordan_ellery_fictional_resume.pdf`. Tests: `tests/test_pdf_upload.py`.
    - Preparation messages "Needs revision" / "Preparation didn't finish" with the next action. Deployment page: two
      loop diagrams (discovery; preparation). Profile selector synced in code (`pick_sync`).
    - Browser checks on isolated data with SCRIPTED doubles: 37/37 (search 0→3→6→9→10, list full, dismiss/restore
      to 11, every clearing control, fresh search after a full clear, other profile unchanged, PDF upload),
      12/12 (reasonable match prepared, Judge revision, comparison hidden then per document, downloads, $0 browsing),
      7/7 (stretch match, Judge keeps blocking: "Needs revision", unreleased drafts).
    - LIVE `prep-20261130T052711Z-dc3a4e` (Samwise, DoorDash Restaurant Growth S&O, reasonable): QUEUED, 14 requests,
      $0.121316; Judge CLEAR; comparison preferred AI Apply for both documents. Defect (entry headings "Projects" with
      no names) fixed offline (`PreparerWorld._heading_problem`); the allowed extra attempt reused the package (same
      inputs; $0). Evidence `evidence/workspace/LIVE-samwise-preparation-20261130/`. **Do not rerun.**
    - Account allowance set once $4.769394 -> $4.341851 (milestone start $3.341851 + $1.00): $0.878684 remains for
      Sathya's manual clicks in the normal local app (paid ON afterwards at Sathya's request); review workspace and
      hosted deployment start paid-off. Expired experiment authorization `jrn-ceabd6f57c80` formally revoked.
  - **Follow-up (2026-11-30, $0.138915 of the remaining authorization; report `docs/review/followup_2026-11-30.md`):**
    - Intentional regeneration: `Workspace.prepare(regenerate_reason=...)` / `admin prepare --regenerate REASON` keeps
      the current package in `superseded_packages` and restores it if the new attempt doesn't queue
      (`HistoryStore.restore_superseded`); identical inputs without a reason still reopen the package.
      `Workspace.package_for_run` serves current and earlier packages.
    - LIVE `prep-20261130T121409Z-4a3492` (Samwise, DoorDash Restaurant Growth): QUEUED, 16 requests, $0.138915,
      Judge CLEAR; the heading check refused "Projects" twice live; real project titles now. The current download;
      the original package is kept as an earlier version. **Do not rerun.** Ledger total $3.602082; $0.739769 of the
      $1.00 milestone authorization remains for Sathya's manual clicks.
    - Reservation test: the "already queued" failure was test ordering (fixed with a second barrier) plus
      `TestSimultaneousClaims`; no reservation defect.
    - In-app "Your own assessment" removed (no rows existed; the table is inert). Memory shows cited-in-decision /
      cited-in-documents / supplied-as-context separately. Scout: stages with freshness and "not reached", counter
      by run kind and budgets, short refusal names with Recovered/Not resolved, parenthetical lists read as
      alternatives, one reminder before an early "other" finish. Evaluation rewritten (tested / real use / costs /
      unproven).
    - Existing Judge-revision example: Dana, Flexport Global Operations Associate, `prep-20261127T010203Z-d6de3b`.
  - **MVP closeout (2026-11-30, $10.00 authorization from ledger $3.602082; $0.956130 spent, 133 requests, $0
    uncertain; report `docs/review/closeout_2026-11-30.md`, evidence `evidence/workspace/LIVE-closeout-20261130/`):**
    - Application allowance $13.602082 is the shared cap; Sathya's account allowance $10 (the per-account maximum).
      Test account `demo-test` (fictional Jordan Ellery only; credentials in the gitignored
      `runs/app/DEMO_TEST_ACCOUNT.txt`; test answers in `runs/app/DEMO_TEST_ANSWERS.md`).
    - Samwise package v3 `prep-20261130T140021Z-349c2d` (Experience, Projects, Education, Skills; Judge CLEAR) after
      four stopped attempts and fixes: résumé outline facts and organization by record kind
      (`PreparerWorld._organize`), undecided plan lines recorded as left out, granularity-only citation refusals
      removed (bullets of line-planned records must still cite lines).
    - Jordan (PDF upload): searches to 10 active without duplicates, a fictional test answer cited in a recheck,
      Fictiv Inventory Planning Manager prepared (Judge CLEAR; comparison: rule-based résumé, AI Apply letter),
      live dismiss/refill/restore to 11. Recheck in a session with < $0.10 left now opens a new session.
    - Evaluation page "Examples you can open" (`EXAMPLES`). Linux image: full suite, health, paid off, account
      separation, PDF, backup/restore. **Do not rerun these live phases.**
  - **Final closeout pass (2026-11-30, $1.00 limit; $0.061819 spent, 11 requests, $0 uncertain; report
    `docs/review/final_closeout_2026-11-30.md`, handoff `START_HERE.md`, evidence
    `evidence/workspace/LIVE-final-closeout-20261130/`). Implementation frozen for deployment.**
    - Memory scope: candidate_confirmed items go through the support qualifier check against the cited answer's
      question and answer (`support._answer_signals`); after one reminder an unshown item becomes not established
      (travel: to confirm; legal prerequisite: held). Jordan's Zipline travel item corrected (demo-test correction 1).
    - Software-default plan lines marked `decided_by: software` and labelled in the UI; counts are the Preparer's own.
    - Layout: entry heading equal to its section not printed; a bullet repeating its heading is trimmed (reported);
      renders report a sparse last page (fact only). Comparison panel states it evaluated the offered versions.
    - LIVE `prep-20261130T185117Z-1fd7fd` (Jordan, Relativity Space): queued, Judge CLEAR first review, comparison
      AI Apply for both. **Do not rerun.** Ledger $4.620031; remaining authorization $8.982051.
  - **Output-limit fix (2026-12-01, INC-014; $0.50 limit, $0.390678 spent; report
    `docs/review/output_limit_fix_2026-12-01.md`, evidence `evidence/workspace/LIVE-output-limit-fix-20261201/`):**
    Sathya's first clean-start Samwise search (`search-20261201T000746Z-3ebb34`, 9 requests, $0.073944) stopped when
    request 9 used the full 4,000-token discovery output allowance. Now a cut-off response is recorded
    (`incomplete_response`, never executed) and, in discovery, the Scout chooses again once with 6,000 tokens; a second
    cut-off in a row or a third per session stops with earlier decisions kept. Plain wording in Jobs/Scout. Live: two
    normal searches for a fresh Samwise in `demo-test` (2 + 2 recommended, top-up without duplicates); no cut-off
    occurred live, so the retry is verified offline only. **Do not rerun.** Ledger $5.084652.
  - **Fit, retrieval and rechecks (2026-12-01, INC-015; $2.00 limit, $1.182740 spent, 169 requests; report
    `docs/review/fit_retrieval_recheck_2026-12-01.md`, evidence `evidence/workspace/LIVE-fit-retrieval-20261201/`,
    evals `evals/retrieval_2026-12-01/`):** one `FIT_AND_EVIDENCE_RULES` for every Scout session (rechecks used an old
    strict text); rechecks start from the saved assessment and explain what the answer confirmed; corrections restate
    only changed items (`ScoutWorld._merged`); quote repair, full-record qualifier reading, unshown qualifiers and
    omitted requirements recorded as gaps instead of refusals; BM25 retrieval over posting text plus listing facts
    (`aiapply/sources/retrieval.py`); Jobs -> All checked, Why this result?, decision history, specific refusal lines.
    Live fresh-start clicks: 1, +3, +6 (10 active), final-code fresh click 5; refusals 36% -> 6%. One click does not
    reach 10 (about 6 requests per match). **Do not rerun.** Ledger $6.515421.
  - **Discovery architecture (2026-12-01, `discovery-2026-12-01`; $2.00 limit, $0.362661 spent, $0 uncertain; ledger
    $6.515421 -> $6.878082; report `docs/review/light_discovery_2026-12-01.md`, evidence
    `evidence/workspace/LIVE-light-discovery-20261201/`, comparison `evals/scout_models_2026-12-01/`):**
    - Find first, verify at preparation. Light discovery (`aiapply/scout/light.py`): `next_prospects` (up to 6 read
      postings as compact views, round-robin across occupation groups via `light.varied`) and batched
      `record_decisions`.
    - Briefs are `assessment_level: "discovery"` with no requirement items and nothing "met". "Strong" with apparent
      gaps is recorded as "reasonable".
    - Travel and legal conditions are found by software in required lines and asked in the posting's words.
    - A scoped unambiguous "Yes" is applied without a model call (`Workspace._apply_answers_without_model`,
      correction source "answer applied (no model call)").
    - The detailed workflow stays behind `discovery_mode=detailed` (scripted fixtures).
    - Scout model `gpt-5.6-luna` (setting `scout_model`; matched all 59 labelled decisions). Preparer and Judge stay on
      `gpt-5.4-mini`.
    - Live (demo-test):
      - fresh Samwise and Renata clicks each reached 10 in 4 requests (about $0.006, about 45 s);
      - a refill click added 3 with no repeats;
      - a synthetic travel "Yes" was applied in 0 requests;
      - preparation from a discovery match QUEUED (Judge CLEAR) after INC-016 was fixed (review of an unrendered
        revision refused).
    - INC-017 fixed: baseline `baseline-rules-2026-12-01` never renders condition answers or labelled test answers.
    - Coverage: +5 verified boards (49).
    - Browser 12/12 desktop + 7/7 phone on a data copy. **Do not rerun.**
  - **Availability vs. reviewed documents (INC-018, 2026-12-01; no model calls, $0; report
    `docs/review/availability_inc018_2026-12-01.md`, evidence `evidence/workspace/LIVE-availability-inc018-20261201/`):**
    - The Samwise Waymo package `prep-20261201T062538Z-20ac82` was held: a 202 AWS WAF challenge on the careers page
      was read as UNVERIFIED, the save was refused and the job was returned to the Scout.
    - Document completion and posting availability are now separate:
      - challenges are named, with bounded retries, `closed_evidence` and a summary;
      - unconfirmed postings are saved with a warning;
      - closed postings are saved as `saved_posting_closed` / `held_unavailable`;
      - `Workspace.check_posting_again` makes no model call;
      - `Workspace.finalize_reviewed` saves an ended attempt's reviewed documents after hash, render and review
        verification, and is repeat-safe.
    - Recovered in the real account (backups `*-before-inc018-recovery-20261201T070731Z.sqlite3`): PDFs byte-identical
      to the reviewed renders, ledger unchanged.
    - Browser 16/16 desktop + 13/13 phone on a data copy.
  - **Scout decisions per job (2026-12-01; no model calls; `docs/review/scout_decisions_2026-12-01.md`):**
    - Explore the decisions shows batched discovery as batch cards. Each has its overview (one request, N jobs) and
      steps labelled Model or Automatic.
    - Each job has its own panel: what it was given, its decision, fit, reason, cited records, gaps, questions (with
      who asked), refusals, and what happened next. The historical decision and the status now are kept separate.
    - `story.discovery_batches` / `job_story` read recorded values only, with no schema change. The job selector and
      Why this result? are synced.
    - Tests: `tests/test_scout_batches.py`. Browser 12/12 desktop + 11/11 phone on a data copy.
  - **Background preparation (INC-019, 2026-12-01; $0.082033 real-model verification in demo-test; report
    `docs/review/background_preparation_2026-12-01.md`):**
    - Preparation runs in a worker thread with its own server-side session (`aiapply/tasks.py`, `prep_tasks`,
      heartbeat). `Workspace.start_preparation` / `preparation_tasks` / `interruption` / `recover_interrupted` cover
      running, uncertain and interrupted work, with recovery only when established.
    - A progress banner on every page. Interrupted requests are recorded as uncertain. Clearing checks running work
      before its own lock.
    - Comparison-only retry (`Workspace.retry_comparison`) with a specific explanation of failures.
    - Header counter "API spent since reset" (`spending_counter` / `reset_spending_counter`, display baseline only).
    - Waymo/DoorDash left unrecovered at Sathya's request (they rerun from a reset).
    - Searches still run inside the page.
  - **Résumé upload, candidate deletion, demo restore (INC-020, 2026-12-01; no model calls; report
    `docs/review/resume_upload_and_profiles_2026-12-01.md`):**
    - Ingest `ingest-2026-12-01`: wider date and heading recognition; weak versus strong posting signals;
      `needs_confirmation` with a preview and "This is my candidate résumé"; per-degree education; PDF page edges.
      Built-ins convert identically apart from the version line. Duplicate detection also matches the original file
      or evidence that is the same apart from the version line.
    - `Workspace.delete_candidate` (purge "all" plus the profile rows; guards as for reset; built-ins recorded in
      `removed_builtins`, so they are not re-provisioned) and `restore_demo_profile` (identity-based, idempotent).
    - Empty-account screen. The user's private résumé is never committed.
  - **Evidence, dates, demo reset (INC-021, 2026-12-01; $0.202051 real-model verification on an isolated copy;
    report `docs/review/evidence_dates_demos_2026-12-01.md`):**
    - Preparer: a PROFILE INDEX and DATE FACTS in the handoff; plan items carry `use_in` with reconciliation
      (`_planned_but_absent`, a release check); education and certification entries need no bullet; page-use
      feedback (`render.page_use`).
    - `aiapply/dates.py`: shared as-of date facts, passed to the Judge and the comparison as `date_context`. Judge
      policy `dates-2026-12-01`; comparison `compare-2026-12-01`.
    - Invalid review findings are withheld from the Preparer.
    - Plan-and-documents table in the UI.
    - Wrapped role lines are joined in the PDF reader.
    - `Workspace.reset_all_demos` ("Reset all demo candidates"); the canonical Samwise is listed first.
  - **Review layout, Memory usage, Judge refs, comparison quotes (INC-022, 2026-12-02; $0.014622 real-model
    comparison-only recovery; report `docs/review/review_reliability_2026-12-02.md`):**
    - Judge findings: `evidence` = [{ref, quote}] (format `evidence-list-2026-12-02`; the old single-ref format is
      still read); joined refs rejected (`evidence.joined_ref_problem`).
    - Comparison: examples carry `location`; `clean_excerpt` ignores wrapping quotes and ellipses; wrong side
      reported; `correction_notes`; per-attempt `sides` hashes; `retry_comparison` verifies the files' hashes.
    - Judge page holds the feedback summary, Final checks and the comparison. The Preparer has a "View review and
      comparison" link.
    - Memory: `story.usage_lines` (requirement confirmed by your answer / cited / shared / available).
    - Priya's Formlabs run is unchanged. The Waymo comparison was recovered on attempt 3.
  - **Evaluation and Architecture and Deployment pages (2026-12-02; no model calls):** facts and sources in
    `docs/evaluation/project_evidence_2026-12-02.md`; page content in `aiapply/project_pages.py`; diagrams (editable
    Graphviz source + SVG) in `data/architecture/` (`overview`, `discovery`, `preparation`; re-render with
    `dot -Tsvg`); test inventory `data/evaluation/test_inventory.json` from `python -m tests.build_inventory`
    (kept current by `tests/test_inventory_current.py`). The tab is now "Architecture and Deployment". The Evaluation
    page no longer shows a run's comparison (Judge page only). Intended hosted accounts: exactly two (Sathya and the
    teacher), not provisioned.
  - **Deployment readiness (2026-12-02; no model calls):** host chosen: Railway Hobby (`railway.json`; comparison and
    procedure in `docs/deployment.md`). `deploy/start.sh` now starts as root only to chown the mounted `/data` volume
    to uid 10001, then drops privileges (`setpriv`); maintenance commands run through `deploy/as-app.sh`. Browser
    error details are type-only in the container. Verified in the Linux image with scripted responses: root-owned
    volume, two accounts kept apart, two simultaneous grader sessions, background preparation across navigation,
    reload and restart, backup/restore, paid OFF by default. Hosted: two accounts only (owner admin + shared
    `grader`); not yet deployed.
  - Gaps: a real hosted URL and HTTPS (package ready, not deployed); hosted smoke test; the paid smoke test; formal evaluation; sessions do not survive a browser refresh (no cookie by design); the PDF preview is text only.
- **Product direction (2026-11-26; implemented in the M4 live workspace except hosting):**
  - **Goal:** a hosted app where a user signs in with an **assigned account**, selects or uploads a candidate profile, finds **U.S.** jobs on real Greenhouse/Lever boards, previews a posting in full, chooses one, and generates a résumé and cover letter with **real model calls**. The professor and TA reach their own workspaces from their own computers through the hosted URL.
  - The public sample/no-API experience is **deferred**; a no-API portfolio demo may return later. Keep the existing evidence, scripted samples, and offline fixtures for evaluation and reuse.
  - **Account isolation:** each account has its own saved candidates, searches, runs, documents, and clarification memory. The candidate ID is not the auth boundary.
  - **Paid work** needs server-validated authorization and shared (server-side) spending enforcement. Keep the **$0.50 ceiling per search-plus-one-package journey**. Browsing, reopening, downloading, and deleting cost zero model calls. Deletion keeps the spending records.
  - **Clarification memory:**
    - At most two distinct questions per candidate/job across Scout and Preparer (revised 2026-11-26 from one), and only when ambiguity could change eligibility.
    - Persist the question, answer, related requirement, source posting, candidate identity, timestamp, and profile version.
    - On later runs, retrieve an applicable saved answer before asking again. Reuse broader facts across jobs only when their scope supports it.
    - Answers are candidate-provided assertions, not evidence. A missing or skipped answer never becomes a fact.
    - The memory is visible and editable: the original question, saved answer, its source, and when the Scout used it.
    - Trace the exact memory observation given to the model and its next selected action.
    - A correction or deletion affects future decisions only; historical traces keep the context used at the time.
  - **Before presenting:** a hosted smoke test with synthetic demonstration data. After presenting, disable paid access.
- **Grading requirements (recorded 2026-11-26):**
  - **Presentation:** 25 minutes plus 15 minutes of questions. Everyone presents and defends their assigned part. A PowerPoint with the agent diagram, and a recorded demo as backup.
  - **Formal evaluation:**
    - 5–10 cases with expected answers written **before** running, a metric, a threshold, a baseline shown next to our system, and the misses explained;
    - five independently hand-labeled judge cases with an agreement result;
    - deliberately break a relevant behavior and show the **evaluation score** drop. This is distinct evidence from tests that catch code mutations;
    - at least four documented induced incidents (currently INC-004, -005, -007, -008).
    - Held-out accuracy and the baseline are **not measured yet**.
  - **README:** what the app does, how to reproduce it, and measured costs.
- **Scout screening policy (implemented in M2, separate policy commit):**
  - The candidate corpus is treated as generally comprehensive. An undocumented **mandatory** credential normally leads to `record_rejection` with the reason "required credential not established in the profile".
  - A missing **preferred** credential alone does not disqualify a posting.
  - `request_clarification` is only for genuinely ambiguous evidence that would materially change the outcome. **Revised in the M4 workspace: at most one per candidate and posting** (previously one per workflow run), enforced in code by `ClarificationLedger` in `aiapply/agentcore.py` (shared by both agents) and remembered across runs in the candidate's job history (`HistoryStore.clarification`, `record_answer`). Tests: `tests/test_scout_policy.py`.
  - The policy is guidance in the Scout's instructions; fit judgment stays with the model.
  - `jp-2026-0317` was re-labelled from `clarify` to `skip` as a documented policy revision in `evals/expected_outcomes.json`. The M1a LIVE trace is unchanged, as a historical example of the earlier policy.
  - New fixtures: `jp-2026-0451` (Tableau certification required, Tableau training documented: ambiguous → `clarify`, `skip` also acceptable) and `jp-2026-0463` (Green Belt only preferred → `prepare`). Scenarios: `policy-required-undocumented`, `policy-preferred-undocumented`, `policy-ambiguous-training`.
  - Tests: `tests/test_scout_policy.py` (SCRIPTED mechanics only). No live model has run under this policy yet.
- **Future UI grading requirement:** a public, zero-paid-call replay of saved traces. Clicking a decision shows the agent, the preceding observation, the tools available, the selected tool and arguments, the result, and the next action or stop. It must distinguish model decisions, seeded inputs, scripted choices, renderer measurements, and workflow events, and link exact document versions. `docs/replay_ui_requirements.md` lists the supported fields and the fields future traces must add: per-turn input items, offered tools and schema hash, per-event mode, session, timestamp, response ID, and artifact paths.

## Repository and Git workflow
- **Remote:** `origin` = `https://github.com/BUAN6V99Team1/ai-apply.git`; the default branch is `main`.
- **Who pushes:** Sathya (GitHub `kzarkamanaya`), and Claude Code authenticated as Sathya, may push to `main` directly.
  Pushes use HTTPS through Git Credential Manager as `kzarkamanaya`. Never print or copy credentials.
- **Teammates:** they have Write access and submit pull requests. Sathya reviews and controls merging.
- **Rulesets on `main`:**
  - "Main changes - Sathya": restricts updates and requires a pull request (1 approval, stale approvals dismissed,
    conversations resolved). Only `kzarkamanaya` may bypass it, always.
  - "Protect main hitory" (name as saved): blocks deletion and force pushes, with no bypass.
- **Never** force-push, delete `main`, rewrite history, or overwrite collaborator work. Fetch first; if `main` has moved,
  integrate normally or stop and report a conflict.
- Push only when Sathya asks or a milestone instruction says to.

## Working rules
- Each milestone ends in **one verified local Git commit and a report back to the user**, then stops for review. Do not push or deploy unless asked.
- **Budget:** about $10 total; hard ceiling **$0.50 per live run** (both agents, judge, retries). Code must enforce it, not the prompt. Offline tests never call a model or need an API key.
  - `aiapply/scout/budget.py` does a preflight upper-bound check, disables SDK retries, and stops on uncertain cost.
  - Prices are verified per model, with the source URL and date recorded in the file. Re-verify them before adding a model.
  - Single live Scout smoke runs are capped at $0.10. The M1b live workflow (both agents) is capped at $0.15 by the CLI.
  - `aiapply/agentcore.py::call_model` is the single place where a request is authorized, sent, and charged.
- Tools return facts. The model chooses actions. Never add a helper that decides qualification, and never prescribe a tool sequence in the prompt.
- SCRIPTED traces are not evidence of a model decision. Only LIVE traces count. Tracked evidence lives in `evidence/` (scout, workflow, preparer), each with a README.
- The app never submits applications or creates employer accounts. A human decides.
- Public data is synthetic only. Real profiles go in `data/candidate/private/` (gitignored) and are never committed.
- Model input gets `CandidateProfile.evidence_for_model()`, never `contact`.
- Runtime code must not import `aiapply.expectations` or read `evals/`.
- Never invent traces or results. Log genuine incidents in `docs/incident_log.md` (four induced entries are required by the end of the project).

## Relevant files
- `aiapply/evidence.py`: profile loader, `EvidenceRef` (`pv-…:job-01`), `resolve()` (existence only, not support).
- `aiapply/postings.py`: runtime posting loader (closed frontmatter keys).
- `aiapply/expectations.py`: evaluation-only loader for `evals/expected_outcomes.json`.
- `data/candidate/synthetic_candidate.md`: profile version `pv-5f521747eb3980cd`. Editing it fails the pin test until the expectations are re-reviewed.
- `data/jobs/jp-2026-{0317,0342,0388,0451,0463}.md`: saved postings.
- `aiapply/scout/`: `agent.py` (the loop and instructions), `tools.py` (fact tools and terminal contracts), `budget.py`, `provider.py` (OpenAI provider and `ScriptedProvider`), `__main__.py` (CLI).
- `data/scout/scenarios/`: `duplicate-history.json` (seeded observation) and `fresh.json`.
- `tests/test_scout.py` and `tests/scout_scripts/*.json`: offline scripted runs.
- `aiapply/preparer/`: `agent.py` (the loop), `tools.py` (draft versions, renders, the queue and package writer), `render.py`.
- `aiapply/workflow.py` (handoff and CLI), `aiapply/agentcore.py` (`call_model`, `StepCounter`), `aiapply/liveguard.py`.
- `data/scout/scenarios/strong-fit-0388.json`: Brightwater only, no history.
- `tests/test_preparer.py`, `tests/test_workflow.py`, `tests/preparer_fixtures.py`, `tests/workflow_scripts/*.json`, `tests/demo_overlong.py`.
- `evidence/workflow/` and `evidence/preparer/`: curated LIVE and SCRIPTED examples with READMEs.
- `aiapply/judge.py`, `evals/judge_cases.json`, `tests/test_judge.py`, `tests/workflow_scripts/judge_cycle.json`, `data/scout/scenarios/m2-planted-claim-0388.json`.
- `streamlit_app.py`, `aiapply/replay.py`, `.streamlit/config.toml`, `tests/test_ui_replay.py` (M4a replay; M4 workspace UI).
- `aiapply/workspace.py`, `aiapply/candidates.py`, `aiapply/samples.py`, `aiapply/activity.py`, `data/candidate/candidates.json`, `data/candidate/profiles/`, `tests/test_workspace.py` (M4 workspace).
- `aiapply/accounts.py`, `aiapply/accountspace.py`, `aiapply/ledger.py`, `aiapply/memory.py`, `aiapply/migrate.py`, `aiapply/admin.py`, `aiapply/live.py`, `aiapply/smoke.py`, `aiapply/story.py`, `aiapply/sources/location.py`, `tests/test_accounts.py`, `tests/test_live_service.py`, `tests/test_app.py`, `tests/live_fixture.py` (M4 live workspace).
- `aiapply/sources/`, `aiapply/history.py`, `data/sources/`, `data/scout/scenarios/m3-*.json`, `tests/test_sources.py`, `tests/test_history.py`, `tests/test_availability.py`, `tests/test_reservations.py`, `tests/demo_m3.py`, `tests/workflow_scripts/m3_*.json`.
- `docs/incident_log.md`, `README.md` (reuse credit for the mini-project).

## Future acceptance cases (design requirements; not implemented in M0)
- **Scout:** a search returns only previously reviewed postings. The model sees that observation and selects its next tool (for example, searching a different configured employer). A real trace must show the observation and the model-selected action.
- **Preparer:** rendering reports a three-page résumé. The model sees the count, chooses what lower-value material to shorten or remove for this job, saves a new version, and requests another render. Preserve both document versions and their measured page counts. A one- or two-page résumé meets the limit; the cover letter limit is one page. Python must not loop over formatting presets on its own (the mini-project's flaw).
- **Judge:** a draft says the candidate led a project, but the cited record only shows a contribution (`proj-01`). The independent judge identifies the affected text and evidence; the Preparer receives the finding and chooses how to proceed. Code enforces the budget and release conditions.
- **Handoff:** if preparation uncovers a material eligibility gap, the Preparer can return the job to the Scout with a reason. Capture a genuine return handoff in a later run.
- **Defense:** for each agent, the final README must name the actual file and function where the model chooses its next tool after an observation and link a real run trace showing that choice.

## Contributions (accurate record)
- **User:** project concept, agent design, professor requirements, the M0 specification and acceptance cases, and the original mini-project (`kzarkamanaya/resume-agent-demo`). The user reviews each milestone.
- **Claude Code (Opus 5.5), M0 session 2026-11-15:** reviewed the mini-project, wrote the synthetic candidate, postings, and expected outcomes, adapted the loader from the mini-project's `retrieval.py`, and wrote the tests, README, incident log, and this file. The user reviewed M0 and had it published.
- **Claude Code (Opus 5.5), M1a session 2026-11-15:** following the user's M1a specification, wrote the Scout loop, tools, budget guard, provider interface, scenarios, scripted tests, and doc updates. Revised the mismatch label before any model run (INC-002). Verified OpenAI pricing from developers.openai.com.
- **User, 2026-11-16:** ran the single live Scout smoke test in PowerShell.
- **Claude Code, M1a close-out:** verified that trace against the terminal output, scanned it, tracked a byte-identical copy in `evidence/scout/`, and updated the docs. No API call was made.
- **Claude Code (Opus 5.5), M1b session 2026-11-16:** following the user's M1b specification, wrote the Preparer loop, tools, renderer, workflow handoff, shared `call_model`, live guard, scenarios, scripted tests and demos, and doc updates. Logged INC-003. No API call was made, because no key was configured.
- **User, 2026-11-16:** ran the single LIVE strong-fit workflow in PowerShell.
- **Claude Code, M1b close-out:** verified that run against its trace and manifest, inspected the PDFs, tracked a byte-identical copy in `evidence/workflow/`, wrote `docs/replay_ui_requirements.md`, and updated the docs. No API call was made.
- **Claude Code (Opus 5.5), M2 session 2026-11-16:** following the user's M2 specification, implemented the Scout screening policy (separate commit), the judge, release gating, trace v2, the dev eval fixture, tests, and the scripted replay. Logged INC-004. No API call was made, because no key was configured.
- **Claude Code, M2 live run and close-out 2026-11-16:** at the user's request, ran the single LIVE M2 judge test once, with the user's key from the process environment ($0.032466). Verified and tracked it, wrote the walkthrough, and logged INC-005. No further API calls were made.
- **Claude Code (Opus 5.5), M3 session 2026-11-16:** following the user's M3 specification, read the official Greenhouse and Lever docs, chose and verified the boards (with ownership evidence), and implemented the adapters, Scout integration, SQLite history, the release-time availability check, tests, and demos. Ran read-only live HTTP smoke tests (no model calls), found and fixed INC-006, ran the induced experiments INC-007 and INC-008, and wrote the docs and evidence. Not pushed; awaiting user review.
- **Claude Code, M3 close-out 2026-11-16:** added the preparation reservation (INC-008 follow-up) and its tests, reran the synchronized two-process experiment with request counts, saved a dated Samsara generic-page versus posting-endpoint capture (read-only HTTP), updated the docs, and pushed. No model calls were made.
- **Claude Code (Opus 5.5), M4a session 2026-11-16:** following the user's M4a specification, built the read-only replay adapter, the Streamlit demo, and its tests; checked the views in headless Chrome. No model calls were made. Not pushed; awaiting user review.
- **Claude Code (Opus 5.5), M4 workspace redesign 2026-11-16/17:** following the user's redesign brief and its three refinements, split discovery from selected-job preparation, scoped history by candidate, added reuse, new versions, purge, and the spend ledger, revised the clarification policy, added two synthetic candidates and upload validation, rebuilt the app as a five-tab workspace, and verified it offline and in a browser. No model calls were made. Not pushed; awaiting review.
- **Claude Code (Opus 5.5), M4 live workspace 2026-11-26:** following the user's live-workspace specification, pushed the existing checkpoint, then built assigned-account authentication, account workspaces and migration, the server-side spending ledger, clarification memory, real-board U.S. discovery, bounded preparation with a judge-review limit, and the new signed-in UI; verified offline (242 tests), in a real browser (41/41), and with a read-only board check. No paid model call was made (no key available).
