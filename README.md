# AI Apply

A university final project with two agents. The **Opportunity Scout** investigates job postings and decides which deserve preparation. The **Application Preparer** drafts a tailored résumé and cover letter, has an independent LLM judge check each claim against the candidate's evidence, and queues the package for human review. The candidate decides whether to apply. The app never submits an application and never creates an employer account.

The public demo uses a synthetic candidate and saved runs. Live model calls are limited to authorized users. Budget: about $10 total, with a hard ceiling of **$0.50 per live run** covering both agents, the judge, and retries.

## Status: milestone M1a complete (Scout loop, one live run)

M1a adds the Opportunity Scout's model-driven loop over saved postings (see [Opportunity Scout](#opportunity-scout-m1a)). It is verified offline with scripted responses and by **one successful live run** (`gpt-5.4-mini`, 5 requests, $0.009108). That run is tracked at `evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json`. Not yet built: the Preparer, the judge, rendering, the UI, and live job-board connectors.

What was built in M0 and still works:

- **Synthetic candidate**: `data/candidate/synthetic_candidate.md`. A fictional operations analyst with separate Contact, Education, Work experience, Projects, and Skills sections.
- **Evidence loader**: `aiapply/evidence.py`. Produces 12 evidence records with unique IDs, a reproducible profile version, and contact fields kept out of model input.
- **Saved postings**: `data/jobs/*.md` (3 fictional postings) and a loader, `aiapply/postings.py`.
- **Expected outcomes**: `evals/expected_outcomes.json`. Written by hand before any model run and stored separately from runtime inputs.
- **Offline tests**: 57 in total (M0 and M1a). They need no API key and make no network calls.

## Setup and tests (Linux)

Requires Python 3.10 or newer. `requirements.txt` pins `openai==3.51.0`. The offline tests build scripted responses from the SDK's own `Response` types, so the SDK is needed even offline.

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

IDs and file names carry no label. Posting frontmatter is a closed set of runtime fields, so a label key fails to load. `aiapply/postings.py` never reads `evals/`, and a test spies on file reads to enforce this. Expected outcomes are read only through `aiapply/expectations.py`. They use the actions `prepare`, `skip`, and `clarify` and the requirement statuses `met`, `not_established`, and `contradicted`. The distinction between `not_established` ("the evidence is silent") and `contradicted` is what the unresolved-credential case tests. The expectations pin the profile version, so editing the profile fails a test until a person re-reviews them.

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

**Recording limits of trace v1:**
- `model` stores the requested model name, not the API's echoed `response.model`.
- Cached input tokens are not stored. The costs of steps 3–5 imply roughly 1,152, 1,152, and 1,664 cached tokens.
- The live-rerun guard only checks the local `runs/scout/live/`, so a fresh clone does not see this trace.

## Incident log

`docs/incident_log.md`. It contains two genuine discovered incidents: INC-001 (M0) and INC-002 (the M1a label revision). The four induced entries the course requires come in later milestones.

## Reuse from the mini-project

Source: [kzarkamanaya/resume-agent-demo](https://github.com/kzarkamanaya/resume-agent-demo) at commit `d74eb84322effd8c71e3ae69a18f2b6a6a456f3d`. That project and its author's work are credited here. Code was adapted rather than copied wholesale. No career history, UI, or other files were copied.

| Mini-project | What AI Apply M0 did with it |
|---|---|
| `retrieval.py`: `split_frontmatter`, `split_top_level_sections`, `parse_contact_header`, `split_record_chunks`, `split_skill_chunks` | **Adapted** into `aiapply/evidence.py`. Kept: heading-based splitting, a separate contact section, and per-section positional ID prefixes. Changed: unknown, duplicate, or stray sections now raise (the old `dict` silently overwrote a repeated section and dropped unknown ones). Added a content-hash profile version, version-scoped references, and a contact-leak guard. Dropped TF-IDF (scikit-learn) for M0. |
| `resume_profile.md` | Used **as a format reference only**. Its frontmatter repeated contact data (`candidate_name`, `address`); the new profile keeps contact only under `## Contact`. All content is new and fictional. |
| `decision.py`: `validate_decision` | **Not reused yet.** Its useful idea, that every cited ID must be one actually offered and selected, is an *existence* check. Its docstring states that it cannot confirm that a record's text supports a claim. That gap is why the judge exists. |
| `document.py`: LibreOffice → PDF → `pypdf` page count | **Planned reuse in the Preparer milestone** as a render-and-measure *tool*. Not installed at M0. |
| `pipeline.py`: Python loops over `FORMATTING_PRESETS` until the page count fits | **Deliberately not reused.** This is the behavior the professor flagged. In AI Apply the model sees the measured page count and chooses how to revise and when to measure again. |

## Agent decision points (required for the final defense)

For each agent: the file and function where the model chooses its next tool after an observation, plus a link to a real run trace.

| Agent | Decision point | Real (LIVE) trace |
|---|---|---|
| Opportunity Scout | `aiapply/scout/agent.py::run_scout` (`# >>> MODEL DECISION`) | [`evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json`](evidence/scout/LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json): steps 1–5 |
| Application Preparer | Not built | None |
