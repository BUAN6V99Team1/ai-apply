# AI Apply

A university final project with two agents. The **Opportunity Scout** investigates job postings and decides which deserve preparation. The **Application Preparer** drafts a tailored résumé and cover letter, has an independent LLM judge check each claim against the candidate's evidence, and queues the package for human review. The candidate decides whether to apply. The app never submits an application and never creates an employer account.

The public demo uses a synthetic candidate and saved runs. Live model calls are limited to authorized users. Budget: about $10 total, with a hard ceiling of **$0.50 per live run** covering both agents, the judge, and retries.

## Status: M4 workspace redesign (candidate-first workspace; local, in review)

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
- **M4 workspace redesign (this milestone, local, unpushed):** choose a profile → Find jobs → select one job → generate the résumé and cover letter → preview and download, with discovery and preparation split into two entry points. See [Candidate workspace](#candidate-workspace-m4-redesign). **No paid call was made.**
- **Not yet built (M4b):** faculty sign-in, server-enforced trial quotas, authorized live runs against real boards, persistent hosting, and browser-independent scheduling. The formal held-out judge evaluation is a separate milestone.

What was built in M0 and still works:

- **Synthetic candidate**: `data/candidate/synthetic_candidate.md`. A fictional operations analyst with separate Contact, Education, Work experience, Projects, and Skills sections.
- **Evidence loader**: `aiapply/evidence.py`. Produces 12 evidence records with unique IDs, a reproducible profile version, and contact fields kept out of model input.
- **Saved postings**: `data/jobs/*.md` (3 fictional postings) and a loader, `aiapply/postings.py`.
- **Expected outcomes**: `evals/expected_outcomes.json`. Written by hand before any model run and stored separately from runtime inputs.
- **Offline tests**: 207 in total (M0–M4 workspace). They need no API key and make no network calls.

## Candidate workspace (M4 redesign)

**Launch (Windows, from the repo root; no API key needed):**
```powershell
.venv\Scripts\python -m streamlit run streamlit_app.py --server.address 127.0.0.1
```
Then open http://127.0.0.1:8501. For the persistent local workspace as well, set `$env:AIAPPLY_LOCAL_WORKSPACE = "1"` before launching. On Linux, use `.venv/bin/python` and `export`.

**The main path (Workspace tab):** choose a candidate (Dana Whitcombe, Priya Raman, or Marcus Oyelaran; all fictional) or upload a profile → **Find jobs** → select exactly one recommended job → **Generate résumé and cover letter** → preview and download each PDF. An **Activity** panel at the bottom lists every recorded step in plain language ("Scout searched Brightwater Home Goods", "Renderer measured resume-v1: 2 page(s)", "Judge found no blocking problem…"); expand a step for the raw event. Generated packages are unapproved drafts; nothing is ever submitted.

**Two entry points, not one** (`aiapply/workspace.py`):
- `run_discovery`: the Scout in discovery mode (`recommend_posting`, `skip_posting`, `ask_candidate`, terminal `finish_search`) records one disposition per investigated posting and saves each recommendation as a selectable brief. Up to 10 results; fewer if fewer qualify. **It makes no Preparer or judge request, reserves nothing, and writes no documents.**
- `prepare_selected`: the Preparer starts from the selected posting's saved brief and the same profile version, with the usual reservation, judge review, rendering, and availability checks. Event numbers continue from the search, so one run reads in order. If the Preparer returns the job, the saved Scout session receives the reason and chooses again.
- `aiapply/workflow.py::run_workflow` is unchanged and still drives the regression tests and historical examples.

**Spending.** One `Allowance` of $0.50 covers one search and one package; discovery may use at most $0.25, so a package stays fundable. Each phase is recorded separately in `allowance.json` next to the search (a second button press never resets it) and in an append-only `spend` table. A search that would exhaust its share stops gracefully and keeps the results recorded so far.

**Reuse by default.** Before any paid work, `reuse_decision` checks the server-side history keyed by candidate, profile version, posting identity, and posting text (never by file name or browser session). A match reopens the saved package ("Opened saved application · $0 spent"). A refreshed search marks such jobs "Application already prepared" and never regenerates them. If the evidence or posting text changed, the older package is kept (`superseded_packages`) and a new version is made only on an explicit "Generate a new version". A preparation already running blocks a second one (in-process lock plus the database reservation).

**Purge run…** removes one completed run's generated files and its saved-application entry, after a confirmation that names the candidate and job and says what is kept. It makes no model call, refuses an active run or a stale version, never touches paths outside the workspace, and keeps the search, other candidates, job history (including "confirmed applied"), classroom evidence, and the spending record. Purging refunds nothing. Only "Generate again" starts a new run. Until faculty sign-in exists (M4b), purge is offered only in a visitor's own sample sandbox or the explicitly enabled local workspace.

**Clarification policy (revised):** at most one optional question **per candidate and posting** (previously one per workflow run). It appears inline with that job while the search continues; the job cannot be prepared until a later search recommends it, and the candidate's answer is remembered for that candidate and posting.

**Profiles.** `data/candidate/candidates.json` lists three synthetic profiles with different strengths, so the same posting can fit one and not another (Keystone's Green Belt role is skipped for Dana and recommended for Priya). "View profile" shows the evidence records the agents may use, with contact details kept apart. "Upload profile" accepts `.md`/`.txt`, offers a template and example, and gives actionable errors; unknown sections are refused, never silently dropped (`aiapply/candidates.py::validate_upload`). An uploaded profile stays in the visitor's session with a random `upload-…` ID; before a live use, the app says its career evidence will be sent to OpenAI. Job history, packages, and reservations are scoped by candidate; older databases migrate in place, with their rows assigned to Dana.

**Modes and what is real:**

| Mode | Model choices | Tools, renderer, judge validation, release checks | Storage | Cost |
|---|---|---|---|---|
| Sample (default; public) | SCRIPTED from written plans (`aiapply/samples.py`) | real code | a temp sandbox per browser session | $0 |
| Local workspace: scripted rehearsal (`AIAPPLY_LOCAL_WORKSPACE=1`) | SCRIPTED | real code | `runs/workspace/` (gitignored), persistent | $0 |
| Local workspace: live (`AIAPPLY_ALLOW_LIVE=1` and a key, plus a per-run confirmation) | LIVE model | real code | `runs/workspace/` | paid, capped |
| Example walkthroughs (explanation tabs) | as recorded (LIVE or SCRIPTED) | as recorded | tracked `evidence/`, read-only | $0 |

Sample mode has a prepared package only where a plan exists (Dana: Brightwater; Priya: Keystone; Marcus: Arden Lake). For any other combination the app says so instead of substituting another candidate's or job's package. **The live mode has not been run**; no paid call was made in this redesign.

**Explanation tabs for the professor** (they share the Workspace's candidate, posting, and run, or an example chosen under "Explain"):
- **Scout:** the job and its availability state ("Sample posting" for fictional postings; "Open when checked" only when both release-time checks passed; closed, unverified, and not-yet-checked are distinct), "Why this job?" (a requirement and the evidence record that meets it, plus the material gap), and one decision in three steps: what it had just learned, what it chose next, what happened. "Inspect this decision" shows the tools offered, the arguments, the recorded reason, the observation and result event numbers, and the loop function. Previous/Next steps through every decision; the handoff and any return are inspectable.
- **Preparer:** one decision near the top (preferring the one after judge feedback or an over-limit render), what it received from the Scout, draft versions with measured page counts, and the actual path it took.
- **Judge:** the architecture (two tool-selecting agents plus an independent LLM reviewer), what the reviewer received (posting, evidence version, exact résumé and letter versions with hashes), the verdict, the affected text, the source passage, the feedback, and a link to the Preparer's next decision and the recheck. No correction is borrowed from another run when the judge found nothing.
- **Evaluation:** "Checks on this run" (only recorded outcomes: references, page limits, exact-version review, release or hold, requests, spend) and "Project evaluation" (the four induced incidents, the INC-008 before/after table read from the tracked evidence, and the Samsara generic-200 vs posting-404 capture). Held-out judge accuracy and a deterministic baseline are marked **Not measured yet**. "Example walkthroughs" opens the M1b handoff, the M2 judge correction, and the scripted page-length and return cases; old links such as `?page=activity&run=m2-live&seq=12` still open the M2 event-12 decision.

**Verified:**
- Offline (`tests/test_workspace.py`, `tests/test_ui_replay.py`, plus the earlier suites): 207 tests, with `OPENAI_API_KEY` absent from the test process. They cover: Find jobs alone sends zero Preparer and judge requests; fewer than ten results and none; the result cap; inline questions; candidate isolation; double clicks (thread and database reservation); generate → reopen after a new store ("restart") and a refreshed search with zero requests → purge (zero requests, spend unchanged, stale purge refused) → exactly one new run; changed evidence keeps the older package; the shared allowance and graceful exhaustion; a Preparer return resuming the Scout; upload validation; legacy-database migration; and that browsing constructs no paid client and writes nothing outside the session sandbox.
- In a real browser (Playwright 1.65 with installed Chrome against http://127.0.0.1:8501, visible controls only; one-off tooling outside the repo; 53/53 checks), on desktop and a Pixel 5 touch profile:
  - first visit, viewing a profile, an invalid upload (actionable message) and a valid one (parsed for inspection);
  - switching profiles, including after a selection;
  - search, answering the inline question, selecting a job, and a double-click on Generate (one run);
  - both text previews and both PDF downloads (valid PDFs, 2 and 1 pages);
  - the Activity panel, and the Workspace → Scout → Preparer → Judge → Evaluation journey with the same candidate, posting, and run on every tab;
  - reopening at $0 from a refreshed search, purging, and "Generate again";
  - the pinned M2 #12 replay, with the Judge → Preparer link;
  - and, in the local workspace, a second browser session reopening a saved application at $0.

**Known limits:** the PDF preview is extracted text per page (download for the layout). The first load after the server starts takes a few seconds. Linux is still unverified. Uploaded profiles cannot be searched in sample mode (no scripted plan exists for them).

## Setup and tests (Linux)

Requires Python 3.10 or newer. `requirements.txt` pins three packages:
- `openai==3.51.0`. The offline tests build scripted responses from the SDK's own `Response` types, so the SDK is needed even offline.
- `reportlab==5.1.0`, a pure-Python PDF renderer that needs no system packages.
- `pypdf==7.1.0`, which measures page counts.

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
