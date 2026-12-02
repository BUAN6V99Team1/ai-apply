# AI Apply

AI Apply is a multi-agent job-application assistant. Starting from a candidate's résumé, an **Opportunity Scout**
agent searches real employer job boards and decides which openings are worth pursuing, and why. When the candidate
picks one, an **Application Preparer** agent plans which evidence to use, writes a tailored résumé and cover letter,
and revises them until an independent **factual Judge** confirms that every claim is supported. A separate
**comparison reviewer** then sets the result against a rule-based version without knowing which is which. The
candidate reviews both, chooses, and applies on the employer's site. The app never submits an application.

**Hosted app:** https://web-production-2f9d267c.up.railway.app (assigned accounts only; there is no public
sign-up).

## How a candidate uses it

1. **Sign in and choose a candidate.** Upload a résumé (PDF or Markdown), or use one of the bundled fictional
   demonstration candidates (Samwise Gamgee, Dana Whitcombe, Priya Raman, Renata Okafor, Marcus Oyelaran).
2. **Find jobs.** The Scout works through postings from 49 verified Greenhouse and Lever employer boards and fills a
   list of up to ten opportunities. Each is labelled *strong*, *reasonable* or *stretch*, with the reason, the
   evidence behind it and any apparent gaps.
3. **Answer questions.** When a posting has a condition only the candidate can settle (travel, work authorization,
   clearance), a question is asked in the posting's own words. The answer is saved to Memory and moves the job
   forward.
4. **Prepare an application.** The Preparer runs in the background, so the candidate can keep using the app.
5. **Review.** Each application shows the evidence plan, every draft version, the Judge's reviews and the blinded
   comparison. The reviewed résumé and cover letter download as PDFs, alongside the rule-based version.
6. **Decide and apply.** The candidate chooses which version to use and submits it on the employer's site.

## The agents and what they decide

| Agent | Model | What it decides |
|---|---|---|
| **Opportunity Scout** | `gpt-5.6-luna` | Which postings to recommend, skip or ask about; the fit label (strong / reasonable / stretch); the reason and the cited profile records; the gaps to disclose; when to look up more evidence, read a posting in full, request the next batch or finish the search. It decides several postings per request. |
| **Application Preparer** | `gpt-5.4-mini` | Its next tool at every step: read the posting, look up evidence, record an evidence plan per document, write and revise drafts, render and inspect pages, request a review, save the reviewed pair, return the job to the Scout, or ask the candidate one question. It also decides what to include, how to phrase it, and how to respond to each finding and page count. |
| **Factual Judge** | `gpt-5.4-mini` | Whether each passage of the exact documents is supported by the cited records. It marks every passage as supported, as making no factual claim, or as a finding with quoted evidence. It reviews; it never edits. Findings must be addressed before the documents can be saved. |
| **Comparison reviewer** | `gpt-5.4-mini` | Which version of each document reads better for this job, the AI Apply version or the rule-based one. It works from documents labelled A and B in a random order, and gives reasons, quoted examples and any factual concerns. This is a preference, separate from the Judge's factual approval. |

Every model request runs with low reasoning effort. Every request's cost is reserved against the spending limits
before it is sent.

### The tools the agents choose from

- **Scout:** `next_prospects` (the next ranked postings, as compact views), `record_decisions` (recommend, skip or
  ask, for several postings at once), `get_candidate_evidence`, `read_posting`, `finish_search`.
- **Preparer:** `read_posting`, `get_candidate_evidence`, `record_evidence_plan`, `save_resume_draft`,
  `save_cover_letter_draft`, `get_draft`, `render_draft`, `inspect_render`, `request_review`, `queue_for_review`,
  `return_to_scout`, `request_clarification`.

Tools return facts. The model chooses what to do next.

## Feedback loops

1. **Question → answer → decision.** The Scout's open condition becomes a question. The candidate's answer is
   saved with its question and scope. A plain "yes" confirms the requirement directly; anything needing
   interpretation sends the job back to the Scout for a recheck that cites the answer.
2. **Judge findings → Preparer revision → Judge review.** The Preparer receives each finding with its quoted
   evidence. It decides how to revise: remove, reword or support the claim. It then requests a fresh review of the
   new exact versions, with up to three Judge reviews per attempt. A malformed review is never passed on as findings;
   the Judge is asked for a corrected one instead.
3. **Measured pages → Preparer revision.** The renderer reports the real page count and layout problems (résumé 1–2
   pages, letter 1 page). The Preparer chooses what to shorten or reorganize and renders again.
4. **Decision checks → Scout correction.** When a Scout decision cites a record that does not exist or leaves a
   condition unasked, the Scout receives the specific problem and decides again.
5. **Preparer → Scout handoff.** When preparation uncovers a real eligibility problem, the Preparer can return the
   job to the Scout with its reason.

## Architecture

![AI Apply architecture overview](data/architecture/overview.svg)

Blue: a model decides. Grey: supporting software. Green: stored data. Yellow: the candidate. The coloured, numbered
arrows are feedback loops 1–3 above.

### Finding jobs

![The discovery loop](data/architecture/discovery.svg)

### Preparing an application

![The preparation loop](data/architecture/preparation.svg)

The diagrams are editable Graphviz sources (`data/architecture/*.dot`). To regenerate an image, run
`dot -Tsvg data/architecture/overview.dot -o data/architecture/overview.svg`. The same images appear on the app's
**Architecture and Deployment** page.

### Supporting components

- **Profile import:** reads text from PDF (pypdf) or Markdown and builds a structured profile of roles, education,
  projects, skills and certifications, with stable record IDs. Contact details are kept apart and never used as
  evidence.
- **Job boards and ranking:**
  - downloads and caches the public Greenhouse and Lever boards;
  - keeps U.S. postings;
  - ranks them with occupation and title rules plus BM25 text matching of each posting's requirement and duty lines
    against the whole profile;
  - offers the best-ranked postings to the Scout, varied across occupations, and finds travel and legal conditions
    in their required lines.
- **PDF renderer:** ReportLab renders each draft, and pypdf measures the real page count.
- **Rule-based version:** a résumé and letter assembled by fixed scoring from the candidate's own lines, built from
  the same job, profile and answers. It serves as the baseline in the comparison.
- **Release check:** a draft pair is saved only with a clear Judge review bound to the exact versions and in-limit
  renders. Posting availability is checked and shown as a warning.
- **Spending protection:** each model request's worst-case cost is reserved against the limits before sending, and
  the actual charge is recorded afterwards. The limits are $0.25 per search, $0.50 for a search plus one
  application, $0.25 for each further application, plus an account allowance and an application-wide allowance.
- **Background preparation:** a worker with saved progress and a heartbeat. Navigation, refreshes and closed tabs do
  not stop it, and an interrupted attempt is detected and can be recovered.

## Memory and history

- **The uploaded profile never changes.** Saved answers are kept separately, each with its full question, the job it
  came from and its scope.
- **How an answer can be used:**
  - **Requirement confirmed by the answer:** it can move a job into Matches.
  - **Cited:** named in an agent's decision or in a prepared document.
  - **Shared:** included in an agent's input as background.

  Memory shows which of these happened for each answer.
- **Snapshots:** each preparation works from a fixed snapshot of the relevant answers, recorded with the saved
  application.
- **Changing or deleting an answer:** affects future runs only.
- **History:** every run's decisions, draft versions, renders, reviews, comparisons and outcomes. Corrections are
  added alongside, never edited in.
- **Jobs and candidates:** dismissed jobs stay out of later searches until restored. Clearing, resetting and
  deleting candidates are available per profile, and spending records are always kept.
- **Accounts:** each account has its own candidates, history, memory, documents and allowance.

## Where the agents decide

| Agent | Decision point | Recorded runs |
|---|---|---|
| Opportunity Scout | `aiapply/scout/agent.py::run_scout` (`# >>> MODEL DECISION`) | [evidence/scout](evidence/scout/README.md), [evidence/workspace](evidence/workspace/README.md) |
| Application Preparer | `aiapply/preparer/agent.py::run_preparer` (`# >>> MODEL DECISION`) | [evidence/workflow](evidence/workflow/README.md), [evidence/workspace](evidence/workspace/README.md) |
| Scout → Preparer handoff | `aiapply/workflow.py::run_workflow`; in the app, `aiapply/live.py::Workspace.start_preparation` | [evidence/workflow](evidence/workflow/README.md) |
| Factual Judge | `aiapply/judge.py::review_pair`, reached only through the Preparer's `request_review` | [evidence/workflow](evidence/workflow/README.md) |
| Comparison reviewer | `aiapply/comparison.py` | [evidence/workspace](evidence/workspace/README.md) |

In the app, the **Scout**, **Preparer** and **Judge** pages replay each recorded run step by step. Each step shows
what the agent saw, the options it had, what it chose and what happened next, and model choices are labelled
separately from automatic steps.

## Evaluation

- **Automated tests:** 792 distinct tests, grouped by purpose:
  - profile parsing;
  - retrieval and fit;
  - questions and memory;
  - evidence selection;
  - drafting and rendering;
  - factual review and comparison;
  - the job lifecycle;
  - background work;
  - spending limits;
  - accounts and isolation;
  - pages;
  - deployment.

  They run offline with scripted model responses and the real tools, database, renderer and ledger.
- **User testing:** fresh-start journeys with the demonstration candidates and an uploaded résumé. Every problem
  found was fixed and retested. Each is described on the app's **Evaluation** page as: what was tested → what went
  wrong → what changed → what verification showed.
- **Browser checks:** Chrome at desktop and phone widths, on isolated copies of the data.
- **Container checks:** the Linux image was checked with a root-owned volume, account isolation, background
  preparation through navigation, reload and restart, and backup and restore.
- **Real-model acceptance runs:** in an isolated test account, plus a live acceptance test on the hosted app.
- **Choosing the Scout's model:** three models ran the same workflow on the same frozen postings and profiles.
  `gpt-5.6-luna` matched every labelled decision, a holdout set included, at about a quarter of `gpt-5.4-mini`'s
  cost.
- **Incident log:** `docs/incident_log.md` records 22 incidents, 18 found in use and 4 induced on purpose to test
  the safeguards.

### Making searches affordable

| Design | Requests | Cost | Result |
|---|---|---|---|
| Every requirement proven with quotes before a job appears; one model round-trip per posting | 31 | $0.213 | 5 matches |
| Ranked retrieval, several postings decided per request, detailed checks moved to preparation, `gpt-5.6-luna` | 4 | $0.006 | 10 matches |

### Measured costs on the hosted app (live acceptance test)

| Work | Requests | Cost |
|---|---|---|
| One search (10 opportunities) | 6 | $0.009 |
| One preparation: evidence plan, drafts, renders, Judge review, saved application and comparison | 18 | $0.141 |
| **Total** | **24** | **$0.150** |

Browsing, downloading, answering questions and deleting make no model request.

## Technology

| Part | Implementation |
|---|---|
| Interface | Streamlit (Python) |
| Models | OpenAI Responses API through the official SDK |
| Résumé text | pypdf and a rule-based importer |
| Documents | ReportLab (PDF), pypdf (page measurement) |
| Storage | SQLite: one application database (accounts, sessions, settings, spending) and one database plus run folders per account |
| Sign-in | Argon2id password hashes (argon2-cffi); server-side session tokens stored only as hashes |
| Background work | A worker thread with progress and a heartbeat saved in the database |
| Job boards | Greenhouse and Lever public job-board APIs (read-only) |
| Hosting | Docker image on Railway, with one persistent volume |

## Run it locally

Requires Python 3.13 (or 3.10+).

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt        # Linux/macOS: .venv/bin/python
copy .env.example .env                                         # then add OPENAI_API_KEY to .env (never committed)
.venv\Scripts\python -m aiapply.admin add-user USERNAME --name "Display Name" --admin   # asks for the password
.venv\Scripts\python -m aiapply.admin paid on                  # paid model calls are off by default
.venv\Scripts\python -m streamlit run streamlit_app.py         # http://localhost:8501
```

Run the tests (offline; no API key or network needed):

```
.venv\Scripts\python -m unittest discover -s tests -t . -v
```

Useful administrator commands:
- `aiapply.admin list` lists the accounts.
- `aiapply.admin allowance USERNAME 5` sets an account's allowance.
- `aiapply.admin global-allowance 10` sets the application-wide allowance.
- `aiapply.admin paid on|off|status` switches paid calls.
- `aiapply.admin spend` reports spending.

## Deployment

The app runs as a Docker image (`Dockerfile`) on Railway (`railway.json`), with a persistent volume at `/data` for
the databases and documents.

- **Model key:** the host's variables hold `OPENAI_API_KEY`. It is never in Git or the image, and never sent to the
  browser.
- **Start-up:** the container hands the volume to an unprivileged user and runs the app as that user.
- **Maintenance:** account and backup commands go through `deploy/as-app.sh`.
- **Accounts:** the hosted installation has exactly two, the owner and one shared grader account, each with its own
  data and allowance. Several people can be signed in to the same account at once.
- **Backups:** `deploy/backup.py` takes a consistent backup and restores it into an empty volume.

Full procedure, host comparison and operations: [docs/deployment.md](docs/deployment.md).

## Repository layout

| Path | Contents |
|---|---|
| `streamlit_app.py` | The app: Jobs, Scout, Preparer, Judge, History & Memory, Evaluation, Architecture and Deployment |
| `aiapply/scout/` | The Scout loop, tools, discovery instructions and support checks |
| `aiapply/preparer/` | The Preparer loop, tools and PDF renderer |
| `aiapply/judge.py`, `aiapply/comparison.py`, `aiapply/baseline.py` | The factual Judge, the blinded comparison and the rule-based version |
| `aiapply/live.py`, `aiapply/accountspace.py`, `aiapply/ledger.py`, `aiapply/tasks.py` | The account workspace service, per-account storage, spending ledger and background preparation |
| `aiapply/sources/` | Job-board adapters, caching, ranking and retrieval |
| `aiapply/memory.py`, `aiapply/story.py` | Saved answers, and the plain-language explanations built from recorded events |
| `data/` | Demonstration candidates, employer catalog, architecture diagrams, test inventory |
| `evidence/` | Curated recorded runs, with provenance |
| `docs/` | Deployment guide, incident log, review reports, evaluation evidence |
| `tests/` | The offline test suite |

## Credits

AI Apply builds on the mini-project [kzarkamanaya/resume-agent-demo](https://github.com/kzarkamanaya/resume-agent-demo)
(commit `d74eb84322effd8c71e3ae69a18f2b6a6a456f3d`). Code was adapted, not copied wholesale:

| Mini-project | Use in AI Apply |
|---|---|
| `retrieval.py` (section and record splitting, contact header) | Adapted into `aiapply/evidence.py`, with strict sections, a content-hash profile version, versioned references and a contact guard |
| `resume_profile.md` | Format reference only; all demonstration content is new and fictional |
| `decision.py`: `validate_decision` | Its idea, that cited IDs must exist, grew into the Judge, which checks that the cited text supports each claim |
| `document.py` (page count with pypdf) | Kept the measured page count. ReportLab replaced python-docx and LibreOffice, and rendering became a tool the Preparer chooses to call |
| `pipeline.py` (fixed formatting loop) | Replaced: the Preparer sees the measured pages and decides how to revise |
