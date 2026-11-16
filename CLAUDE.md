# CLAUDE.md: session handoff for AI Apply

## Current state
- **M0** is published as `6a8c90d` on `origin/main` (private repo `kzarkamanaya/ai-apply`).
- **M1a, the Scout loop, is complete and pushed.** It has the implementation commit `eb9bd5c` and an evidence/docs commit on top of it.
- **Scout decision point:** `aiapply/scout/agent.py::run_scout`, at `# >>> MODEL DECISION`.
- **Live evidence:** `evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json` (provenance is in `evidence/scout/README.md`). It is a single user-run live smoke test with `gpt-5.4-mini`: 5 requests, $0.009108 known spend, $0 uncertain.
  - After a SEEDED observation showing that Brightwater's only posting was already reviewed, the model chose `list_employers`, then `search_postings("Keystone Ridge Foods")`, `read_posting("jp-2026-0317")`, and `get_candidate_evidence([])`.
  - It then chose `request_clarification` with "Do you hold a Lean Six Sigma Green Belt certification?" and marked the credential `not_established` with no refs. This matches the expected `clarify`, and it is a success, not an incident.
  - **Do not rerun this scenario live.** The CLI guard only checks the local, gitignored `runs/scout/live/`.
- **Still scripted only:** the strong-fit handoff brief, rejection, refusal of an unsupported credential claim, and every non-clarification stop path.
- **Test command:** `pip install -r requirements.txt`, then `python -m unittest discover -s tests -t . -v` from the repo root (use `.venv/Scripts/python` on Windows or `.venv/bin/python` on Linux). Expect 57 tests, OK.
- **Traces:** `runs/` holds routine output and is gitignored. Curated traces are copied into `evidence/`, byte-identical, with provenance and redaction notes.
- **Small follow-ups for later:** store `response.model` and `cached_tokens` in the trace (format v1 lacks both), and make the rerun guard also check `evidence/scout/`.
- **Next milestone: M1b.** The Application Preparer consumes the Scout's opportunity brief, followed by the first full two-agent run. Do not start it until the user has reviewed M1a.

## Working rules
- Each milestone ends in **one verified local Git commit and a report back to the user**, then stops for review. Do not push or deploy unless asked.
- **Budget:** about $10 total; hard ceiling **$0.50 per live run** (both agents, judge, retries). Code must enforce it, not the prompt. Offline tests never call a model or need an API key.
  - `aiapply/scout/budget.py` does a preflight upper-bound check, disables SDK retries, and stops on uncertain cost.
  - Prices are verified per model, with the source URL and date recorded in the file. Re-verify them before adding a model.
  - Single live Scout smoke runs are capped at $0.10.
- Tools return facts. The model chooses actions. Never add a helper that decides qualification, and never prescribe a tool sequence in the prompt.
- SCRIPTED traces are not evidence of a model decision. Only LIVE traces count. Tracked evidence lives in `evidence/scout/`.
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
- `data/jobs/jp-2026-{0317,0342,0388}.md`: saved postings.
- `aiapply/scout/`: `agent.py` (the loop and instructions), `tools.py` (fact tools and terminal contracts), `budget.py`, `provider.py` (OpenAI provider and `ScriptedProvider`), `__main__.py` (CLI).
- `data/scout/scenarios/`: `duplicate-history.json` (seeded observation) and `fresh.json`.
- `tests/test_scout.py` and `tests/scout_scripts/*.json`: offline scripted runs.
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
