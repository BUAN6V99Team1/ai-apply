# CLAUDE.md: session handoff for AI Apply

## Current state
- **M0** is published as `6a8c90d` on `origin/main` (private repo `kzarkamanaya/ai-apply`).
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
- **Test command:** `pip install -r requirements.txt`, then `python -m unittest discover -s tests -t . -v` from the repo root (use `.venv/Scripts/python` on Windows or `.venv/bin/python` on Linux). Expect 122 tests, OK.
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
- **Evaluation status:** the release controls worked on one live example. Judge accuracy on the 8 dev cases and on fresh held-out cases is **unmeasured**. Induced incidents: 2 of the 4 required (INC-004, INC-005).
- **Next milestone: M3,** the public zero-paid-call replay UI. It is not started; do not start it until the user has reviewed the M2 close-out.
- **Scout screening policy (implemented in M2, separate policy commit):**
  - The candidate corpus is treated as generally comprehensive. An undocumented **mandatory** credential normally leads to `record_rejection` with the reason "required credential not established in the profile".
  - A missing **preferred** credential alone does not disqualify a posting.
  - `request_clarification` is only for genuinely ambiguous evidence that would materially change the outcome. **At most one per workflow run, enforced in code** by `ClarificationLedger` in `aiapply/agentcore.py`, shared by both agents.
  - The policy is guidance in the Scout's instructions; fit judgment stays with the model.
  - `jp-2026-0317` was re-labelled from `clarify` to `skip` as a documented policy revision in `evals/expected_outcomes.json`. The M1a LIVE trace is unchanged, as a historical example of the earlier policy.
  - New fixtures: `jp-2026-0451` (Tableau certification required, Tableau training documented: ambiguous → `clarify`, `skip` also acceptable) and `jp-2026-0463` (Green Belt only preferred → `prepare`). Scenarios: `policy-required-undocumented`, `policy-preferred-undocumented`, `policy-ambiguous-training`.
  - Tests: `tests/test_scout_policy.py` (SCRIPTED mechanics only). No live model has run under this policy yet.
- **Future UI grading requirement:** a public, zero-paid-call replay of saved traces. Clicking a decision shows the agent, the preceding observation, the tools available, the selected tool and arguments, the result, and the next action or stop. It must distinguish model decisions, seeded inputs, scripted choices, renderer measurements, and workflow events, and link exact document versions. `docs/replay_ui_requirements.md` lists the supported fields and the fields future traces must add: per-turn input items, offered tools and schema hash, per-event mode, session, timestamp, response ID, and artifact paths.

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
