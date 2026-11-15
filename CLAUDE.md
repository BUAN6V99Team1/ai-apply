# CLAUDE.md: session handoff for AI Apply

## Current state
- **Verified milestone: M0** (evidence, saved postings, expected outcomes, offline tests). It is the latest local commit and has not been pushed.
- **Test command:** `python -m unittest discover -s tests -t . -v` (from the repo root; use `.venv/Scripts/python` on Windows or `.venv/bin/python` on Linux). Expect 33 tests, OK.
- **Next task: M1, the Scout decision loop.** Do not start it until the user has reviewed M0.

## Working rules
- Each milestone ends in **one verified local Git commit and a report back to the user**, then stops for review. Do not push or deploy unless asked.
- **Budget:** about $10 total; hard ceiling **$0.50 per live run** (both agents, judge, retries). Code must enforce it, not the prompt. Offline tests never call a model or need an API key.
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
- `docs/incident_log.md`, `README.md` (reuse credit for the mini-project).

## Future acceptance cases (design requirements; not implemented in M0)
- **Scout:** a search returns only previously reviewed postings. The model sees that observation and selects its next tool (for example, searching a different configured employer). A real trace must show the observation and the model-selected action.
- **Preparer:** rendering reports a three-page résumé. The model sees the count, chooses what lower-value material to shorten or remove for this job, saves a new version, and requests another render. Preserve both document versions and their measured page counts. A one- or two-page résumé meets the limit; the cover letter limit is one page. Python must not loop over formatting presets on its own (the mini-project's flaw).
- **Judge:** a draft says the candidate led a project, but the cited record only shows a contribution (`proj-01`). The independent judge identifies the affected text and evidence; the Preparer receives the finding and chooses how to proceed. Code enforces the budget and release conditions.
- **Handoff:** if preparation uncovers a material eligibility gap, the Preparer can return the job to the Scout with a reason. Capture a genuine return handoff in a later run.
- **Defense:** for each agent, the final README must name the actual file and function where the model chooses its next tool after an observation and link a real run trace showing that choice.

## Contributions (accurate record)
- **User:** project concept, agent design, professor requirements, the M0 specification and acceptance cases, and the original mini-project (`kzarkamanaya/resume-agent-demo`). The user reviews each milestone.
- **Claude Code (Opus 5.5), M0 session 2026-11-15:** reviewed the mini-project, wrote the synthetic candidate, postings, and expected outcomes, adapted the loader from the mini-project's `retrieval.py`, and wrote the tests, README, incident log, and this file. All of this awaits user review.
