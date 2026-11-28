# Unsupported recommendation: Anduril Senior Material Planner (5165121007), 2026-11-28

Records only: no model call, no board request, no search, no document generation. Paid execution stayed OFF.

The sources are the saved posting text (the session's `posting_snapshots`), Renata's profile `pv-c55a92e31d924277`,
the LIVE Scout's `recommend_posting` arguments (search `search-20261128T142136Z-35ac4a`, event 122), and the session's
final model context (`scout_session.json` `input_items`).

## 1. The four disputed required items

All four sit under the posting's **REQUIRED QUALIFICATIONS** heading. None of the four topics (manufacturing,
assemblies, hardware, ERP, Oracle, NetSuite, Salesforce, CRM, technical documentation, travel) appears in any of
Renata's 23 records.

| Posting wording (exact) | Scout: status / cited | What the cited records establish | Finding |
|---|---|---|---|
| "6+ years of experience in a supply chain or production role within a fast-paced manufacturing environment dealing with complex assemblies." | met / job-01, job-02, job-03 | About ten years of supply-chain roles (Mar 2022 to now: Distribution Operations Manager at a retail distribution centre; Aug 2019 – Feb 2022: Inventory Control Supervisor at the same centre; Jun 2015 – Jul 2019: Transportation Analyst at an LTL carrier). None is in manufacturing or involves assemblies. | **Not established.** The years are supported; the manufacturing environment is undocumented. |
| "Technical expertise including ability to read technical documentation and understanding hardware manufacturing processes." | met / job-01, skill-02 | She led an RF-directed picking rollout in a warehouse management system (job-01) and uses a WMS and TMS reporting (skill-02). | **Not established.** |
| "Experience with ERP systems such as Oracle, NetSuite, and CRM systems like Salesforce." | met / skill-02, job-01 | A warehouse management system (RF picking, yard module) and transportation management system reporting. A WMS is not an ERP or CRM system. | **Not established.** |
| "Ability to travel up to 10% of the time." | met / other-02 | other-02 is the profile summary ("Distribution operations manager with ten years across …"). It says nothing about travel. | **Not established.** |

None of the four is contradicted. Undocumented is not the same as lacking: the profile is silent, and Renata may hold
any of these.

The four are confirmed. The other items in the assessment were not disputed. The bachelor's degree is supported:
a B.S. in Supply Chain Management, and the posting names supply chain management as a business field. The
preferred TS-clearance item was correctly recorded as preferred.

## 2. Correction applied (authorized)

- **Backup:** `runs/app/backups/*-before-correction-5165121007-*.sqlite3`, taken first.
- **Mechanism:** the existing audited command, `python -m aiapply.admin correct-assessment`, with source
  "operator review 2026-11-28 (this document)".
- **Corrections 25–28:** the four items recorded as `not_established`, each with a note saying "Not established
  (undocumented)".
- **Correction 29:** current disposition `held` ("not eligible for preparation").
- **Preserved:** the LIVE Scout's original recommendation (results.json, trace event 122) is unchanged;
  `search_results.json` in the evidence still matches it byte for byte.
- **Checked on an isolated copy afterwards:**
  - the current state is held, with the four unresolved items listed;
  - the job is not in Matches;
  - preparation is refused ("not eligible to prepare: unresolved hard requirement(s) …") before any provider is built.

## 3. Why the Scout accepted these claims

### Observed in the records
1. **Evidence IDs resolved correctly.** The cited refs are the intended records of the current profile version, and
   the session's `get_candidate_evidence` output contained them in full. The records simply do not say what was
   claimed.
2. **Compaction removed nothing relevant.**
   - The full evidence output (10,363 characters) stays in the final context.
   - Compaction removes posting text only after a decision, and the posting was read before event 122.
   - Earlier decisions stay as compact records with their material reason.
   - One small loss: a compact record's `unresolved_required` text is cut at about 120 characters. For 5186086007 it
     ends at "…within an aerospace, defense,". Its `material_reason` keeps the full point ("…aerospace, defense, or
     high-volume hardware manufacturing…").
3. **The model had seen the earlier rejection for the same gap.**
   - The compact skip records for 5186086007 (event 8), 4918368007 and 4918690007 were in the conversation before
     event 122.
   - All three skips name missing aerospace/defense/hardware-manufacturing experience.
   - The model then marked an equivalent manufacturing requirement "met" for 5165121007, so its judgment was not
     consistent within one session.
4. **"Met" needs only a valid reference.**
   - `_check_terminal` (`aiapply/scout/tools.py`) refuses a "met" item only if it has no reference or a reference
     that does not resolve.
   - The requirement schema has no field for the supporting passage or for how it connects to the requirement.
   - So the code accepted four references that are valid but do not support the claims.
5. **The pattern is systematic, not a one-off.**
   - Across both sessions' saved assessments, 44 required "met" items name a system, an industry or environment, a
     legal status or travel.
   - In 18 of them, the requirement's specific term is absent from every cited record
     (`evals/assessment_support/scan_2026-11-28.json`).
   - Reading those 18 by hand: 12 are unsupported, mostly an ERP credited from a WMS or a manufacturing environment
     credited from distribution work. The other 6 are legitimately met because the posting accepts alternatives
     ("and/or WMS", "etc.", an "or" branch, "a plus").
   - Most of the 12 were in postings that were skipped anyway. Three affect current states:
     - 5165121007, now corrected;
     - **5165232007** (manufacturing environment; "NetSuite or a similar ERP");
     - **5270133007** (manufacturing environment).
6. **The instruction text.**
   - It says "met = cited evidence establishes it" and "adjacent evidence for a specific requirement is not met".
   - It also contains the capability rule added on 2026-11-28 (`aiapply/scout/agent.py`): "Documented use of
     comparable systems is relevant evidence to weigh" for "ability to work in / proficiency in / comfortable with" a
     named system.
   - Development case `dev-systems-ability-2026-11-28` (written in that change) expected WMS/TMS to count as "met or
     plausibly met" for "Oracle ERP, Odoo, Salesforce…". That conflicts with the standard in this review.
   - The same ERP-from-WMS pattern already appears in the **first** session (5252504007, 5295272007), before that rule
     existed. The rule therefore cannot be the only cause.

### Hypotheses (not confirmed; the model's reasoning is not visible)
- **H1:** the model credits a requirement when the cited record shows the general function (supply chain, planning,
  systems use), treating the qualifier (manufacturing, a named ERP) as incidental. The records fit this, but the
  model's reasoning cannot be seen.
- **H2:** the capability rule and its development case may reinforce substituting comparable systems for named ones.
- **H3:** the session's target ("9 more eligible recommendation(s)"), after 12 skips, may push towards recommending.
  There is no direct evidence for this.

## 4. Proposed targeted repair (not implemented)

This is the smallest general change. The model still makes every judgment, and Python still never decides
qualification.

**A. A support field for each required "met" item.** In the requirement schema, `status: "met"` on a required item
gets a `support` object:
- `ref`;
- `passage`: a verbatim excerpt of at most 200 characters from that record;
- `connection`: one sentence saying how this passage shows this requirement.

Code checks only that the passage appears verbatim in the cited record. **That check is mechanical: a quotation that
exists does not prove the record supports the claim.** The schema states this, and so do the UI and reports.

**B. One fact-based reminder for specific categories.** The categories are a named system or credential, an
industry or environment qualifier, legal eligibility and travel. If the requirement's specific term appears nowhere
in the quoted passage, the tool returns this once, as a fact:

> the passage does not mention 'manufacturing'; if it shows a different system or environment, the status is
> not_established unless the posting itself accepts alternatives

- Alternatives ("or similar", "and/or", "etc.", an "or" branch, "a plus") are pointed out, not decided.
- If the model keeps "met" after the reminder, the recommendation is recorded with a review flag and shown as
  needing review before preparation. This mirrors the existing one-reminder hold.
- Years of experience are excluded from the term check, because dates need reading, not matching. The model's
  `connection` sentence must state the dated records it relies on.

**C. One instruction line.** It replaces the open-ended part of the capability rule:

> A named system, industry or environment is part of the requirement; other systems or environments do not meet it
> unless the posting accepts alternatives. Transferable experience counts for general abilities (communication,
> analysis, leadership), not for named systems, industries, legal status or travel.

The conflicting development case would be revised with Sathya's agreement.

**Expected effect on the saved data** (offline scan; a development set, not a measurement of live accuracy):
- B would raise the reminder on all 12 unsupported items, including all four for 5165121007.
- It would also raise it on the 6 legitimate alternatives. That is a 33% false-reminder rate, acceptable for a
  one-time explanation request but not for a hard refusal. It is why B never refuses on its own.

**Cost:**
- A adds about 50–70 output tokens per required "met" item, around six per assessed posting. That is roughly
  300–400 output tokens, about $0.0015–0.002 per assessed posting at $4.50 per million output tokens, or about
  $0.02–0.03 for a 14-posting session.
- Reservations will grow by somewhat more, because the output cap does not change.
- B costs one extra request only when a reminder fires.

**Model-based verification (not proposed first).** This would be a separate verifier call per *recommendation*
only, not per posting. Its input would be the requirements plus the cited record text (about 4,000 tokens, uncached
at $0.9375 per million) and its output about 400 tokens at $4.50 per million. That is roughly $0.006 per
recommendation actual, with an upper-bound reservation of about $0.03. Building it means a new prompt, a strict
schema and validator, a ledger phase, tests and a labelled development set (comparable in size to the Judge). A
and B should be tried first.

**Development cases** (`evals/assessment_support/dev_cases_2026-11-28.json`):
- 8 unsupported "met" items: sup-01 … sup-08;
- 6 genuinely supported contrasts: con-01 … con-06, covering alternatives, open lists, paraphrased ordinary skills
  and a named-field degree.
- They are AI-assisted development cases, not held-out and not formal evaluation. Passing them offline would show
  the mechanics, not better live accuracy.

## 5. Budget clarification for the second session

These are three separate amounts:

| Amount | What it is | After the session |
|---|---|---|
| **$0.15 experiment cap** | The cap Sathya authorized for this one run. It was applied as the run's own cap (`run_cap`) and lives only for that run. | $0.129487 spent; **$0.020513 of the cap was unused** and lapsed when the run ended. |
| **$0.25 discovery share** | The standard discovery allowance of the new session's journey (`jrn-1bef4afd8372`, a $0.50 journey). | $0.25 − $0.129487 = **$0.120513 remains** in the share. This is the figure the earlier report gave. It is a ledger balance, **not an authorization**. |
| **Account / application allowances** | Renata's account ($2.00) and the application ($8.00). | $0.80167 charged on each, so $1.19833 and $7.19833 remain. |

- **No further run is authorized** by the $0.120513 figure. Paid execution is OFF.
- Any continuation would need paid execution switched on, which needs Sathya's explicit authorization. The $0.15
  cap would not carry over to it.
- To remove the ambiguity, the new session can be closed with the closeout command; that has not been done.

**The cap was enforced before every request.** For each of the 37 requests, the known spend before it plus its
upper-bound reservation stayed within $0.15; the smallest headroom was $0.0038. The 38th request needed up to
$0.0219 with $0.0205 left and was refused. The ledger holds 37 known rows: $0.129487 actual, $0.718269 reserved
upper bounds (median about 5.8 times actual), 0 uncertain. The trace's per-request costs add up to $0.129489, a
rounding difference.

The evidence summary was corrected to separate the two remaining balances. No charge or trace was changed.

## 6. Outcome quality of the second session
- **One model recommendation:** 5165121007.
- **Zero new confirmed eligible matches.** On review the recommendation's four required items are not established,
  so it is now held. Valid citations are not verified qualifications.
- **Cost and context did improve:** 14 postings assessed for $0.129487 ($0.0092 each, against $0.0157 in session 1).
  Input per request peaked at 14,530 tokens (29,082 in session 1), and 76% of input tokens came from cache.
- **Remaining qualification errors in current states** (proposed corrections, **not applied**):
  - 5165232007: the manufacturing-environment and "NetSuite or similar ERP" items should be not_established. The
    job waits on a TS-clearance question and would stay ineligible even if that is answered.
  - 5270133007: the "in a manufacturing environment" item should be not_established (first proposed in the audit
    addendum). The job waits on the U.S.-person question.
- Current Renata state: 1 eligible match (DoorDash Merchant Onboarding, prepared), 2 held, 3 waiting on answers,
  28 assessed.

## 7. Implemented: required-item support (`support-2026-11-28`, offline; no model calls)

**What changed**
- **Contract** (`aiapply/scout/support.py`; `recommend_posting` schema `_REQUIREMENTS_SUPPORTED`). Every required item
  a recommendation marks met carries:
  - the posting's own wording, which must be copied from the posting so alternatives and qualifiers are kept;
  - `support`: one or more references, each with a short passage copied exactly from that record;
  - an `explanation`;
  - optionally, the posting's own `posting_alternative`.
  Software checks only that references resolve and passages and wording are copied exactly. It says so: a quote is
  not proof of support.
- **One reminder, then held.** This covers named systems, industries or environments, credentials, legal status,
  travel and years of experience. If the quoted passages do not show the requirement's qualifier, the Scout gets one
  concise reminder.
  - The check understands synonyms and member products: an SAP passage shows ERP, a plant shows manufacturing.
  - It removes example lists and preferred / "a plus" clauses before checking.
  - It treats "or", "and/or" and "or similar" as alternatives; otherwise every named term is needed ("Oracle ERP"
    needs Oracle).
  - "Ability to learn" a system is a general ability.
  - Years come from the quoted date ranges, with overlapping periods counted once, or a stated duration.
  - If the Scout recommends again unchanged, the result is "Held—not an eligible recommendation". The job does not
    count toward the target, and preparation refuses it ("support not shown").
  - A complete first submission is accepted with no extra request.
  - Skips and questions do not need support, because their "met" items never make a job eligible. A later
    recommendation after an answer needs support.
- **Compaction** keeps `qualifiers_not_shown`, and the passages stay out of the conversation after the decision.
- **The UI** shows the quoted passages and explanation for each "met" item. They are labelled "a quote shows what
  was cited; it is not proof", and a held job says that the quoted evidence does not show a required qualifier.
- **Instructions:**
  - The target is a discovery target, never a quota.
  - Recommending fewer is correct.
  - A status is never changed to reach the target.
  - The "comparable systems" capability line is replaced: a comparable system, adjacent industry or the location
    preference does not meet a named one.
  - Policy `scout-policy-2026-11-28-support`. Earlier assessments keep their recorded policy and are reused as
    recorded, not reverified.
- **Development expectation corrected** (`evals/live_dev_cases.json`, `dev-systems-ability-2026-11-28`): the
  posting names Oracle ERP, Odoo, Salesforce, JIRA and Slack with no accepted alternative. The old expectation is
  kept in `expected_history` with the rationale.
- **Fix found while applying the corrections:** withdrawing (superseding) an unanswered question was being treated
  as a changed answer. That marked 10 of Renata's assessments stale, which would have meant paid re-reads in the
  next session. A withdrawn question now invalidates nothing, and a skipped or preference-settled question no longer
  invalidates other jobs. There is a regression test, which fails on the previous code.

**Results on the development cases** (`evals/assessment_support/results_2026-11-28.json`; SCRIPTED,
developer-authored submissions; development labels, not live accuracy)
- **Unsupported:** all 8 items got the reminder on the first attempt (sup-01 … sup-08), including the accurate
  quotation that does not support its requirement (sup-03, a WMS passage for ERP/CRM). Quoting the posting's
  alternative does not clear sup-06 ("similar ERP") or sup-07 (the manufacturing qualifier still applies).
- **Supported contrasts:** 5 of 6 were accepted on the first attempt.
  - One false reminder: con-04. The posting accepts "or 5+ years of supply chain experience and a BA/BS Degree",
    but a first attempt without `posting_alternative` gets a reminder about freight forwarding. Quoting the
    alternative clears it.
  - The Scout's shortened wording of con-06 is refused, because it dropped the posting's alternatives.
- **The offline tests** (`tests/test_assessment_support.py`) cover each distinction requested:
  - an accurate quote that does not support its requirement;
  - a permitted alternative;
  - Oracle required, Oracle or a similar ERP, and Oracle preferred;
  - the ability to learn a system;
  - general transferable experience;
  - industry experience from adjacent work;
  - legal status and travel versus the location preference;
  - multi-record duration with overlaps;
  - held staying held after a repeated attempt;
  - compaction keeping the qualifier.

**Context and cost** (ESTIMATED at 4 characters per token and the verified gpt-5.4-mini rates; budget safeguards
unchanged)
- **Schema:** the `recommend_posting` requirement schema grows from 1,308 to 2,524 characters, about 304 tokens on
  every request. That is about $0.0003 per request uncached, and about a tenth of that when cached.
- **Recommendations:** with support, the five saved live recommendations would grow by 423–1,313 output tokens
  (about $0.002–0.006 each).
- **Reminders:** each one costs one more request (about $0.003–0.005 at the observed per-request cost).
- **Total:** for a session like Renata's second (37 requests, 1–2 recommendations) the estimated added cost is
  about $0.005–0.02.
- **Reservations:** upper bounds grow by the schema size, about $0.0003 per request. Margins are not changed.

**Corrections applied to existing jobs** (authorized; backups
`runs/app/backups/*-before-support-corrections-20261128T152058Z.sqlite3`; originals and pending answers kept)

| Job | Corrections | Current state |
|---|---|---|
| Anduril Senior Material Planner, Costa Mesa (5165232007) | 30: manufacturing environment not established. 31: "NetSuite or a similar ERP" not established (a WMS is not an ERP). 32: disposition skipped. | Skipped. Three required items besides the clearance question are unresolved (manufacturing environment, ERP, travel 15–20%), so answering the question could not make the job eligible. The question (`mem-6587777bbe`) is marked superseded for this job ("no longer needed"), kept, not erased, and linked to no other job. |
| Anduril Inventory Control Supervisor (5270133007) | 33: "…or materials management in a manufacturing environment" not established. | Still waiting on the U.S.-person question (`mem-eb4a54fa3b`), which stays pending. The job now has one other unresolved item, so an answer alone would not make it eligible. One gap, not several, so the question was kept. |

These are screening findings (the profile does not document the items), not proof Renata lacks them.

**Remaining uncertainty (needs a live run)**
- Whether a live Scout supplies support passages and explanations reliably.
- Whether it uses `posting_alternative` correctly.
- Whether the reminder changes its decisions or only produces held recommendations.
- The real false-reminder rate and the actual token cost.
- The heuristic is a reading of English wording, so unusual phrasings will produce misses or false reminders.
- Semantic support, meaning whether a quoted passage really establishes a requirement, is still judged by the
  model. Software does not check it.
