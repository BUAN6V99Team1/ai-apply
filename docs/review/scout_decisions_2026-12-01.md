# Scout page: decisions per job in batched discovery (2026-12-01)

**Problem.** "Explore the decisions" listed generic batch steps ("Read the next promising postings", "Recorded
decisions on several jobs"). Selecting a step showed the shared request, never one job's own decision.

**What the records already held.** Nothing new had to be recorded, so no schema change or model call was needed.
- Retrieval result, per posting: location, required and preferred lines, why software ranked it, conditions found,
  saved answers that cover them.
- Shared `record_decisions` arguments, per job: decision, fit estimate, reason, profile record IDs, apparent gaps, to
  confirm, other blockers, and any question.
- Shared result, per job: accepted or refused with the specific problem, the recorded outcome, the recorded fit,
  questions asked by software, and kept for later.

**What changed.**
- `story.discovery_batches` / `job_story` / `job_final` / `batch_title` regroup the recorded events per batch and per
  job. They read recorded values only. A missing detail is reported as "Not recorded in this run", and a job shown
  but not decided is reported as such.
- Scout page → Explore the decisions, for batched runs:
  - each batch appears as a card with its overview (one request for N jobs, outcome counts);
  - the steps are labelled "Model" (the Scout asked for the next postings; the Scout decided N jobs in one request) or
    "Automatic" (software picked the postings by rank, fetched them and checked the required lines for conditions);
  - each card lists its jobs, and the batch's shared calls are under Technical details.
- Selecting a job shows its own panel, on the right on desktop and under the job on a phone:
  - what it was given (with the posting lines on request) and why software ranked it;
  - the conditions found automatically;
  - its decision, fit estimate (with a note when the automatic rule recorded "strong" as "reasonable") and reason;
  - the cited experience, by record title;
  - its gaps, items to confirm, and any question, with who asked it (software or the Scout);
  - any refusal and its correction;
  - what happened: answers, corrections (including "answer applied without a model call"), later runs, the
    application, and the status now, kept separate from the decision in this run;
  - this job's part of the shared arguments and result, under Technical details.
- The job selector above and Jobs → Why this result? select the same job. The step-by-step view stays available
  ("Show every step in order"), with accurate names: "Asked for the next postings (software picks them by rank)" and
  "Decided a batch of jobs in one request". Runs that are not batched keep the step view.

**Where to look.** Jobs → All checked → Why this result? on any Samwise job (or Scout → choose the job in "Job checked
in this run") → Explore the decisions → the job's batch card → select another job in the same card.

**Verified.**
- `tests/test_scout_batches.py`:
  - mapping, refusal and correction, automatic attribution, missing details, recheck batches, titles, runs without
    batches, readable names;
  - the page in AppTest: Why this result? opens the job's own reason, switching jobs changes it, and the historical
    decision is separate from the current status.
- Browser (Chrome, a copy of the real data, paid off): desktop 12/12 and phone 11/11. Checked:
  - Samwise's search `search-20261201T072830Z-2ce74a`, batch 2 (5 recommended, 1 skipped), with Reddit, DoorDash
    (skip) and Cloudflare each showing their own reason;
  - batch 1's TS/SCI question asked by software;
  - batch 3's job kept for later;
  - the job selector following the batch selection;
  - demo-test's travel answer applied without a model call ("In this run: Waiting for your answer" versus "Status
    now: Recommended");
  - switching to Renata.
- Screenshots are in `scout_decisions_2026-12-01/`.
