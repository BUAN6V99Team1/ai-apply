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
3. **Answer questions (human in the loop).** When a posting has a condition only the candidate can settle (travel,
   work authorization, clearance), the question is asked in the posting's own words. The answer is saved to
   [Memory](#enrichment-3-memory) and moves the job forward.
4. **Choose a job and prepare it (human in the loop).** The candidate picks which opportunity to pursue. The Preparer
   then runs in the background, so the candidate can keep using the app.
5. **Review.** Each application shows the evidence plan, every draft version, the Judge's reviews and the blinded
   comparison. The reviewed résumé and cover letter download as PDFs, alongside the rule-based version.
6. **Decide and apply (human in the loop).** The candidate chooses which version to use and submits it on the
   employer's site.

## The agents and what they decide

| Agent | Model | What it decides |
|---|---|---|
| **Opportunity Scout** | `gpt-5.6-luna` | Which postings to recommend, skip or ask about; the fit label (strong / reasonable / stretch); the reason and the cited profile records; the gaps to disclose; when to look up more evidence, read a posting in full, request the next batch or finish the search. It decides several postings per request. |
| **Application Preparer** | `gpt-5.4-mini` | Its next tool at every step: read the posting, look up evidence, record an evidence plan per document, write and revise drafts, render and inspect pages, request a review, save the reviewed pair, or return the job to the Scout. It also decides what to include, how to phrase it, and how to respond to each finding and page count. |

Every model request runs with low reasoning effort. Every request's cost is reserved against the spending limits
before it is sent.

### Why two agents

The Scout and the Preparer have different goals and different decision loops.

| | Scout | Preparer |
|---|---|---|
| **Goal** | Find opportunities worth considering | Create an application for one selected job |
| **Scope** | Many postings, assessed in batches | One job, examined in detail |
| **Decisions** | Recommend, skip, ask, investigate or keep searching | Select evidence, draft, render, request review and revise |
| **Output** | A shortlist with reasons and gaps | A reviewed résumé and cover letter |
| **Model** | `gpt-5.6-luna`, chosen in a side-by-side comparison for low-cost broad screening | `gpt-5.4-mini`, kept for detailed writing and revisions |

**Shared tools, different purposes.** Both agents use `read_posting` and `get_candidate_evidence`, because both need
the same underlying facts. The Scout reads the evidence to judge plausible fit. The Preparer reads it to
substantiate specific claims in the documents.

**The separation follows the workflow.** Discovery finishes, the candidate chooses a job (human in the loop), and
preparation starts independently. The Scout's model and batching could therefore change without touching document
preparation, which is exactly how the cost of searching was reduced.

**Two models, lower cost.** Because the agents are separate, each runs on the model that suits its job. The Scout
makes many quick decisions across batches of postings, so it uses `gpt-5.6-luna`. In a side-by-side test that model
matched every labelled decision at about a quarter of `gpt-5.4-mini`'s cost. The Preparer keeps `gpt-5.4-mini` for
detailed writing and revision of one application. On the hosted app, a full search for ten opportunities cost
$0.009, while one complete application cost $0.141. Broad screening stays cheap, and the spending goes where the
writing happens.

**Separate contexts keep each judgement independent.**
- **Scout and Preparer:** the Scout's long working context, with many postings and many decisions, is never carried
  into preparation. The Preparer starts fresh, with only the selected posting and the Scout's short brief. It
  re-examines the candidate's full profile itself, so it supports each claim from the evidence rather than trusting
  the Scout's estimate.
- **Judge:** it sees neither agent's reasoning, only the exact documents, the posting and the evidence. A claim
  therefore stands or falls on the evidence, not on how persuasively it was argued.
- **Comparison reviewer:** it does not know which version came from AI Apply.
- **Rule-based version:** it never sees the Preparer's work.

These separations prevent one step from anchoring the next. They let each check catch errors the others missed, and
they keep every request's context small, which also keeps costs down.

**Could one agent do both?** Yes; separate agents are not technically required. Specialization gives each agent a
focused objective, the tools it needs, a suitable model and its own budget, and lets each be tested independently.

### The tools the agents choose from

- **Scout:** `next_prospects` (the next ranked postings, as compact views), `record_decisions` (recommend, skip or
  ask, for several postings at once), `get_candidate_evidence`, `read_posting`, `finish_search`.
- **Preparer:** `read_posting`, `get_candidate_evidence`, `record_evidence_plan`, `save_resume_draft`,
  `save_cover_letter_draft`, `get_draft`, `render_draft`, `inspect_render`, `request_review`, `queue_for_review`,
  `return_to_scout`, `request_clarification`.

Tools return facts. The model chooses what to do next.

## Enrichments

Three enrichments surround the two agents: an independent Judge, a human in the loop, and Memory.

### Enrichment 1: Judge

**Factual Judge** (`gpt-5.4-mini`):

- It decides whether each passage of the exact résumé and cover letter is supported by the candidate's records.
- Every passage is marked as supported, as making no factual claim, or as a finding with the evidence quoted.
- It is a separate model request with its own instructions. It receives the posting, the evidence records, the
  saved-answer snapshot, today's date and the exact documents.
- It reviews and never edits; the Preparer decides how to respond to each finding.
- A pair can be saved only with a clear review of those exact versions. Any edit needs a new review.
- A review whose references or quotes do not check out is not used as findings. The Judge is asked for a corrected
  one, with up to three Judge requests per preparation attempt.

**Comparison reviewer** (`gpt-5.4-mini`), part of the judging enrichment:

- After an application is saved, it compares the AI Apply version with the rule-based version for each document.
- The two versions are shown as A and B in a random order, so it does not know which is which.
- It returns a preferred version for each document, with reasons, quoted examples from each side and any factual
  concerns.
- Software checks that every quoted example really comes from the side it is attributed to.
- Its verdict is a preference about quality and relevance, separate from the Judge's factual approval. It never
  changes the application.

### Enrichment 2: Human in the loop

A person takes part at each point where the agents need information or a choice only the candidate can make:

- **Answering the Scout's questions.** When a posting has a condition only the candidate can settle, the Scout's
  decision becomes a question in the posting's own words. The answer is stored in
  [Memory](#enrichment-3-memory), and a plain "yes" moves the job into Matches. An answer needing interpretation goes
  back to the Scout, which rechecks the job and cites the answer. This is feedback loop 1.
- **Choosing which job to prepare.** The Scout recommends; the candidate decides which opportunity to pursue.
- **Curating the list and the memory.** The candidate can dismiss, restore and delete jobs, and edit or delete saved
  answers.

### Enrichment 3: Memory

Memory holds the candidate's answers to the agents' questions. It is kept apart from the uploaded profile, which
never changes.

- **What is stored:** for each answer, the full question, the answer, the job and requirement it came from, any limit
  the candidate adds (for example "up to 25% travel"), a version number and a status. The status is active,
  replaced, conflicting or superseded. Memory belongs to one candidate in one account.
- **When questions are asked:** at most two distinct questions per job. A skipped or pending question is never
  treated as a fact.
- **When it is used:**
  - **Scout:** saved answers are looked up during searches and rechecks, up to 12 active answers per lookup, with
    that job's own answers first. A plain "yes" to a condition found in a posting confirms the requirement directly.
    A recheck reads the answer and cites it in its decision.
  - **Preparer and Judge:** each application works from a fixed snapshot of the relevant answers, recorded with the
    saved application. An answer used in a document is cited with its question.
  - **Rule-based version:** an answer is used only when it is a clear, positive statement. Answers about travel or
    eligibility are never printed in a document.
- **How use is shown:** Memory labels each answer with what actually happened to it:
  - "Requirement confirmed by your answer" (the app's wording);
  - "Cited", in a decision or a document;
  - "Shared", meaning it was included in an agent's input;
  - "Saved and available".

  Each label links to the job or the documents concerned.
- **Editing:** changing an answer saves a new version, and a limit can be added. An answer can be confirmed again
  after the profile is updated, and a conflicting answer can be replaced by the newer one.
- **Clearing:**
  - delete a single answer, or use "Delete all memory" for a candidate;
  - "Reset this profile's activity" clears jobs, history and memory together;
  - "Delete candidate" removes the profile and everything attached to it.

  Each action asks for confirmation and is refused while work for that candidate is running.
- **Effect of a change:** changes apply to future runs. Saved applications keep the snapshot they used, and a
  requirement that relied on a deleted answer becomes a gap again.

#### Job history: what the Scout does not search again

Memory also covers what has already happened to each job. A per-candidate job history records every posting the
Scout has decided, every job the candidate has dismissed or restored, and every saved application. Retrieval uses
it before each batch:

- **Dismissed jobs are excluded.** A job the candidate dismissed, including jobs moved out by "Clear all jobs", is
  never offered to the Scout again. It stays excluded until the candidate restores it from the Dismissed tab.
- **Decided jobs are not decided again.** Postings the Scout has already recommended, skipped or asked about, in
  this search or an earlier one, are left out of new batches. Each new search spends its requests on postings not
  yet seen.
- **Completed jobs are not offered again.** A job whose application has been prepared and saved stays under
  Prepared. The Scout never searches it again. Preparing it again with unchanged inputs reopens the saved
  application instead of paying for a new one.
- **Refilling.** When the list holds fewer than ten active jobs, for example after dismissals, the next search tops
  it up with new postings only, with no duplicates.
- **Clearing.** "Delete history" and "Reset this profile's activity" remove these records. After that, the
  candidate starts fresh and earlier postings can be found again.

## Feedback loops

1. **Human in the loop: question → answer → decision.** The Scout's open condition becomes a question. The
   candidate's answer is saved with its question and scope. A plain "yes" confirms the requirement directly; anything needing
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

Blue: a model decides. Grey: supporting software. Green: stored data. Yellow: the candidate, the human in the loop.
The coloured, numbered arrows are feedback loops 1–3 above.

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
- **Retrieval for the Scout.** The Scout's postings come from a retrieval step that runs before every batch:
  1. **Collect.** The public Greenhouse and Lever boards of 49 verified employers are downloaded, with bounded
     concurrency and retries, and cached for six hours. Each posting is identified by provider, board and posting
     ID, so duplicates are dropped.
  2. **Filter.** Postings clearly outside the U.S. are removed. An unknown location stays, labelled.
  3. **Title and occupation scoring.** The candidate's own role titles, and a vocabulary of related occupation
     phrases, give each listing a strong or weak occupation signal. A role the candidate has held scores higher; a
     role noun the candidate has never held scores lower. Seniority is compared with the highest level the
     candidate has held.
  4. **BM25 text relevance.** Each posting's requirement and duty lines are scored with Okapi BM25 (k1 = 1.2,
     b = 0.75) against a weighted query built from the whole profile. Role titles weigh 3; skills, degree titles and
     certifications 2; projects 1.5; role descriptions 1; education details 0.5. A posting whose relevance passes 0.45
     gains up to 1.5 points within its title band. A posting whose title has no signal can still enter the pool on
     its text alone (up to 4 points). Term counts are cached per posting, and the profile query per profile version.
  5. **Ordering.** Equal scores are interleaved across employers. Postings already decided, dismissed or shown
     earlier are excluded.
  6. **Batching.** `next_prospects` hands the Scout the next six postings from the top 90. It goes round-robin across
     occupation groups, with at most two per employer, and earlier shortlisted prospects come first. Each posting
     arrives as a compact view: its requirement and duty lines, word for word, plus the travel and legal conditions
     found in its required lines.

  Ranking only decides what the Scout sees first; the Scout makes every decision. A BGE-style embedding model was
  considered and not added, because BM25 needs no model download and runs on a small server. LSA is not used.
- **PDF renderer:** ReportLab renders each draft, and pypdf measures the real page count.
- **Rule-based version (the baseline in the comparison).** A résumé and cover letter made with no model. The method
  is weighted keyword overlap, not BM25, embeddings (BGE), LSA or TF-IDF.
  1. **Posting terms.** Words of three or more letters from the posting, minus stop words, are weighted by where they
     appear: 3 in required qualifications, 2 in the title, 2 in preferred qualifications, 1.5 in duties, 1
     elsewhere. Words match on their first six letters, so "analysis" matches "analyst".
  2. **Scoring the candidate's records.** Each profile record, and each active saved answer, scores the sum of the
     weights of the distinct posting terms it contains. The sum is multiplied by a section factor: work 1.0, projects
     0.9, certifications 0.8, education 0.7, skills and saved answers 0.6. The most recent job gains 20% and the
     second 10%. Individual lines are scored the same way.
  3. **Selection.**
     - Work: the three most recent jobs, plus an older one only when it scores at least a quarter of the best job
       (at most four in all).
     - Projects: the two best-scoring.
     - Education: all degrees; courses and training only when they share a required, preferred or title term.
     - Certifications: only when they match the posting, or when the posting asks for a certification or licence.
     - Skills: all skills.
     - Lines: up to four per job and two per project.

     Each record is recorded as included, condensed or omitted, with the rule that decided.
  4. **Wording.**
     - Every résumé bullet is one of the candidate's own lines, copied word for word.
     - The summary names the two most recent roles ("role at organisation") and the matching skills.
     - The cover letter is a fixed template around copied lines.
     - A saved answer is used only when it is a clear, positive statement of at least six words that shares a
       posting term. Answers about travel or eligibility are never printed.
  5. **Page limits.** It uses the same renderer and limits as the Preparer (résumé 1–2 pages, letter 1 page). While a
     document is too long, the lowest-scoring bullet is removed first, then the weakest project or older job.

  It is built before the Preparer starts, from the same posting, profile and answer snapshot, and never sees the
  Preparer's plan, drafts or reviews.
- **Release check:** a draft pair is saved only with a clear Judge review bound to the exact versions and in-limit
  renders. Posting availability is checked and shown as a warning.
- **Spending protection:** each model request's worst-case cost is reserved against the limits before sending, and
  the actual charge is recorded afterwards. The limits are $0.25 per search, $0.50 for a search plus one
  application, $0.25 for each further application, plus an account allowance and an application-wide allowance.
- **Background preparation:** a worker with saved progress and a heartbeat. Navigation, refreshes and closed tabs do
  not stop it, and an interrupted attempt is detected and can be recovered.

## History

- Every run is recorded: the agents' decisions, draft versions, renders, Judge reviews, comparisons and outcomes.
  Corrections are added alongside, never edited in.
- Dismissed jobs stay out of later searches until restored.
- Clearing, resetting and deleting candidates are available per profile. Spending records are always kept.
- Each account has its own candidates, history, [Memory](#enrichment-3-memory), documents and allowance.

## Where the agents and the Judge decide

| Agent or enrichment | Decision point | Recorded runs |
|---|---|---|
| Opportunity Scout | `aiapply/scout/agent.py::run_scout` (`# >>> MODEL DECISION`) | [evidence/scout](evidence/scout/README.md), [evidence/workspace](evidence/workspace/README.md) |
| Application Preparer | `aiapply/preparer/agent.py::run_preparer` (`# >>> MODEL DECISION`) | [evidence/workflow](evidence/workflow/README.md), [evidence/workspace](evidence/workspace/README.md) |
| Scout → Preparer handoff | `aiapply/workflow.py::run_workflow`; in the app, `aiapply/live.py::Workspace.start_preparation` | [evidence/workflow](evidence/workflow/README.md) |
| Factual Judge (enrichment) | `aiapply/judge.py::review_pair`, reached only through the Preparer's `request_review` | [evidence/workflow](evidence/workflow/README.md) |
| Comparison reviewer (enrichment) | `aiapply/comparison.py` | [evidence/workspace](evidence/workspace/README.md) |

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
