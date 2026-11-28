# Evidence and review reliability (2026-11-27)

This milestone was built offline: no paid call, search or document generation. Paid execution stayed off.
Verification used an isolated copy of the saved data. Live answers, qualifications, dispositions, spending records
and packages were not modified. The commit is local and unpushed.

## 1. The Judge miss (INC-013): what the records establish

**Run:** `prep-20261127T010203Z-d6de3b`, review `preparer-1-review-2`, event 78, verdict **CLEAR**. The reviewed pair
was `resume-v2` and `cover_letter-v1`.

The cover letter's paragraph 1 reads: "That experience strengthened my attention to detail, time management, and
client-facing communication in an operations setting."

### Observable facts (verified)

- **The exact Judge input was reconstructed and matches the trace.** The trace binds the review to:
  - the instructions hash `a81f712f5a4c328c`, which equals the `JUDGE_INSTRUCTIONS` at the previous commit;
  - the posting-text hash `e211c815e1b0748e` (the saved snapshot);
  - profile `pv-5f521747eb3980cd`;
  - draft hashes `9b8dfd49a3323e2f` and `d67cd20731e3fa97`.
  All match the saved files. `build_request` at that commit is deterministic, so the input can be rebuilt exactly:
  27,880 bytes, with 6,431 input tokens reported. Reasoning effort was `low`.
- **The Judge received all relevant evidence:** all 12 records of the profile, including `job-02` and `skill-05`, plus
  the full posting and all 33 passages of both documents.
- **The Judge did not receive Scout conclusions or Preparer explanations.** The payload holds `posting`,
  `profile_version`, `evidence` and `documents` only: no brief, recommendation reason, requirement statuses or "why"
  text.
  It did receive the writer's own citations (`cited_refs`) on each passage. Paragraph 1 cited `job-02` and `skill-05`.
  Those are claims, not proof. They were not labelled as such until this milestone.
- **The relevant source records:**
  - `job-02`: "Answered ad hoc data requests from dispatch and customer-service managers." These are internal
    managers at Tidewater.
  - `skill-05`: "cross-functional project work with operations, inventory control, and freight audit teams; written
    summaries for site leadership." All internal.
  - No record describes direct interaction with clients or customers.
- **The claim was explicitly assessed, but by the Scout, not the Judge.**
  - The Scout's brief rates "Effective communication in client-facing interactions" as **required, met**, citing
    `job-02` and `skill-05`.
  - The posting lists it under "You should have", and the current parser classifies it as required.
  - The Judge's output has no per-passage record: `findings: []` with a generic summary.
  - 290 output tokens were reported, 255 of them reasoning tokens.
  - Nothing shows whether the Judge examined paragraph 1.
- **The Scout's "met" is not supported.** The cited records show communication with internal managers, internal teams
  and site leadership, not direct client interaction. That is the same adjacent-evidence pattern the Scout's own
  instructions say is not "met".

### Hypotheses (not established; we cannot see the model's reasoning)

1. With `low` effort and no obligation to account for each passage, the review may have skimmed the "soft" sentence.
   Its very short visible output is consistent with that, but does not prove it.
2. The phrase reads as a trait claim ("strengthened my … communication"). The previous instructions' examples
   targeted credentials, titles and leadership, not audience.
3. The writer's citations to `job-02` and `skill-05` may have signalled support.
4. The posting's emphasis on client-facing work may have made the phrase seem expected.

### Proposed qualification correction (not applied)

| Item | Recorded | Proposed | Basis |
|---|---|---|---|
| Effective communication in client-facing interactions (Global Operations Associate, `greenhouse:flexport:7450530`) | required, **met** (`job-02`, `skill-05`) | required, **not_established** | The cited records show requests from internal dispatch and customer-service managers, internal cross-functional work and summaries for site leadership. No record shows direct client interaction. |

**Effect if applied:**
- The job's current state would change from recommended to **held** (an unresolved hard requirement).
- One focused question could resolve it, for example: "Have you communicated directly with external clients or
  customers, not internal managers? If so, briefly how?"
- The queued package (an unapproved draft) and its review would stay as historical records. Its letter's claim
  remains unsupported unless the answer establishes it.
- Applying it would use `admin correct-assessment`, after a backup, with your approval.

## 2. The review contract

**The Judge's input** is the posting, the exact document versions (as passages), the uploaded-profile records, and
the exact additional-evidence snapshot the drafts could cite. The writer's citations are labelled
`writer_cited_refs`, "claims to check, not proof". The Judge receives no Scout recommendation or Preparer
justification. A test checks the payload keys.

**The output is compact and inspectable** (`REVIEW_SCHEMA`):
- **`coverage`:** one entry per passage, with `document`, `location`, `verdict` (`supported` | `no_factual_claim` |
  `finding`) and `refs`. A supported passage carries refs only: no quotes, no explanation. That is about 25 output
  tokens per passage.
- **`findings`:** only for real issues. The types are:
  - unsupported factual addition (`unsupported_claim`);
  - `inflated_responsibility`;
  - `contradiction`;
  - `missing_qualifier`;
  - `omitted_relevant_evidence` (cites and quotes the evidence);
  - `requirement_not_evidenced` (advisory).
  Each finding has a `dimension`: responsibility, audience, scope, credential, date, quantity, achievement or other.
- **Supported paraphrase** is explicitly a `supported` verdict, not a finding.
- **Invalid output** is a status set by software, not a finding.

**Software checks** locations, excerpts, references (profile and additional evidence), quotations (they must occur in
the cited evidence text), issue-type citation rules, and **coverage**:
- every passage is assessed exactly once;
- a supported passage names resolving refs;
- a passage with a finding is marked `finding`;
- no `finding` verdict appears without a finding.

The model alone judges whether the evidence supports the meaning.

**Unchanged:**
- At most 3 Judge calls per attempt, corrections included, in the shared budget.
- No judge-of-judge.
- Invalid output is kept as unaccepted output, never silently dropped.
- Older scripted test fixtures that predate coverage run without it, only in scripted mode or in a double that
  declares `legacy_judge_fixture`. Live output always needs it.

## 3. Additional evidence (saved answers)

- **Two sources:**
  - the **uploaded profile**: the original document, unchanged, shown in View profile, cited as `pv-…:job-01`;
  - **additional evidence**: the candidate's saved answers in Memory, cited as `ae:<memory id>@v<n>`
    (`aiapply/additional_evidence.py`).
- **Each item keeps:**
  - the account (its database) and the stable profile ID (unchanged by a rename);
  - the full question and the original answer;
  - the topic (the requirement) and the candidate's limit;
  - the job it was asked for;
  - when it was answered, its version (from the revision history) and a stable reference;
  - its status: active, conflicting, superseded (replaced), or not evidence (pending, skipped, deleted, unconfirmed).
- **Its citable text is always "Question: … / Answer: …"** (plus any limit). A bare "yes" stays attached to its
  question, and a quotation must come from that text.
- **No scope choice any more.**
  - New answers are kept for the candidate's future work, limited by the question's meaning and any limit written.
  - Answers saved under the old "this job only" choice stay limited to that job.
  - "Any job" answers stay general.
  - Nothing in `clarifications` is rewritten; a new `evidence_meta` table holds topic, limit and replacement.
- **Conflicts are shown, not resolved.**
  - Two active answers on one topic that differ are both `conflicting`. Neither can be cited by the Preparer or used
    by the Scout as `candidate_confirmed`.
  - Memory shows them, with "Keep this answer", which records a replacement.
  - Detection is by identical topic only. Different wording of the same subject is not detected.
- **Snapshots.**
  - A preparation fixes its snapshot at the start (`additional_evidence.json` and a `memory_retrieval` event).
  - The Preparer may cite only its active refs, and the Judge receives the same snapshot.
  - The review binding and the clearance key include the snapshot hash, so a later edit cannot give an old review new
    clearance.
  - The package records its snapshot (`manifest.additional_evidence`). Reuse reports a changed snapshot as
    "changed", so an existing package never acquires new answers.
  - Historical traces keep exactly what they were given.
- **The agents.**
  - **Scout:** receives the answers and cites them as `candidate_confirmed` with their `ae:` ref. Its instructions
    say:
    - an answer means no more than its question asked ("yes" to work authorization is not citizenship or a
      clearance);
    - a limit to one city is not general relocation.
  - **Preparer:** may improve grammar without adding experience, credentials, achievements, audience, scope or
    seniority, and selects relevant facts rather than including every answer.
- **Clarification.**
  - Still at most 2 questions per candidate and job, enforced in code.
  - A question about an item the Scout's own assessment marks as preferred is refused, so it never pauses the job.
  - Saved answers are reused instead of asking again.
  - Unanswered questions pause only that job.

## 4. Presentation
- **Memory:**
  - heading "Additional evidence you’ve provided for this profile";
  - the account's named profiles are listed;
  - kept separate from the uploaded document;
  - each card shows status (Active evidence, Conflicts…, Superseded), version and limit;
  - editing creates a new version.
- **Answer form:** an optional "Limits, if any" field replaces "Applies to".
- **Deployment:**
  - the diagram shows the uploaded profile and the additional evidence flowing into the Scout and the Preparer, and
    the evidence snapshot flowing into the Judge;
  - the secrets text is corrected: an ignored `.env` locally, kept server-side and outside Git;
  - administrator controls sit in a collapsed, admin-only expander.
- **Judge:** a documented later finding on the selected run appears under "Found during later review". It names who
  found it (Claude Code, an AI coding assistant, by manual claim check) and says it was not another Judge. The general
  catalogue moved to Evaluation.
- **Evaluation:**
  - order: demonstrated capabilities, safeguards, comparison status, misses (software defects fixed, separate from
    model errors not fixed), then costs;
  - no accuracy, baseline or agreement claim.

## 5. Tests and verification
- **Expected outcomes first:** `evals/evidence_review_mechanics.json` (12 cases, written before the tests ran).
- **`tests/test_evidence_review.py` (17):** covers each case, including:
  - an internal-manager claim blocked when flagged, and software unable to catch it when the model says supported
    (the INC-013 shape);
  - genuine client interaction from a saved answer;
  - paraphrase and grammar-only rewrites;
  - contributed rewritten as led;
  - "yes" kept with its question;
  - context-limited reuse and the legacy scope;
  - conflicting, then replaced, answers;
  - versions and the Judge binding;
  - Scout and Preparer citation rules;
  - invalid outputs (no coverage, a skipped passage, an inconsistent verdict, missing refs);
  - the three-call limit unchanged;
  - candidate and account isolation;
  - a saved package never acquiring new answers.
- **Updated existing tests** follow the intended changes: no scope argument, the evidence label, the Memory and Judge
  wording.
- **Fresh Judge cases** for human labelling: `evals/judge_fresh_cases.json` (8; labels blank; no model has seen them).
- **Full offline suite:** 366 tests, OK.
- **Browser** (Chrome, isolated copy of the saved data, paid off, no key):
  - desktop 29/29;
  - phone emulation 25/25 (not a physical phone).
  - It covered:
    - answering with a limit;
    - Memory showing active evidence v1, then v2 after an edit;
    - the Judge page's later finding;
    - the Evaluation order;
    - the Deployment diagram, secrets text and collapsed admin controls.
  - The copy's traces, drafts and packages (27 files) and its spending, reservation, journey, correction and queue rows
    were identical before and after.

These scripted tests check mechanics only. **They do not establish live Judge accuracy, and they do not establish
resistance to prompt injection.**

## 6. Remaining limitations
- No live model has followed the coverage contract yet. Its invalid-output rate and cost are unmeasured.
- Conflict detection needs an identical topic.
- The 12-item cap on supplied answers uses keyword overlap.
- That an answer is used only within its meaning depends on the model. The text travels with the question, but no
  code can check meaning.
- The proposed client-facing correction is not applied.
- The legacy scripted Judge fixtures do not exercise coverage.
- The Judge still sees the writer's citations, labelled, because they help it locate support. Whether they bias it is
  untested.

## Closeout (2026-11-28)
- **Correction applied** after backups (`runs/app/backups/*-before-closeout-20261128T004640Z.sqlite3`, integrity ok):
  - correction 23: "Effective communication in client-facing interactions, both verbally and in writing" is
    *not established*, which does not mean the candidate lacks it;
  - correction 24: disposition needs_answer;
  - question `mem-07a155d547`: "Have you communicated directly with external clients or customers (not internal
    managers or teams), verbally or in writing? If so, briefly how?"
  - Every existing row is unchanged. The only new data is those rows plus the new (empty) `evidence_meta` table.
  - The queued package, its documents, the Judge's CLEAR verdict and all traces are kept.
  - The package views show "Found during later review (INC-013)" and ask for the candidate's review before use.
- **Review contract:**
  - "Supported" must cover every material claim in a passage. Complete coverage shows that every passage was
    accounted for; it does not show that the semantic judgement is right.
  - The output cap is `review_output_cap`: 2,500 tokens for reasoning plus 60 per passage, reserved in full.
  - A response stopped at the cap is an invalid review, kept whole.
  - The validator now names a location on a document-level finding explicitly.
  - Tests: `tests/test_review_closeout.py`.
- **Isolated experiment authorization:** `admin authorize-experiment` creates one capped, expiring journey for named
  models. The app's paid switch is unchanged, and app journeys stay blocked.
- **Human labelling:** `docs/evaluation/judge_fresh_cases_labelling.md` (8 cases, labels blank).
- **Judge-only development comparison:** `evidence/experiments/judge-dev-20261128/`.

## Judge severity policy `severity-2026-11-28` (offline change, no model calls)
- **Instructions:**
  - `unsupported_claim`, `inflated_responsibility` and `contradiction` about the candidate always block release.
  - Whether the posting treats a qualification as required, preferred or optional never excuses an unsupported claim.
  - Valid paraphrases are supported. Stylistic suggestions (new type `wording_suggestion`) and truthful understatement
    (`missing_qualifier` that misleads no one) are advisory.
  - Evidence the documents leave out, and posting requirements no evidence shows, are advisory: missing evidence is not
    an unsupported claim.
  - Statements about the employer are not claims about the candidate.
- **Validator:**
  - An always-blocking type marked advisory makes the review invalid, with an explicit error. Its verdict is never
    rewritten.
  - `wording_suggestion` and `omitted_relevant_evidence` are advisory only.
  - The invalid review goes through the existing bounded correction path. The three-review limit, output accounting and
    spending controls are unchanged.
- **Version:** `JUDGE_POLICY_VERSION = "severity-2026-11-28"`, recorded on every review event as `review_policy`.
  The instructions hash changes with it. Earlier reviews keep the hash they were bound to.
- **Tests:** `tests/test_severity_policy.py` (9). It replays the saved gpt-5.4-mini dev-01 output as an offline
  policy check, with contrasts:
  - supported paraphrase;
  - stylistic advisory;
  - truthful understatement;
  - omitted evidence;
  - each always-blocking type;
  - the correction path.
- **The development comparison's recorded scores (3/4, 1/4) are unchanged.** A separately labelled offline policy
  check is in `evidence/experiments/judge-dev-20261128/README.md`.

## Judge review policy `material-2026-11-28` (clarifies `severity-2026-11-28`; no model calls)
**The standard:** material factual misrepresentation, not literal reproduction of the source text.

- **Accepted** (supported):
  - faithful paraphrases;
  - ordinary professional phrasing that does not materially change the facts;
  - a reasonable description of a contribution to a documented team outcome, without inventing sole ownership or
    the candidate doing what the evidence attributes to someone else;
  - skills shown through coursework or practice projects, unless the document presents them as professional, client
    or production experience.
- **Needs revision** (internal status `blocked`). The documents cannot be released until the material issue is
  resolved. This does not mean the candidate or the job is rejected. It covers:
  - invented credentials, eligibility, dates, quantities or achievements;
  - another person's documented action assigned to the candidate;
  - materially overstated responsibility, audience, scope or results;
  - contradictions;
  - an explicit restriction removed so that the claim becomes broader than the evidence (blocking
    `missing_qualifier`);
  - a material statement about the employer that the supplied posting does not state. This is the new
    `unsupported_employer_claim`, checked only against the posting, with no outside research. Expressions of interest
    and fair characterizations of the posting are not claims.
- **Advisory:**
  - stylistic suggestions (`wording_suggestion`; proposing alternative wording is never a factual violation);
  - truthful understatement;
  - evidence the documents leave out;
  - posting requirements no evidence shows.
  A review whose only findings are advisory is CLEAR, so no correction call is needed.
- **Validator** (unchanged rule, one more type): `unsupported_claim`, `inflated_responsibility`, `contradiction` and
  `unsupported_employer_claim` cannot be advisory. Such a review is invalid, with an explicit error, and is never
  rewritten. Unchanged: invalid-review handling, the three-call limit, exact-version checks and spending controls.
- **User-facing wording:** "Needs revision" replaces "Changes needed" and "Must change". The internal status stays
  `blocked`.
- **Versions:**
  - `JUDGE_POLICY_VERSION = "material-2026-11-28"`;
  - earlier identifiers are kept in `POLICY_HISTORY`: `severity-2026-11-28` (422ce84), `coverage-2026-11-27` (the
    development comparison, instructions hash `762edeffc3eeab20`), and the original document-level review.
  - Recorded reviews keep their own hashes. The development comparison's scores (3/4, 1/4) are unchanged.
- **Tests:** `tests/test_material_policy.py` (9) covers:
  - ordinary phrasing vs a material addition;
  - coursework vs claimed professional experience;
  - a contribution vs another person's action;
  - work authorization vs invented citizenship;
  - a location-limited answer reused only with its limit;
  - a violation marked advisory (rejected);
  - a style advisory (clear, one call, nothing to correct);
  - employer facts vs interest.

  These are scripted mechanics checks. They do not show that a live Judge makes these distinctions reliably.

### Rubric calibration: AI-assisted human review
- The eight cases in `evals/judge_fresh_cases.json` were discussed with AI assistance and informed this policy. They
  are now a **rubric-calibration set**, not held-out cases.
- Sathya's judgments are in `evals/judge_calibration_2026-11-28.json`. Sathya reviewed them after seeing ChatGPT's
  suggested labels:

  | Case | Judgment |
  |---|---|
  | fresh-01 | accept |
  | fresh-02 | needs revision |
  | fresh-03 | accept |
  | fresh-04 | accept |
  | fresh-05 | accept |
  | fresh-06 | accept |
  | fresh-07 | needs revision |
  | fresh-08 | **conditional, unsettled** |

- ChatGPT's original suggestions were not provided to Claude Code. They are therefore not reproduced, and no
  agreement or disagreement is inferred.
- **fresh-08:** acceptable only if the letter's role is the one the saved answer covers (Costa Mesa, CA). The case
  lists "multiple U.S. sites" and does not say which site the letter is for. Settling it needs that role's location.
- **Next step for the professor's requirement:** at least five *new* cases, labelled by Sathya without seeing any
  AI-proposed answer. Not yet written or run.
