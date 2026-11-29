# AI Apply

A university final project with two agents. The **Opportunity Scout** investigates job postings and decides which deserve preparation. The **Application Preparer** drafts a tailored résumé and cover letter, has an independent LLM judge check each claim against the candidate's evidence, and queues the package for human review. The candidate decides whether to apply. The app never submits an application and never creates an employer account.

The app is a signed-in workspace for assigned accounts: real job boards, real model calls, synthetic demonstration profiles (or a profile the user uploads). Budget: about $10 total, with a hard ceiling of **$0.50 for a search and its selected package**, enforced server-side per request together with account and application-wide allowances.

## Status: M4 live workspace (authenticated, real boards and models; local, ready for a hosting milestone)

- **M1a:** the Opportunity Scout loop, verified by one live run (`gpt-5.4-mini`, 5 requests, $0.009108) tracked at `evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json`.
- **M1b:** adds the Application Preparer's model-driven loop and the Scout → Preparer workflow, including the Preparer → Scout return path. See [Application Preparer and workflow](#application-preparer-and-workflow-m1b).
  - **One LIVE workflow run** is tracked at `evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/`. A LIVE Scout selected a handoff, and a LIVE Preparer selected its tools and queued an in-limit package: résumé 2 pages on its first render, letter 1 page. 14 requests, $0.034695 known, $0 uncertain, against a $0.15 cap.
  - The 3 → 1 page revision and the Preparer → Scout return remain **SCRIPTED** demonstrations with real tool execution.
- **M2:** the independent claim-review judge and the Preparer → judge → revision → recheck cycle, plus the Scout screening policy. See [Independent judge](#independent-judge-and-revision-cycle-m2).
  - **One LIVE example** of the judge → Preparer revision → recheck cycle over a SEEDED draft: [`evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/`](evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/). See the [walkthrough](#live-run-m2-judge--revision--recheck). It took 12 requests and cost $0.032466, with $0 uncertain. The evaluate-and-release controls worked on this example.
  - **Unmeasured:** judge accuracy on the 8 development cases (`evals/judge_cases.json`) and on fresh held-out cases.
- **M3:** the Scout searches real Greenhouse and Lever employer boards. The workflow remembers each job across runs in SQLite, and a package for a job-board posting is released only after a release-time check confirms that *this* opening is still listed. See [Job boards, history, and availability](#job-boards-history-and-availability-m3).
  - **LIVE read-only HTTP** reached Flexport and Samsara (Greenhouse) and Loadsmart (Lever).
  - **SCRIPTED** agent choices over real adapter code and SIMULATED fixture boards exercised the workflow.
  - **No paid model call was made in M3.**
- **M4a:** a read-only Streamlit replay of the tracked runs (pushed as `88844d9`). Its examples and deep links now live in the workspace's explanation tabs.
- **M4 workspace redesign** (`db274a1`, `24f0fd5`): discovery split from selected-job preparation, candidate-scoped history, reuse and purge. Its sample mode is no longer in the app's navigation; the code remains for tests.
- **M4 live workspace (this milestone):** sign in → select or upload a named profile → Find jobs on the real boards → preview a U.S. posting → select it → Prepare application → preview/download. See [Live workspace](#live-workspace-m4). **No paid model call has been made in this milestone yet** (the one bounded smoke test is a command for the operator).
- **Not yet done:** hosting on Linux (and verifying the suite there), the hosted smoke test, and the formal evaluation (cases, metric, threshold, baseline, judge agreement, score-drop experiment).

What was built in M0 and still works:

- **Synthetic candidate**: `data/candidate/synthetic_candidate.md`. A fictional operations analyst with separate Contact, Education, Work experience, Projects, and Skills sections.
- **Evidence loader**: `aiapply/evidence.py`. Produces 12 evidence records with unique IDs, a reproducible profile version, and contact fields kept out of model input.
- **Saved postings**: `data/jobs/*.md` (3 fictional postings) and a loader, `aiapply/postings.py`.
- **Expected outcomes**: `evals/expected_outcomes.json`. Written by hand before any model run and stored separately from runtime inputs.
- **Offline tests**: 519 in total (M0–M4 live, through the integration milestone of 2026-11-29). They need no API key and make no network calls.

## Live workspace (M4)

**What it does.** A user signs in with an assigned account, selects one of three synthetic demonstration profiles (Dana Whitcombe, Priya Raman, Marcus Oyelaran; all fictional) or uploads their own, and clicks **Find jobs**. The app fetches the 25 configured Greenhouse and Lever employer boards (read-only HTTP, cached) and ranks plausible U.S. postings locally; the Scout then works through ranked batches toward a target of ten defensible recommendations and records one disposition per posting it assesses. The user previews a recommended posting in the app, selects it, and clicks **Prepare application**: the Preparer drafts a résumé and cover letter from the saved Scout brief, the independent judge reviews the exact versions (at most three reviews per attempt), the renderer measures page counts, and a release-time check confirms the opening is still listed. The result is an unapproved draft to preview and download. Nothing is ever submitted.

### Reproduce it (Windows; Linux uses `.venv/bin/python` and `export`)

1. Install: `.venv\Scripts\python -m pip install -r requirements.txt` (adds `argon2-cffi==25.1.0`).
2. Create accounts privately on the server (passwords are typed at a hidden prompt, never in the command line, Git, or logs):
   ```powershell
   .venv\Scripts\python -m aiapply.admin add-user sathya --name "Sathya" --admin --allowance 2.00
   .venv\Scripts\python -m aiapply.admin add-user professor --name "Professor" --allowance 1.00
   .venv\Scripts\python -m aiapply.admin add-user ta --name "Teaching assistant" --allowance 1.00
   .venv\Scripts\python -m aiapply.admin list
   ```
   Share each password with its person out of band. `set-password`, `disable`/`enable`, and `allowance` manage accounts later.
3. Optional, once: move the earlier local workspace (`runs/workspace/`) into your own account: `.venv\Scripts\python -m aiapply.admin migrate-legacy --owner sathya`. It backs up the database first (SQLite online backup, integrity-checked), copies only into that account, and is safe to repeat.
4. Turn paid execution on when you intend to use it, and set the application-wide cap: `python -m aiapply.admin paid on`, `python -m aiapply.admin global-allowance 8.00`. `paid off` disables every model call immediately while saved work stays available.
5. Put the key in a local `.env` once (copy `.env.example` to `.env` in the project root and fill in `OPENAI_API_KEY=`). `.env` is ignored by Git. The app and the CLIs load it at startup with python-dotenv (`aiapply/envfile.py`, `override=False`), so a variable already set in the environment, for example by a host, always wins. Then start the app:
   ```powershell
   .venv\Scripts\python -m streamlit run streamlit_app.py --server.address 127.0.0.1
   ```
   Open http://127.0.0.1:8501 and sign in. Without a key, or with paid execution off, the app shows exactly that and runs nothing; it never substitutes scripted results. Data lives under `$AIAPPLY_DATA_ROOT` (default `runs/app`, gitignored).
6. The single bounded paid smoke test (synthetic profile, one discovery and one preparation, **$0.15 total**): `python -m aiapply.smoke --user sathya`. It prints counts, statuses, requests, and the ledger's known and uncertain spend; do not rerun it for a preferred outcome.

### How it is built

| Concern | Where | What it guarantees |
|---|---|---|
| Accounts and sessions | `aiapply/accounts.py`, `aiapply/admin.py` | Assigned accounts only; Argon2id (argon2-cffi 25.1.0 `PasswordHasher()`, RFC 9106 low-memory defaults); random session tokens stored as SHA-256 and re-checked in the database before every operation; sign-out revokes; failed sign-ins throttled; no signing secret. |
| Account workspaces | `aiapply/accountspace.py` | One database and directory per account. Profiles have stable IDs and names unique per account (case and spacing ignored); every content version is kept; identical content is recognised regardless of file name; files are served only from inside the signed-in account. |
| Service layer | `aiapply/live.py::Workspace` | Every UI action is authorized server-side first. Only Find jobs, Prepare, and Resume can spend; browsing, paging, previews, downloads, answers, memory edits, dismissals, and deletion make no model call. |
| Spending | `aiapply/ledger.py` | Each model request (Scout, Preparer, nested judge) atomically reserves its worst-case cost against the journey ($0.50: search + first package; the search ≤ $0.25), the account allowance, the application allowance, and the paid switch; then reconciles to actual cost, keeps uncertain cost charged, and releases never-sent requests. Preparing a further job from the same search opens a new $0.25 preparation allowance; nothing resets a completed search or the account. Deleting refunds nothing. |
| Discovery | `aiapply/sources/pool.py` → `aiapply/workspace.py::run_discovery` → `aiapply/scout/agent.py::run_scout` | Every board in `data/sources/employers.json` (25 verified boards across logistics, delivery and grocery, consumer products, food, aerospace and hardware manufacturing, biotech, health data, and data platforms; each with its careers page, ownership evidence, and verification time) is fetched before the Scout runs: cached 6 h, 6 at a time, timeouts, one retry honoring `Retry-After`; one failed board never discards the others. Clear non-U.S. postings are filtered (unknown stays visible) and the rest are ranked by the profile's own terms. The Scout receives ranked batches from several employers (`next_candidates`, at most 3 per employer per batch, never forced), can search one employer with paging, reads full postings only when it chooses, and aims for a target of 10 (operator setting `search_target`) without lowering the bar. `finish_search` states a reason; each search ends with an explicit stop category; **Continue search** resumes from unassessed candidates inside the same $0.25/$0.50 limits. Fetched, offered, read, assessed, and recommended are counted per employer (Scout tab). INC-009 records why this replaced per-employer keyword search. |
| Preparation | `aiapply/workspace.py::prepare_selected` → `aiapply/preparer/agent.py::run_preparer` | Saved brief, posting snapshot, and profile version; reuse before paid work; reservation; release-time availability check rebuilt from the snapshot; at most three judge reviews, after which unresolved claims go to **Needs attention** with the exact text; technical failures keep their real reason. |
| Clarification memory and additional evidence | `aiapply/memory.py`, `aiapply/additional_evidence.py` | At most two distinct questions per profile and job across both agents; question, answer, requirement, posting, profile, time, and profile version stored; answers are candidate-provided additional evidence, separate from the uploaded profile, cited as `ae:<memory id>@v<n>` and always with their question, versioned, with the candidate's optional limit, and shown as active, conflicting or superseded; answers saved under the old "this job only" scope keep it; each preparation fixes an evidence snapshot that the Judge reviews against; skipped or pending questions are never facts; edits and deletion affect future runs only; each use is logged with run and event; answers that a profile update may affect ask for confirmation. The memory supplied to the model is a `memory_retrieval` event in the trace, followed by the model's next tool call. |
| UI | `streamlit_app.py`, `aiapply/story.py` | A compact header (name, profile selector, account menu with balances) above navigation tabs: Jobs, Scout, Preparer, Judge, History & Memory, Evaluation, Deployment. **Jobs:** View profile / Upload profile beside the selector; one Find jobs card with a one-line summary (job postings assessed, listings not yet reviewed) and the cost limit or the reason it is unavailable beside the button; Your jobs with four subtabs (Matches, Needs your answer, Prepared, Dismissed), only the selected one rendered. Matches are compact rows (10 per page); View job opens a detail panel beside the list on desktop and a focused view with Back to matches on a phone, with one primary action (Prepare résumé & cover letter), requirements collapsed and grouped as the posting lists them (required, preferred, job duties), and a review note when the recorded type disagrees with the posting's wording. Questions are rows that open one at a time and keep unsent text; prepared applications show both downloads directly. **Preparer:** Application result → Feedback and revision (the exact saved sentence with the changed words highlighted, the Judge's concern, the recheck) → Explore the decisions (a left-aligned timeline of model choices, returned observations, and software checks; the selected decision shows What it learned / Options available as actions / What it chose / What happened next, beside it on desktop and directly under the step on a phone). A refused save reads "Tried to save the application"; only a released package says "Saved". **Judge:** review rounds stacked as claim → evidence → feedback → response → recheck, reusing the Preparer's revision block. Raw IDs, tool names, and JSON stay under Technical details. Plan and audit: `docs/ui_redesign_plan.md`, `docs/review/ui_audit_2026-11-27.md`, `docs/review/ui_refinement_2026-11-27.md`. |

### Verified (2026-11-26)

- **Offline:** 519 tests, with no API key in the test process (`tests/test_accounts.py`, `tests/test_live_service.py`, `tests/test_app.py`, plus all earlier suites). They cover sign-in and revocation, account isolation (two accounts on the same synthetic profile), profile names, identical and edited uploads, version retention, legacy migration (backup, owner-only, repeatable), ledger caps and an eight-thread race for one balance, pages of 10/10/3 from a fixture with 23 assessed matches, replenishment after dismiss and prepare, full posting previews, zero model calls while browsing, duplicate preparation at $0, the additional-preparation allowance, pending questions across a restart, answer → resume with the memory observation and next action in the trace, memory correction and deletion versus old traces, the two-question limit, the three-review limit, deletion keeping spending and memory, configuration problems reported instead of substituted, and historical replay of the tracked evidence.
- **Real browser, UI refinement (2026-11-27):** 121/121 checks, desktop (1440 px) and phone (393 px), on two isolated servers with no key and paid execution off: an offline fixture server (temporary data, 23 matches) for first visit, 10-row pages, opening a job and returning to the same page, requirements readable on a phone, unsent answers, preparation, both downloads, and the Judge → revision → recheck display; and a byte copy of the saved real data for refused versus successful saves, the real revision ("shipment execution" → "logistics operations"), selecting decisions and inspecting offered tools, an older failed run, run consistency across pages, History & Memory, Evaluation, and Deployment. Every page was checked for errors, icon codes, cut-off buttons or table cells, nested scrolling, and sideways scrolling; browsing changed no spending or reservation row. Details: `docs/review/ui_refinement_2026-11-27.md`.
- **Real browser, UI redesign (earlier the same day):** 61/61 checks on a copy of the saved real data (no key, paid execution off, no doubles): Jobs counts agree with the stored states, original versus current assessment, Scout/Preparer event ownership, the exact revised sentence, offered tools from the trace, run picker and History keeping Scout/Preparer/Judge consistent, profile switching, downloads byte-identical, no raw values outside Technical details, phone layout without horizontal scroll or cut buttons, and no spending, run, or memory record changed.
- **Real browser, earlier** (Playwright 1.65 with installed Chrome; tooling outside the repo; a verification server using the offline doubles, labelled TEST DOUBLE): 41/41 checks on desktop and a Pixel 5 profile, including sign-in, a second account, a sign-out/sign-in cycle, the back button after sign-out, paging, previews, a double-clicked Prepare producing one package, both PDFs downloaded and checked (page counts, the profile's name, the employer), the agent tabs, History, memory, deletion confirmation, and the migrated legacy data.
- **Read-only job-board check (no model):** on 2026-11-26 Flexport (212 postings), Samsara (299) and Loadsmart (13) answered; a sample U.S. posting on each was "open" by the two-step availability check.
- **Expanded catalog (2026-11-26, read-only, no model):** 25 boards verified from careers pages and board APIs (`evidence/sources/LIVE-catalog-verification-20261126.json`); a smoke fetch of all 25 succeeded in 11 s with 29 requests: 5,813 postings, 673 clearly outside the U.S. Local candidate pools: Dana 746 across 23 employers, Priya 2,576 across 24, Marcus 10 across 4 (few clinical-programming roles on these boards) (`evidence/sources/LIVE-catalog-smoke-20261126.json`).

### Costs

Measured live costs so far: M1a Scout $0.009108 (5 requests), M1b workflow $0.034695 (14), M2 judge cycle $0.032466 (12).

In the live workspace:
- **Dana:** her first search and its two continuations cost $0.220067 (discovery). Three preparation attempts cost $0.132078, the third producing a package.
- **Renata (2026-11-28), one journey:** discovery $0.219884 (44 requests). Preparation $0.063938 (12 requests: Preparer $0.040160, Judge $0.015793, comparison $0.007985). Journey total $0.283821, with $0 uncertain.

The bounded smoke test above is capped at $0.15 and has not been run.

### Known limits and next steps

Hosting (Linux, HTTPS), the hosted smoke test, and switching paid access off after the presentation are a separate milestone. The PDF preview is extracted text (download for the layout). Signing in again is needed after a browser refresh (sessions live in the server's session state, not in a cookie). A no-API public sample can return later; its code (`aiapply/samples.py`) and the tracked evidence remain.

## Evidence, evidence selection, and the rule-based baseline (2026-11-28, local commits)

**Flow.** Upload an ordinary résumé, choose it, then Find jobs. On selecting a job and pressing Prepare:
1. AI Apply takes one evidence snapshot: the profile records plus active saved answers.
2. It builds the rule-based baseline pair from that snapshot, with no model.
3. The Preparer selects evidence and drafts the documents. The Judge reviews them, with at most 3 calls.
4. One blinded comparison request assesses the two pairs.

The Preparer page shows the outcome, "Evidence selected for this job", the actual feedback and revision loop, and
"Compare approaches". The Scout page adds a rule-based ranking of the same postings.

- **Ordinary uploads** (`aiapply/ingest.py`):
  - **Screening:** free and deterministic, it sorts a file into invalid (empty, a job posting, a recipe, unrelated
    text), needs more information, suitable for search, or few matches expected.
  - **Conversion:** common headings are read without the template. Each evidence record copies the upload's own
    lines; nothing is reworded. Unknown headings become visible "Other information" records.
  - **Original kept:** the original file is stored beside the version (`upload_sources`, with a source map).
  - **Instruction-like lines** are flagged, kept in the original, and left out of evidence. This is a narrow screen
    for obvious cases, not injection-proofing.
  - **Frozen development cases:** 9 of 9 categories (`evals/upload_validation/run_ingest.py`). The cases were
    visible while building, so this is a development result.
  - **No paid path:** no paid interpretation path was needed for these cases, so none was added.
- **Richer synthetic candidate:**
  - Renata Okafor, a master career profile (`data/candidate/profiles/renata_okafor_career_profile.txt`) and a
    résumé-style version, both ingested through the real upload path.
  - The built-in profile `renata_okafor.md` is generated from the career profile; a test keeps them identical.
- **Evidence selection** (`record_evidence_plan`):
  - The Preparer records include, condense or omit, a priority, and a one-sentence reason per evidence ref.
  - Every version is kept, with its changes.
  - In the account workspace, a plan that agrees with the queued documents' citations is a release condition.
  - Code measures pages and enforces limits; the model decides what to cut.
- **Baseline** (`aiapply/baseline.py`, rules `baseline-rules-2026-11-28`, zero model calls):
  - weighted posting-term ranking (required 3, title 2, preferred 2, duties 1.5, other 1) with section factors and a
    recency bonus;
  - up to 4 jobs, 2 projects, all education, certifications and skills;
  - verbatim evidence lines and fixed templates;
  - the same renderer and page limits, removing the lowest-scoring lines when a document is too long;
  - saved answers used only when at least six words long and relevant, always quoted with their question.
  The baseline is generated before the Preparer starts and never sees the agent's work. It is reused for identical
  inputs. Discovery gets a keyword ranking of the same saved postings, labelled as not a qualification assessment.
- **Comparison** (`aiapply/comparison.py`, rubric `compare-2026-11-28`):
  - one blinded request (A/B in a recorded random order) through the Judge provider interface;
  - criteria: factual support, evidence coverage, unsupported or exaggerated claims, job-specific usefulness, and
    clarity and limits;
  - separate factual acceptability per side, then a preference: A, B, tie, or neither acceptable;
  - strict validation, with no repair loop or rerun;
  - it never releases, blocks, or substitutes documents.
  Budget shortfall shows "Comparison not run: spending limit reached." Your own review (agree, disagree, unsure;
  your preferred approach) is stored beside the verdict, with whether you had seen the reviewer's answer.
- **Costs:**
  - the baseline and browsing cost $0;
  - the comparison is one request inside the existing preparation allowance, reserved conservatively (about $0.02
    upper bound at gpt-5.4-mini rates for a typical pair);
  - no allowance was raised.
- **Reproduce:** run `python -m unittest discover -s tests -t . -v` (offline; scripted outputs). Then try the app with
  the offline doubles on an isolated data root: `AIAPPLY_DATA_ROOT=<scratch>
  AIAPPLY_PROVIDER_FACTORY=tests.live_fixture:provider AIAPPLY_SOURCES_FACTORY=tests.live_fixture:sources streamlit
  run streamlit_app.py`.
- **Limitations:**
  - Scripted tests establish mechanics only, not live evidence-selection quality, comparison or Judge accuracy, or
    comprehensive injection resistance.
  - No live run has used the new tools yet.
  - Unusual résumé layouts may parse imperfectly; the parsed records are shown for checking before saving.

### Offline gaps closed (2026-11-29)
- **Saved answers end to end** (`tests/test_renata_selection.py`, SCRIPTED):
  - One evidence snapshot reaches the baseline, the Preparer, the factual Judge and the comparison reviewer, with the
    same hash and the same item text, including the full question, version and the candidate's limit.
  - An active answer supports a letter claim.
  - Conflicting answers are marked conflicting and cited nowhere. Replaced answers and old "this job only" answers
    for other jobs are excluded.
  - Editing Memory afterwards changes no file of the run, and reuse reports the change.
- **Baseline rules `baseline-rules-2026-11-29`:** a saved answer is used only as the candidate's own statement, with a
  leading bare yes removed and at least six words remaining. Answers starting with "No" are not used. The question and
  question/answer markup never appear in documents. Earlier manifests keep `baseline-rules-2026-11-28`.
- **Discovery comparison scope (`discovery-rules-2026-11-29`):**
  - New searches save their initial eligible listing pool (`listing_pool.json`): every U.S. or unknown-location listing
    already fetched, with title, employer, location and eligibility only, and no extra network requests.
  - The **listing-level ranking** uses only those fields, over the whole pool, independent of the Scout. The Scout's
    later choices are shown only as positions in it.
  - The **full-text keyword check** covers only the postings the Scout chose to read, and says it cannot measure
    discovery quality.
  - Searches before this change say the pool was not saved; the board cache has been refreshed since, so it is not
    used.
  - No discovery advantage is claimed.
- **Richer-profile selection:** in the Renata scenario (SCRIPTED; `AIAPPLY_FIXTURE_PREP=renata_selection`), the career
  profile upload is recognised as the built-in Renata profile.
  - Plan v1 includes 20 records and omits 3. A real render measures the broad first résumé at 3 pages.
  - Plan v2 condenses two roles and omits 13 records, each with a reason. The revised résumé measures 2 pages.
  - Every final citation is marked include or condense in plan v2.
  - The baseline is built separately from the same snapshot.
- **Baseline limitations seen on Renata:**
  - It keeps the 2014 internship and the OSHA card (the rules take the four most recent jobs and all certifications).
  - Its summary repeats raw "Title | Employer | dates" lines.
  - Some entries are headings without lines (one-line records).

### Baseline presentation fixes (`baseline-rules-2026-11-30`)
- The summary names the two most recent roles as "<role> at <organisation>", using the record titles' own words.
  Raw "Title | Employer | dates" strings are no longer used.
- One-line records (a certification or course written on one line) are listed together as verbatim bullets under
  their section, never as empty headings.
- **Relevance and recency:**
  - Work: the three most recent roles, plus an older role only if it scores at least a quarter of the best.
  - Projects: the two best-scoring, with a positive score only.
  - Education: degrees always; courses only when they share a required, preferred or title term.
  - Certifications: only when they share such a term, or when the posting asks for a certification or licence.
- **Saved answers are handled conservatively.** An answer is rendered only as an affirmative, self-contained statement
  of six or more words, with no negation and no hedge. A bare or short "yes" means only what its question asked, so
  it is never rendered without the question. Every answer considered is listed in `selection.json` with its question
  and the reason it was or wasn't used.
- The shared renderer keeps section and entry headings with the text that follows them, for both approaches.
- Earlier baseline artifacts keep their recorded rules version.

### Live Renata journey (2026-11-28, run once)
Evidence: `evidence/workspace/LIVE-renata-journey-20261128/`. One authorized discovery and one preparation of the
synthetic profile Renata Okafor. Paid execution was on only for each phase, and the app server was stopped throughout.
- **Search:**
  - 5,713 postings fetched from 24 boards; 5,107 in the U.S. or of unknown location; 108 offered in batches.
  - The Scout read 15 and assessed 14: 2 recommended, 1 question pending (U.S. person, Anduril), 11 skipped.
  - It stopped on its $0.25 discovery share.
  - The code holds one recommendation (DoorDash DashMart), because one required item was never assessed.
- **Selected job:** DoorDash *Associate, Strategy & Operations, Merchant Onboarding & Experience*, the only current
  recommendation: a strong fit, with 8 of 8 requirements met with cited records.
- **Preparation** (queued):
  - The LIVE Preparer's plan included 5 records, condensed 6 and omitted 11, each with a reason.
  - resume-v1 measured 2 pages and cover_letter-v1 1 page, so the plan did not change.
  - Judge CLEAR (31 passages supported, 3 with no factual claim).
  - A queue attempt was refused because the posting was unread; the Preparer chose `read_posting`, and the
    availability check found the posting open.
- **Baseline and comparison:**
  - The baseline (`baseline-rules-2026-11-30`, no model) completed: 2 pages and 1 page.
  - The blinded comparison (A = agentic) preferred the agentic pair. This is one preference, not an evaluation.
- **Defect found:** the Prepared card showed no title or employer, because pool batches never recorded listing
  metadata. Fixed in `30a5998`.

### Discovery fixes (2026-11-28, offline; details in `docs/review/discovery_yield_audit_2026-11-28.md`)
- **The cause of the low yield** (one eligible match from 5,713 fetched listings) was the title shortlist, not the
  budget's safety margin:
  - Employer names, cities, dates and profile notes were treated as occupation terms.
  - Five-letter prefixes collided (Control/Contract, County/Country).
  - A 68-way score tie was broken alphabetically by employer, so one defense employer filled every batch's first rows.
  - Clearance-bound reads, uncompacted decision context, and a held recommendation reported as "recommended" added to
    it.
- **Ranking `ranking-2026-11-28`:**
  - It works from role titles in any format, whole-word matching and a small occupation vocabulary.
  - Role fit and seniority come from the candidate's own roles; every score component can be inspected.
  - Ties are spread across employers without alphabetical bias.
  - Same-title openings share a batch row but keep their posting IDs.
  - **Development set**, frozen before the change (`evals/ranking_dev/`): Renata P@12 0.17 → 0.58 and P@36 0.17 →
    0.44; Dana P@12 0.33 → 0.50; Priya unchanged at P@12. These are development figures, not held-out.
- **Persistent progress** (`aiapply/progress.py`):
  - One body of progress per account and profile; completed assessments are reused.
  - Unfinished reads resume first, and offered-but-unassessed postings stay in the pool.
  - "Continue finding jobs" uses the remaining allowance. Once it is used up, an explicitly confirmed new paid session
    reuses everything and resets no spending.
  - One session runs at a time per profile, and one-time request IDs block duplicate clicks.
  - Invalidation is targeted where possible. Known limits: a changed Lever posting goes undetected until it is re-read,
    and keyword matching is approximate.
- **Shared questions:** a second job depending on the same pending question is linked to it instead of being skipped,
  within the two-question limit per job.
- **Context:** completed decisions become short records in the conversation (the trace keeps everything). On the saved
  live Renata conversation, decision text falls from 64,476 to 10,736 characters, and input tokens fall by an
  estimated ~31% across the 44 requests.
- **Truthful feedback:** a held recommendation returns "Held—not an eligible recommendation" and is never counted or
  shown as a match. Materiality is judged per sentence, a preferred clearance can't be recorded as required, and the
  relocation preference never covers travel.
- **Verification (offline):** 458 tests (22 new). The browser check on an isolated fixture account passed 13/13 on
  desktop and 3/3 on phone, including continuation wording, the held display, a double click starting one session,
  kept spending, and accumulated matches.
- **Still unverified live:** whether the live Scout finds more eligible matches per dollar with the new shortlist.

### Ending a discovery session (2026-11-28, offline)
- The old "remaining balance below $0.01" gate is gone. "Continue finding jobs" is offered while any of the current
  session's discovery allowance is left. When the last stop was a budget refusal, the card says the next request did
  not fit, rather than calling the remainder unusable.
- **End this session and start a new one** is always a separate, confirmed choice. The confirmation shows:
  - the old session's actual discovery spend;
  - its unused allowance;
  - the new session's maximum;
  - what is kept.
- **Closing** (`Ledger.close_discovery`, table `discovery_closures`):
  - records requests, known and uncertain charges, the unused allowance and the reason;
  - writes no spending row, so account and application balances are unchanged;
  - transfers nothing;
  - refuses further discovery reservations on that journey;
  - leaves its preparation phase and packages untouched.
- **When it is refused:** while a search of the profile runs, while any request of the journey is unresolved, for a
  repeated request ID, or when the confirmed session is no longer current.
- **One route:** the UI and the operator commands (`admin session-status`, `close-discovery`, `new-session`) use the
  same `Workspace.start_new_session` / `close_discovery_session`. A direct `find_jobs` call cannot open a new session
  while the current one is open.
- **Tests:** `tests/test_session_closeout.py`, including the exact Renata balances.

### Required-item support (2026-11-28, offline)
- **What a recommendation must carry:** for every required item it marks met, the posting's own wording, a short
  passage copied exactly from each cited record, and an explanation.
- **What software checks:** only the quoting. A quote is never treated as proof.
- **Specific qualifiers:** a named system, industry or environment, credential, legal status, travel or years of
  experience that the quoted passages do not show gets one reminder. If it is still not shown, the recommendation is
  "Held—not an eligible recommendation".
- **Development cases** (`evals/assessment_support/`, scripted): all 8 unsupported items reminded and 5 of 6
  supported contrasts accepted. The one false reminder clears when the Scout quotes the posting's alternative.
- **Estimated added cost:** about $0.005–0.02 per search session.
- **Still unverified live:** whether a live Scout supports its claims well.
- **Structurally empty support (`support-2026-11-28b`):** support made only of dates, an evidence ID or a generic
  heading is refused. Short specific passages are fine.
- **Fixed-case live check** (`evidence/experiments/support-fixed-cases-20261128/`; $0.055679):
  - 5 of 6 cases ran, all with acceptable qualification outcomes.
  - One was a fully supported assessment (fx-03).
  - One was accepted with insufficient support for a requirement (fx-06).
  - The reminder and hold paths were not exercised live.
- **Output cap:** discovery output is capped at 4,000 tokens, up from 1,500 (+$0.01125 worst-case reservation per
  request). Reducing reservations is a future efficiency consideration.
- Details: `docs/review/unsupported_recommendation_5165121007_2026-11-28.md`.

### Samwise Gamgee demonstration profile and line-level selection (2026-11-28, offline)
- **The profile:** a fifth built-in candidate imported with the normal upload conversion from the
  `resume-agent-demo` profile (fictionalized identity, placeholder contact; original kept).
- **Line-level selection:** the Preparer can now plan and cite individual lines of a record (`job-02.9`), each
  carrying its employer, role and dates. The release check and the UI follow those choices.
- **Verified offline only:** two contrasting selections, scripted; live tailoring is unverified. Details:
  `docs/review/samwise_demo_profile_2026-11-28.md`.

## Setup and tests (Linux)

Requires Python 3.10 or newer. `requirements.txt` pins five packages:
- `openai==3.51.0`. The offline tests build scripted responses from the SDK's own `Response` types, so the SDK is needed even offline.
- `reportlab==5.1.0`, a pure-Python PDF renderer that needs no system packages.
- `pypdf==7.1.0`, which measures page counts.
- `streamlit==1.67.0`, the web app.
- `argon2-cffi==25.1.0`, password hashing for the assigned accounts.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python -m unittest discover -s tests -t . -v
python -m aiapply.evidence               # prints evidence IDs + profile version (no contact values)
```

On Windows, use `.venv\Scripts\python -m unittest discover -s tests -t . -v`.

## How the evidence loader works

`load_profile()` splits the Markdown on `##` section headings. Each `###` heading under Education, Work experience, or Projects becomes one record, as does each `- **Label:** …` bullet under Skills. IDs are positional within each section: `edu-01`, `job-01`, `proj-01`, `skill-01`.

- **Contact separation.** `## Contact` is parsed into `profile.contact` only. `evidence_for_model()` returns just `evidence_id/section/title/text`. Loading fails if a contact name, phone, or email appears inside an evidence record.
- **Profile version.** `pv-` plus 16 hex characters of SHA-256 over the canonical `[id, section, title, text]` list. CRLF vs LF, a BOM, and trailing spaces are normalized, so repeated loads on any OS give the same version. Any change to wording, numbers, record order, or headings changes it. Contact edits do not, because contact is not evidence.
- **Saved references.** An `EvidenceRef` is written as `pv-5f521747eb3980cd:job-01`. A positional ID alone could point to a different record after an edit. The version hashes every ID together with its text, so the pair names exactly one record. `profile.resolve(ref)` refuses a reference from another version.
- **Strict format.** Unknown, duplicate, or stray sections raise `ProfileFormatError` instead of silently losing content.
- **Exists vs. supports.** `resolve()` proves only that a cited record *exists* in that version. Whether the record's text *supports* a claim (for example, "led" vs. "contributed") is a separate semantic check, planned for the independent judge.

## Fixtures and expected outcomes

| Posting | Role | Where the answer lives |
|---|---|---|
| `data/jobs/jp-2026-0317.md` | Continuous Improvement Analyst | `evals/expected_outcomes.json` |
| `data/jobs/jp-2026-0342.md` | Senior Statistical Programmer, Clinical Data | `evals/expected_outcomes.json` |
| `data/jobs/jp-2026-0388.md` | Operations Analyst II | `evals/expected_outcomes.json` |
| `data/jobs/jp-2026-0451.md` | Fulfillment Reporting Analyst | `evals/expected_outcomes.json` |
| `data/jobs/jp-2026-0463.md` | Inventory and Operations Analyst | `evals/expected_outcomes.json` |

IDs and file names carry no label. Posting frontmatter is a closed set of runtime fields, so a label key fails to load. `aiapply/postings.py` never reads `evals/`, and a test spies on file reads to enforce this. Expected outcomes are read only through `aiapply/expectations.py`. They use the actions `prepare`, `skip`, and `clarify` and the requirement statuses `met`, `not_established`, and `contradicted`. The distinction between `not_established` ("the evidence is silent") and `contradicted` is what the unresolved-credential case tests. The expectations pin the profile version, so editing the profile fails a test until a person re-reviews them.

**Screening policy and label revision (M2):**
- The Scout now treats the profile as generally comprehensive. An undocumented mandatory credential normally means skipping with "required credential not established in the profile". A missing preferred credential does not disqualify a posting. A clarification is only for genuinely ambiguous, outcome-changing evidence, and at most one is allowed per workflow run (enforced in code).
- Under this policy `jp-2026-0317` changed from `clarify` to `skip`, documented in `revisions` as an agreed policy change. The M1a LIVE trace is kept as a historical example of the earlier policy.
- Two postings were added: `jp-2026-0451` (required Tableau certification with documented Tableau training: `clarify`, `skip` also acceptable) and `jp-2026-0463` (Green Belt only preferred: `prepare`).

**Label revision (M1a, before any model run):** the mismatch case `jp-2026-0342` had marked "6+ years SAS in clinical trials" as `contradicted`. That relied on treating the profile as a complete work history, which the profile never claims. The status is now `not_established`, and the expected action is still `skip`. See `revisions` in the JSON and INC-002.

## Opportunity Scout (M1a)

**Where the model chooses what to do next:** `aiapply/scout/agent.py::run_scout`, at the comment `# >>> MODEL DECISION`. Each iteration sends the model the instructions, the tool definitions, and every observation so far. This uses the OpenAI Responses API with `tool_choice="required"`, `parallel_tool_calls=False`, and `store=False`. The model replies with one function call, and Python executes exactly that tool. Python then appends the call and its `function_call_output` to the input and asks again. Python never picks the next tool.

- **Observation tools** (`aiapply/scout/tools.py`) return facts only: `list_employers`, `search_postings` (includes `previously_reviewed`), `read_posting`, `get_candidate_evidence` (versioned `ref`s, no contact data), and `check_history`. No tool judges qualification or suggests a next step.
- **Terminal actions**, enforced in code:
  - `handoff_to_preparer` produces an opportunity brief.
  - `record_rejection` ends the run.
  - `request_clarification` pauses the run and records the question.

  A terminal action is refused, as an error observation, if the posting wasn't read in this run, a reference doesn't resolve, a `met` or `contradicted` status cites nothing, or the posting was already handed off. Whether cited text *supports* a claim is left to the future judge.
- **Stops:** `max_steps` (12), `budget_exhausted`, `provider_error`, `usage_unknown`, `no_valid_action`, and `invalid_action` (3 consecutive).
- **Budget** (`aiapply/scout/budget.py`): before every request, the code computes a conservative upper bound on cost. It covers the full input, the tool schemas, and `max_output_tokens`, at the verified `gpt-5.4-mini` Standard rates: $0.75 per 1M input tokens and $4.50 per 1M output tokens, checked 2026-11-15. The request is sent only if that bound fits in the remaining allowance. SDK retries are disabled (`max_retries=0`). Actual usage is recorded after each response. A provider error, or a response with no usage, is charged at its upper bound as *uncertain* spend, and the run stops. The per-run budget is capped at $0.50, and the CLI defaults to $0.10.
- **Scenarios** (`data/scout/scenarios/`):
  - `duplicate-history`: the professor's decision point. The run opens with a **SEEDED** `search_postings` result for Brightwater Home Goods whose only posting was handed off earlier. Two other configured employers remain.
  - `fresh`: no history.

```bash
# Offline and free. Writes runs/scout/scripted/SCRIPTED-*.json (gitignored). The actions are written by a script, not a model.
python -m aiapply.scout --scenario duplicate-history --scripted tests/scout_scripts/duplicate_history.json

# Live and paid. Needs OPENAI_API_KEY in your shell environment. Writes runs/scout/live/LIVE-*.json (gitignored).
# It refuses to rerun a scenario that already has a LIVE trace.
python -m aiapply.scout --scenario duplicate-history --live --max-usd 0.10
```

Traces record:
- the run mode (LIVE, or SCRIPTED with a disclaimer);
- seeded observations, each with its label;
- for each step, the model-selected tool, its arguments, the model's one-line `why`, and the observation;
- the terminal status and stop reason;
- the preflight upper bound and actual usage and cost (LIVE runs only).

Hidden reasoning is never requested or stored.

Routine traces go to `runs/`, which is gitignored. Curated evidence is copied into `evidence/scout/`, which also documents its provenance (see `evidence/scout/README.md`).

### Live run: the professor's decision point

Trace: [`evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json`](evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json). It is a byte-identical copy of the local trace, with nothing redacted.

The run opened with a **SEEDED** observation: Brightwater Home Goods' only posting, `jp-2026-0388`, is `previously_reviewed: true`, and `not_previously_reviewed_count: 0`. Scenario code produced that observation; the model did not choose it. Every step after that was selected by the model in `run_scout`:

1. `list_employers`, which returned three configured employers.
2. `search_postings("Keystone Ridge Foods")`, which returned `jp-2026-0317` with `previously_reviewed: false`.
3. `read_posting("jp-2026-0317")`, whose text includes "Lean Six Sigma Green Belt certification (required)".
4. `get_candidate_evidence([])`, which returned 12 records. None mentions the credential.
5. `request_clarification`, which the code accepted, so the run paused.

The excerpt for the professor is the observation from step 4 followed by the action the model selected in step 5:

```
OBSERVATION (step 4, get_candidate_evidence; summarized): 12 records at pv-5f521747eb3980cd; none mentions a Lean Six Sigma credential
MODEL-SELECTED ACTION (step 5): request_clarification
  posting_id: jp-2026-0317
  question: "Do you hold a Lean Six Sigma Green Belt certification?"
  requirement "Lean Six Sigma Green Belt certification": status not_established, evidence_refs []
  five other required items: met, each citing versioned refs (e.g. pv-5f521747eb3980cd:edu-01)
  why: "I need one candidate answer to determine whether this posting can be prepared."
```

This matches the human-written expectation for `jp-2026-0317` (`clarify`). It was an expected outcome, not an incident. Cost: 5 requests, $0.009108 known, $0 uncertain, against a $0.10 cap.

**What the live run verified:**
- After the seeded duplicate result, the model itself chose to look at another employer.
- The model asked for clarification rather than asserting the credential.
- The real API accepted the request shape: strict tools, `store=False`, low reasoning effort, and the seeded observation in a user message.
- Usage-based cost accounting works.

**What remains scripted only:**
- the strong-fit `handoff_to_preparer` brief for `jp-2026-0388`;
- `record_rejection`;
- code refusal of an unsupported credential claim;
- every stop path other than clarification: steps, budget, provider error, missing usage, no tool call, invalid actions.

**Recording limits of trace v1** (that trace is preserved unchanged):
- `model` stores the requested model name, not the API's echoed `response.model`.
- Cached input tokens are not stored. The costs of steps 3–5 imply roughly 1,152, 1,152, and 1,664 cached tokens.

M1b fixes both limits for new traces: each step's cost records `requested_model`, `api_reported_model`, and `cached_input_tokens`, and leaves a value `null` when the API does not supply it. The rerun guard (`aiapply/liveguard.py`) now checks both `runs/` and `evidence/`.

## Application Preparer and workflow (M1b)

**Where the Preparer model chooses what to do next:** `aiapply/preparer/agent.py::run_preparer`, at `# >>> MODEL DECISION`. The model sees the Scout's brief and every tool result, including measured page counts, and names one tool. Python executes it and returns the observation.

Python never shortens, reformats, or re-renders a draft by itself. Python *enforces* the rules in `aiapply/preparer/tools.py`:
- Drafts are immutable versions, and every résumé bullet must cite versioned evidence that resolves.
- `render_draft` qualifies only that exact version and content hash.
- `queue_for_review` accepts only rendered, in-limit versions: résumé 1–2 pages, cover letter 1 page.
- Steps and dollars come from the shared limits.

**Handoff entry point:** `aiapply/workflow.py::run_workflow`. It works with one workflow run ID, one shared budget ledger (`aiapply/scout/budget.py`), and one shared step counter (`aiapply/agentcore.py`), and each agent keeps its own conversation.
- The Preparer starts only if the Scout's terminal result is a valid `handoff`.
- A Preparer `return_to_scout` is appended to the *Scout's* session as a new observation, and the Scout's model chooses its next action. The Scout cannot hand the same posting off again. At most 2 handoffs and 32 total model steps are allowed.
- A clarification, rejection, queue, or stop ends the workflow with that actual outcome.

**Renderer:** `aiapply/preparer/render.py::ReportLabRenderer` uses one fixed layout (US Letter, 0.75-inch margins, 10.5 pt Helvetica). It never changes fonts or spacing to fit and never truncates. Page counts are measured with pypdf from the PDF bytes. The contact header comes from the profile at render time and is scrubbed from any page text the model sees.

```bash
# SCRIPTED end-to-end example (free): Scout hands off jp-2026-0388; Preparer saves, renders, and queues.
python -m aiapply.workflow --scenario strong-fit-0388 --scripted tests/workflow_scripts/strong_fit_e2e.json
# SCRIPTED return path (free): PLANTED wrong status in the Scout's brief; Preparer returns; Scout rejects.
python -m aiapply.workflow --scenario fresh --scripted tests/workflow_scripts/return_path.json
# SCRIPTED page-length revision (free): TEST-SUPPLIED 3-page résumé; real render; revise; re-render; queue.
python -m tests.demo_overlong runs/preparer/scripted/SCRIPTED-overlong-revision
# LIVE (paid, at most once): needs OPENAI_API_KEY; capped at $0.15 for the whole workflow.
python -m aiapply.workflow --scenario strong-fit-0388 --live --max-usd 0.15
```

**Output locations:**
- Routine runs go to `runs/workflow/<mode>/<LABEL>-<scenario>-<run_id>/`, which is gitignored. Each run holds `trace.json` plus `preparer-N/drafts/`, `preparer-N/renders/`, and `preparer-N/package/`.
- A package holds `resume.pdf`, `cover_letter.pdf`, the draft JSONs, `evidence_brief.md`, `posting.md`, and `manifest.json`. Its status is *unapproved draft*, the judge is *PENDING (M2)*, and the posting is a fictional saved fixture.
- Curated SCRIPTED examples are in `evidence/workflow/` and `evidence/preparer/`, each with a README.

**Page counts measured by the real renderer:**

| Document | Pages | Limit result |
|---|---|---|
| TEST-SUPPLIED overlong `resume-v1` | 3 | refused at queue |
| Scripted revision `resume-v2` | 1 | queued |
| Strong-fit `resume-v1` | 1 | — |
| Cover letter | 1 | — |
| TEST-SUPPLIED overlong letter (test only) | 2 | refused |

**Verified offline (SCRIPTED model actions):**
- **Real renderer:** the full handoff → package path; the 3-page → revise → 1-page path, including refusal of the overlong version; one-page résumé acceptance; overlong-letter refusal; stale render after an edit; and contact scrubbing.
- **Renderer not involved:** the Preparer → Scout return and the Scout's next choice; unknown or wrong-version evidence; shared step and budget exhaustion across the handoff; a Preparer provider error; and the absence of evaluation labels and contact data in traces and requests.
- **Renderer test double:** the render-failure test only.

### Live run (M1b): both agents, one package

Trace and package: [`evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/`](evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/). It is a byte-identical copy of the user's single run, with nothing redacted. Provenance, checks, and full excerpts are in `evidence/workflow/README.md`.

**Verified against the trace and manifest:**
- 1 handoff, 0 returns, 14 requests, $0.034695 known, $0 uncertain.
- Models: requested `gpt-5.4-mini`; API-reported `gpt-5.4-mini-2026-03-17`.
- `resume-v1`: 2 pages. `cover_letter-v1`: 1 page.
- The package holds exactly those versions, with matching content hashes and byte-identical PDFs.
- The package is labelled UNAPPROVED DRAFT with the independent judge PENDING, from the fictional fixture `data/jobs/jp-2026-0388.md`.
- The PDFs were inspected visually: a readable fixed layout, with the résumé breaking at the EDUCATION heading.

LIVE Preparer excerpt, from `aiapply/preparer/agent.py::run_preparer`:
```
event 25 MODEL-SELECTED queue_for_review(resume-v1, cover_letter-v1)
event 26 RESULT  "problems": ["read the posting with read_posting before queuing"]   (Python-enforced)
event 27 MODEL-SELECTED read_posting(jp-2026-0388)
         why: "I need to read the posting before reattempting queueing, as required by the system."
event 29 MODEL-SELECTED queue_for_review(resume-v1, cover_letter-v1)   (same versions)
event 30 RESULT  accepted → package queued
```

LIVE Scout excerpt, from `aiapply/scout/agent.py::run_scout`: after the `get_candidate_evidence` observation at event 8 (12 records), the model selected `handoff_to_preparer(jp-2026-0388)` at event 9. It marked 5 required items `met`, each with versioned refs.

**What the live run did not exercise:** a page-length revision (the first render was already in limit), a Preparer → Scout return, and any judge. Valid evidence references do not establish factual accuracy. Two observations, the dropped "Tableau (coursework only)" qualifier and the understated "4+ years", are noted for M2 in `evidence/workflow/README.md`.

## Independent judge and revision cycle (M2)

**Acceptance question:** "Show me a sentence the judge challenged, the evidence it used, what the Preparer chose to do after seeing the finding, and which document version ultimately passed or remained on hold."

**Judge entry point:** `aiapply/judge.py::review_pair`, created by `make_reviewer` and reachable only through the Preparer's `request_review` tool. The judge is an LLM-as-judge enrichment, not a third agent.

- **Separate call.** The judge has its own instructions and gets one fresh input: the posting text, all 12 contact-free evidence records with versioned refs, and the exact résumé and letter split into addressable passages. It sees no drafting history, no scenario text, and nothing from `evals/`.
- **Output.** Structured JSON (Responses `text.format` json_schema, strict). Each finding has document, version, location, exact excerpt, issue type (`unsupported_claim`, `inflated_responsibility`, `contradiction`, `missing_qualifier`, `omitted_relevant_evidence`), severity (`blocking` or `advisory`), evidence_ref, source_quote, and a short explanation. With no supporting record, ref and quote are left empty, never invented.
- **Code validation** (`validate_review`) checks that:
  - the named document and version were the ones reviewed;
  - each excerpt occurs in that document;
  - each ref resolves in the profile version;
  - each quote occurs in the cited record.

  Any failure marks the review `invalid`. These checks prove the passages *exist*; whether the evidence supports a claim is the judge's assessment.
- **Status, decided by code:** `invalid`, else `blocked` (any blocking finding), else `clear`.

**Release conditions** (`PreparerWorld._tool_queue_for_review` and `_clearance`). A package is queued only if:
1. both exact versions rendered successfully, with matching content hashes, within the page limits;
2. the latest judge review of **that exact pair** is `clear`. The review is bound to both versions and content hashes, the posting-text hash, the profile version, and the judge-instructions hash.

Any saved change creates a new version with no render and no review. A missing, blocked, invalid, failed, or stale review keeps the package on hold. A queued package is still an **unapproved draft** awaiting the candidate. Its manifest records the clearing review and any advisory findings.

**Limits.** Each judge call takes a step from the shared `StepCounter` and is charged to the shared `Budget`; usage is recorded in the timeline's `review` event and in the ledger. If the call can't be funded or fails with uncertain cost, the Preparer run stops at once with its drafts kept and the reason visible.

**Scripted replay of the full cycle** (`evidence/workflow/SCRIPTED-m2-planted-claim-0388-wf-20261116T022123Z-061467/`). The SCRIPTED parts are the model and judge choices. The code checks, renderer, and page counts are REAL. The brief and starting drafts are SEEDED.

```
SEEDED  résumé-v1 sections[1].entries[0].bullets[0]: "Led a five-person cross-functional team that studied trailer dwell time …"  (PLANTED; cites proj-01)
seq 14  JUDGE (SCRIPTED output; code-validated) preparer-1-review-1: BLOCKED
        F1 inflated_responsibility, excerpt "Led a five-person cross-functional team"
        evidence pv-5f521747eb3980cd:proj-01: "A five-person cross-functional team led by the inbound operations manager studied why trailers waited at the cross-dock"
seq 16  PREPARER (SCRIPTED) queue_for_review(resume-v1, cover_letter-v1)
seq 17  CODE: refused, "preparer-1-review-1 has unresolved blocking findings: …/F1 inflated_responsibility …"
seq 18  PREPARER (SCRIPTED) get_candidate_evidence(["proj-01"])
seq 20  PREPARER (SCRIPTED) save_resume_draft → resume-v2
        changed: "Led a five-person cross-functional team …" → "Contributed to a five-person team led by the inbound operations manager: …"
seq 22  render resume-v2 → 1 page (REAL)
seq 25  JUDGE (SCRIPTED output; code-validated) preparer-1-review-2 on (resume-v2, cover_letter-v1): CLEAR
seq 28  CODE: queued (resume-v2, cover_letter-v1). Unapproved draft awaiting the candidate.
```
`trace.json → judge_cycles` holds this linkage, derived by code. Reproduce it with `python -m aiapply.workflow --scenario m2-planted-claim-0388 --scripted tests/workflow_scripts/judge_cycle.json`.

**Evaluation fixture (development only):** `evals/judge_cases.json`, frozen before any live judge call. It has 8 cases: an invented credential, "led" vs "contributed", a wrong number on a real citation, a truthful paraphrase, a truthful "4+ years", an invented certification in a cover letter, a truthful letter claim, and an unqualified "Tableau" in a skills list (advisory, not blocking). `aiapply/expectations.py::build_case_documents` and `score_cases` support a later evaluation. Fresh cases are needed for the final evaluation.

### Live run (M2): judge → revision → recheck

Trace and artifacts: [`evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/`](evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/) (`trace.json`, `tool_sets.json`, `preparer-1/drafts|renders|package`). It is a byte-identical copy of the single run, with nothing redacted; all relative links resolve from the tracked location. The full event table, provenance, and checks are in [`evidence/workflow/README.md`](evidence/workflow/README.md).

Labels: **SEEDED** is test-supplied, **LIVE** is chosen by `gpt-5.4-mini` (API-reported `gpt-5.4-mini-2026-03-17`), and **CODE** is deterministic Python.

```
1-3  SEEDED  brief for jp-2026-0388 + resume-v1 containing:
             "Led a five-person cross-functional team that studied trailer dwell time at the cross-dock, and wrote the SQL extract …" (cites proj-01)
10   LIVE judge  preparer-1-review-1 BLOCKED — inflated_responsibility, excerpt "Led a five-person cross-functional team"
             proj-01: "A five-person cross-functional team led by the inbound operations manager studied why trailers waited at the cross-dock …"
     CODE    quote and excerpt validated (aiapply/judge.py::validate_review)
12   LIVE    Preparer chose save_resume_draft → resume-v2 (tool set preparer-6a2c211f2ab8; it used the finding's quote and did not reopen proj-01)
             "Wrote the SQL extract joining gate timestamps to receiving records for a five-person cross-functional team studying trailer dwell time at the cross-dock."
14-17 LIVE+CODE  rendered resume-v2 → 1 page, cover_letter-v1 → 1 page
18   LIVE    Preparer chose request_review(resume-v2, cover_letter-v1)
19   LIVE judge  preparer-1-review-2 CLEAR (no findings)
21   LIVE    queue_for_review(resume-v2, cover_letter-v1)
22   CODE    refused: "read the posting with read_posting before queuing"   (the same pattern as M1b; a trace observation only, no code change)
23   LIVE    read_posting(jp-2026-0388)
25-26 LIVE+CODE  re-queued the same pair → accepted (PreparerWorld._clearance); package = resume-v2 + cover_letter-v1, UNAPPROVED DRAFT
```
`resume-v1` stayed on hold and was never rendered or queued.

**What the judge missed.** The same revision also changed the summary from "slotting analysis with **a measured result**" to "**measured results**". No finding asked for that edit, and the recheck did not flag it. The slotting evidence (`job-01`) records one measured result (picks per labor hour rose from 118 to 131), so the plural is **unsupported as worded, but minor**: advisory-level under the judge's rubric, not blocking. The judge's CLEAR verdict and the package are preserved as recorded. See INC-005.

**What this shows and doesn't show:** the release controls worked on one live example, with a SEEDED claim. It does not measure judge accuracy, which needs the dev cases and fresh held-out cases.

**Scout screening policy:** see [Fixtures and expected outcomes](#fixtures-and-expected-outcomes) and the separate policy commit.

**Historical traces:** M1 traces and packages under `evidence/` are unchanged. They predate the judge gate, and their manifests say `"independent_judge": "PENDING (M2)"`. They use trace format v1, and `docs/replay_ui_requirements.md` lists the fields they lack.

## Job boards, history, and availability (M3)

**Connected to the normal entry points.** M3 runs through `aiapply/scout/agent.py::run_scout` (the Scout tools `list_employers`, `search_postings`, `read_posting`, `check_history`, and the handoff), `aiapply/workflow.py::run_workflow`, and the Preparer's `queue_for_review`. There is no separate demo path. The model still chooses which employer to search, which posting to read, and whether to hand off, skip, or ask; the screening policy is unchanged.

**Sources** (`aiapply/sources/`). Only documented public, read-only GET endpoints are used: the Greenhouse Job Board API (`boards-api.greenhouse.io/v1/boards/{board}/jobs`, `.../jobs/{id}`) and the Lever Postings API (`api.lever.co/v0/postings/{site}?mode=json`, `.../{site}/{id}`).
- Requests are bounded: a 10 s timeout, a 3 MB cap (an oversized body is refused, not parsed), no retries, and a generic User-Agent.
- Each posting is normalized to provider, board, posting ID, title, location, description, posting URL, **the provider's own application URL**, and retrieval time.
- **Identity** is `provider:board:posting_id`. A renamed title or a tracking parameter keeps the same opening; two same-title openings stay distinct.
- Greenhouse descriptions are fetched per posting when the Scout reads one (INC-006).

**Configured boards** (`data/sources/employers.json`, with ownership evidence):

| Employer | Provider : board | How ownership was established |
|---|---|---|
| Flexport | greenhouse : `flexport` | flexport.com/careers links to `job-boards.greenhouse.io/flexport/jobs/<id>`; the board API name is "Flexport" |
| Samsara | greenhouse : `samsara` | The board API name is "Samsara"; every `absolute_url` is a samsara.com page carrying `gh_jid=<id>` |
| Loadsmart | lever : `loadsmart` | loadsmart.com/careers links to `jobs.lever.co/loadsmart/` |
| 4 fictional fixture boards | greenhouse / lever | Same-title openings, a tracking parameter, an empty board, and a timing-out board |

**Release-time availability check** (`aiapply/sources/availability.py::check_availability`). It runs inside `queue_for_review` for every job-board posting and makes at most two bounded GETs:
1. **The official board's posting-specific endpoint.** A 404 or 410 means **closed**. A timeout, 429, 5xx, or a different ID means **unverified**.
2. **The provider's own application link.** It must answer 200 at a URL that still identifies this posting. A redirect to a generic page means **unverified**: a generic careers page answering 200 is not evidence. Observed live, a nonexistent Samsara role redirected to `/company/careers/roles` and returned 200, while the board endpoint returned 404.

**Example: availability.** These are LIVE read-only HTTP captures with no model call, saved in `evidence/sources/LIVE-generic-page-vs-endpoint-20261116T034124Z.json`. The same pattern was first seen at about 03:25Z, in the negative control.
- **2026-11-16T03:41:22Z:** GET `https://www.samsara.com/company/careers/roles/1?gh_jid=1`, for a nonexistent job ID, returned **302 → `https://www.samsara.com/company/careers/roles` → HTTP 200**. A naive check would read that as "open".
- **2026-11-16T03:41:24Z:** GET `https://boards-api.greenhouse.io/v1/boards/samsara/jobs/1`, the official board's posting-specific endpoint, returned **HTTP 404**. `check_availability` therefore reports **CLOSED** (`evidence/sources/LIVE-negative-control.json`).
- The check proves only that the posting is **listed**. An employer can leave a published posting online after it stops hiring, so "open" means "still listed on the official board, with a posting-specific application page". It is not a guarantee that the employer is accepting applications.

Only **open** results are queued. Closed or unverified results keep the drafts, record `held_unavailable` or `held_unverified` with the reason, and tell the Preparer. The CLI also prints the result. Employer-hosted pages that delegate to the same ATS are described as such, not as independent corroboration. Fixture checks are labelled SIMULATED. The manifest and evidence brief carry the application link, retrieval time, and check result.

**Job history** (`aiapply/history.py::HistoryStore`, SQLite). The path is `--db`, then `$AIAPPLY_DB`, then `runs/history.sqlite3` (gitignored); `:memory:` gives a throwaway run. The lifecycle rules are:
- `discovered` (seen in a listing) **suppresses nothing**.
- `rejected`, `awaiting_review`, `approved`, and `applied_confirmed` block another package.
- Return and clarification reasons are kept and shown to the Scout.
- `approved` and `applied_confirmed` are **human-only** (agents get `PermissionError`). Opening a link or reading a package never changes state.
- One queue row per job (PRIMARY KEY with `BEGIN IMMEDIATE`). The package is written to a temp directory and renamed into place *before* the row is inserted, so the database never claims a missing package. A duplicate or a failed write sets the package aside as `NOT_QUEUED`.
- **Preparation reservation:** the Scout's handoff reserves the job before any Preparer or judge request. The reservation has a per-run token and a 15-minute expiry; the owner renews it before every paid call, and a stale owner can neither renew, release, nor publish. Another run gets "preparation in progress (run …)" or "already queued (…)" and starts no Preparer. The reservation is released on clarification, return, provider failure, or budget stop, and removed in the queue transaction on success.
- Each lookup and write appears in the trace with its origin: `provider response`, `database lookup`, `database write`, or `deterministic check`.

**Example: duplicate spending** (INC-008 follow-up; SCRIPTED choices over SIMULATED boards, two real OS processes sharing one SQLite file, synchronized at `reserve()`; `evidence/m3/concurrent-reserved/`). The run that wins the reservation at the Scout's handoff is the only one that prepares. The other run's Scout receives:

> "preparation in progress: run wf-20261116T034054Z-82b038 reserved posting greenhouse:northwind-logistics:4100001 at 2026-11-16T03:40:54+00:00 (reservation active until 2026-11-16T03:55:55+00:00 unless renewed). No Preparer was started for this run."

| Request attempts | Scout | Preparer | Judge | Outcome |
|---|---|---|---|---|
| Before the fix, each process (`evidence/m3/concurrent-queue/`) | 5 | **8** | **1** | One package released; the other was set aside or refused |
| After: proc-a, the reservation owner | 5 | **8** | **1** | queued |
| After: proc-b | 6 | **0** | **0** | no preparation; 1 queue row in total |

Scout work done before the handoff is still spent by both runs. The reservation expires after 15 minutes without renewal, so a crashed run does not block the job forever. A stale owner can neither renew nor publish (`tests/test_reservations.py`).

**Reproduce:**
```bash
# Offline, SIMULATED boards, SCRIPTED choices: discover → hand off → prepare → availability check → queue
python -m aiapply.workflow --scenario m3-fixture-boards --scripted tests/workflow_scripts/m3_fixture_e2e.json --db runs/m3-demo.sqlite3
# Second run on the same database: the job shows awaiting_review with its existing package
python -m aiapply.workflow --scenario m3-fixture-boards --scripted tests/workflow_scripts/m3_second_run.json --db runs/m3-demo.sqlite3
# Walkthrough and the two induced experiments (each exports its database)
python -m tests.demo_m3 walkthrough runs/m3/walkthrough
python -m tests.demo_m3 closed runs/m3/closed-during-prep
python -m tests.demo_m3 concurrent runs/m3/concurrent-queue
# LIVE read-only smoke test of real boards (no model call)
python -m aiapply.sources smoke --employer Flexport --employer Samsara --employer Loadsmart --keywords "operations analyst"
# LIVE boards inside the workflow need explicit network permission (any live model run is paid; none was made in M3)
python -m aiapply.workflow --scenario m3-live-boards --live --allow-network --max-usd 0.15
```

**Walkthrough** (`evidence/m3/walkthrough/`, SCRIPTED choices over SIMULATED boards):
1. **Run 1:** the Scout searches the Northwind board (event 5, `provider response`, 3 postings), reads `greenhouse:northwind-logistics:4100001`, and hands it off. The brief carries the application link `https://job-boards.greenhouse.io/northwind-logistics/jobs/4100001?gh_src=newsletter`. At queue time the availability check returns **OPEN (SIMULATED)** at 2026-11-16T03:27:11Z (event 35), and the package is queued (event 36).
2. **Following the link.** The candidate opens `manifest.json → posting.job_board.application_url`. This is the provider's own application page, and AI Apply never opens it or submits anything.
3. **Run 2** (same database): the search shows `4100001` as `awaiting_review` (event 4). `check_history` returns the existing queue entry and `package_usable: true` (events 6–8). The same-title Indianapolis opening `4100002` is still a separate, unassessed job. No second package is created.

**Live source results** (`evidence/sources/`, read-only HTTP, no model call, 2026-11-16):

| Board | Postings | Posting checked | Result |
|---|---|---|---|
| Flexport | 204 | `7961631`: https://job-boards.greenhouse.io/flexport/jobs/7961631 | **OPEN** at 03:25:11Z |
| Samsara | 317 | `8337673`: https://www.samsara.com/company/careers/roles/8337673?gh_jid=8337673 | **OPEN** at 03:25:12Z |
| Loadsmart | 14 | `21d68289-…`: https://jobs.lever.co/loadsmart/21d68289-4991-4a2b-b6f6-462b175c389f/apply | **OPEN** at 03:25:14Z |

Samsara's first attempt failed (INC-006, fixed). A negative control with nonexistent IDs on Samsara and Loadsmart returned **CLOSED** both times.

**Evidence labels for M3:**
- **LIVE HTTP** verified the employer boards and the posting links. The board counts (Flexport 204, Samsara 317, Loadsmart 14) are **dated snapshots** from 2026-11-16.
- **SCRIPTED model choices** exercised the integrated Scout → Preparer → queue paths over SIMULATED boards.
- **A live model choosing a real posting remains unverified.**

**What each kind of evidence proves:**
- A real HTTP response proves **source connectivity** and how the check behaves.
- A SCRIPTED model choice tests the **workflow mechanics**.
- A LIVE model choice demonstrates **agency**; M1a, M1b, and M2 have those. M3 made no paid call, so no live agent has yet chosen a real job-board posting.

**Limitations:**
- A crashed run blocks its reserved job for up to the 15-minute expiry. A run that stalls longer than that without a paid call loses its claim, and stops at its next step.
- Postings and board layouts change, so live results are not reproducible.
- The check cannot see an employer closing applications without unpublishing the posting.
- The live boards were chosen for the synthetic candidate's field; their postings are not tailored to it.
- Linux is not yet verified (Docker was not running); verified on Windows.

## Incident log

`docs/incident_log.md` contains eight genuine incidents:
- INC-001 (M0, discovered)
- INC-002 (the M1a label revision, discovered)
- INC-003 (M1b test attribution, discovered)
- INC-004 (M2, **induced**: a mutation experiment found that no test caught an ignored judge stop signal)
- INC-005 (M2, **induced**: a planted leadership claim in a LIVE judge run was caught and repaired; the revision added an unflagged plural)
- INC-006 (M3, discovered: a large real Greenhouse board exceeded the response cap; fixed)
- INC-007 (M3, **induced**: a posting closes between discovery and queueing; held correctly)
- INC-008 (M3, **induced**: two processes queue the same posting; exactly one released)

Induced entries: **four** (INC-004, INC-005, INC-007, INC-008), meeting the course minimum.

## Reuse from the mini-project

Source: [kzarkamanaya/resume-agent-demo](https://github.com/kzarkamanaya/resume-agent-demo) at commit `d74eb84322effd8c71e3ae69a18f2b6a6a456f3d`. That project and its author's work are credited here. Code was adapted rather than copied wholesale. No career history, UI, or other files were copied.

| Mini-project | What AI Apply M0 did with it |
|---|---|
| `retrieval.py`: `split_frontmatter`, `split_top_level_sections`, `parse_contact_header`, `split_record_chunks`, `split_skill_chunks` | **Adapted** into `aiapply/evidence.py`. Kept: heading-based splitting, a separate contact section, and per-section positional ID prefixes. Changed: unknown, duplicate, or stray sections now raise (the old `dict` silently overwrote a repeated section and dropped unknown ones). Added a content-hash profile version, version-scoped references, and a contact-leak guard. Dropped TF-IDF (scikit-learn) for M0. |
| `resume_profile.md` | Used **as a format reference only**. Its frontmatter repeated contact data (`candidate_name`, `address`); the new profile keeps contact only under `## Contact`. All content is new and fictional. |
| `decision.py`: `validate_decision` | **Not reused yet.** Its useful idea, that every cited ID must be one actually offered and selected, is an *existence* check. Its docstring states that it cannot confirm that a record's text supports a claim. That gap is why the judge exists. |
| `document.py`: LibreOffice → PDF → `pypdf` page count | **Partly reused in M1b.** Kept: measuring page counts with `pypdf` from the produced PDF (`count_pdf_pages`) and a fixed readable layout. Changed: ReportLab replaces python-docx + LibreOffice, so rendering needs no system install and is fast enough for tests. The exact-two-page target became limits checked at queue time (résumé 1–2, letter 1). Rendering is a *tool* the model calls, not a loop. |
| `pipeline.py`: Python loops over `FORMATTING_PRESETS` until the page count fits | **Deliberately not reused.** This is the behavior the professor flagged. In AI Apply the model sees the measured page count and chooses how to revise and when to measure again. |

## Agent decision points (required for the final defense)

For each agent: the file and function where the model chooses its next tool after an observation, plus a link to a real run trace.

| Agent | Decision point | Real (LIVE) trace |
|---|---|---|
| Opportunity Scout | `aiapply/scout/agent.py::run_scout` (`# >>> MODEL DECISION`) | [`evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json`](evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json): steps 1–5 |
| Application Preparer | `aiapply/preparer/agent.py::run_preparer` (`# >>> MODEL DECISION`) | [`evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/trace.json`](evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/trace.json): timeline events 13–30, with the refusal → `read_posting` → re-queue at events 25–30. The page revision is SCRIPTED only (`evidence/preparer/SCRIPTED-overlong-revision/`). |
| Handoff (Scout → Preparer) | `aiapply/workflow.py::run_workflow` | Same LIVE trace, events 9–12. The return path is SCRIPTED only (`evidence/workflow/SCRIPTED-fresh-return-path-…`). |
| Judge (enrichment, not an agent) and Preparer revision | `aiapply/judge.py::review_pair` via the Preparer's `request_review`; the revision choice is in `run_preparer` | [`evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/trace.json`](evidence/workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c/trace.json): events 9–12 (finding → `save_resume_draft`), 18–19 (recheck CLEAR), 21–26 (queue). SCRIPTED counterpart: `evidence/workflow/SCRIPTED-m2-planted-claim-0388-…/`. |

**Grading requirement for the future UI:** a public, zero-paid-call replay where the grader clicks any decision and sees the agent, the preceding observation, the tools available, the selected tool and arguments, the result, and the next action or stop. Model decisions, seeded inputs, scripted choices, renderer measurements, and workflow events must be distinguishable, and document versions must be linked. `docs/replay_ui_requirements.md` lists which fields the current trace supports and which future traces must add.

## Deployment
A Docker image and a Fly.io example config are ready and were verified locally in Linux containers. Nothing is
hosted yet. See [docs/deployment.md](docs/deployment.md) for the install, secrets, backup/restore steps, verified host
prices and the shortest path to a hosted URL.

## Measured cost of the MVP demonstration (2026-11-29)
Summary: [evidence/workspace/LIVE-mvp-20261129/](evidence/workspace/LIVE-mvp-20261129/README.md).

| Work | Spend |
|---|---|
| Two answered-job rechecks | $0.030 |
| Two discovery sessions | $0.293 |
| One stopped preparation attempt | $0.088 |
| One queued application (preparation, Judge and comparison) | $0.063 |
| **Total** | **$0.474** |

Uncertain cost: $0.
