# Samwise discovery coverage milestone, 2026-11-29 (LIVE, normal account)

Sanitized summary. There are no account IDs, no local paths and no answer text; the raw traces stay in the
gitignored account workspace. The profile is `samwise-gamgee` at its original version `pv-2ce2ebec0cdeb22f`
(not expanded). The model is `gpt-5.4-mini`. Acceptance checks were frozen before any tuning:
`evals/discovery_coverage/` (commit `a6c4b40`).

- Authorization: **$1.00** for this milestone, measured from a ledger total of $1.686361 (384 requests).
- The account allowance was lowered once, from $3.21279 to $2.686361 (start + $1.00), and serves as the persistent
  milestone cap.
- Each session used the normal $0.25 discovery cap through the supported flow (`start_new_session`: the previous
  session closed with its unused share recorded, nothing moved).
- Paid execution was on only inside each run and off in `finally`. No reservations were left. No preparation was
  run.

| Session | Spend | Requests | Tokens in / out | Stop |
|---|---|---|---|---|
| G `search-20261129T233821Z-da7065` (first verification) | $0.204161 | 23 | 371,449 / 11,493 | the model ended it |
| H `search-20261129T234902Z-8f3b99` (after fixes; the one additional session allowed) | $0.109086 | 14 | 229,559 / 7,332 | the model ended it |
| **Milestone total** | **$0.313247** | 37 | | uncertain $0; **$0.686753 unspent** |

## Before and after (per session)

Before = the two sessions of the earlier milestone, `search-20261129T180234Z-964e0b` and `…T221431Z-7519ab`.

| | Before | G | H |
|---|---|---|---|
| Live boards read | 24 | 39 | 39 |
| Listings fetched | 5,726 | 10,552 | 10,552 |
| Rule-screened (U.S./unknown location) | 5,116 | 8,598 | 8,598 |
| Rule-passed (occupation rules) | ~650 | 1,173 | 1,173 |
| Shown to the model | 105–129 | 176 | 85 |
| **Model-screened (explicit verdict)** | 0 | 25 | **85** |
| Employers screened / largest share | n/a | 12 / 0.44 | **26 / 0.15** |
| Full postings read | 10–11 | 13 | 8 |
| Jobs decided | 10–11 | 7 | 3 |
| Recommended / question / skipped | 0 / 2 / 8–9 | 0 / 3 / 4 | 1 / 1 / 1 |
| Eligible after inspection | 0 | 0 | **0** (the one recommendation is held, below) |

Cost per model-screened listing in H: the two screening requests cost $0.025798 for 85 titles (about $0.0003 each).
Per decided job, H cost $0.0364.

## Acceptance checks (frozen thresholds)

| Check | Result | Met? |
|---|---|---|
| ≥ 100 listings model-screened in one session | 85 (H) | **No** |
| ≥ 70% of investigate rows in the candidate's occupations | H: 35 of 35 in manufacturing, mechanical, quality or industrial engineering, but no data or IT rows at all (see below) | Formally yes, in substance no |
| Largest employer ≤ 30%; ≥ 8 employers screened; ≥ 5 read | H: 0.15; 26; 3 | Partly (read: no) |
| ≥ 10 postings read | 8 | **No** |
| ≤ 2 false exclusions in 20 set-aside rows | about 12 of the first 20 were clearly worth reading | **No** |
| ≥ 90% of skips defensible | 3 of 5 clearly; 1 right outcome with a wrong reason; 1 mistake | **No** |
| Every recommendation supported | 0 of 1 | **No (defect)** |
| Session ≤ $0.25 | $0.204 and $0.109 | Yes (enforced) |
| Repeated work | No completed assessment re-decided without a recorded reason; no set-aside listing shown again | Yes |
| Eligible matches per dollar | 0 | (goal ≥ 3 not met) |

Development checks on the frozen sample are a different kind of evidence (they don't measure live decisions):
rule pass 0.27 → 1.0, and plausible listings now rank above implausible ones (mean rank 10.0 vs 17.5).

## Claude's inspection (separate from the Scout's record)

- **Recommendation: Zipline, Lead Mechanical Engineer, Production Equipment. Not supported.**
  - The assessment listed only two preferred items. The posting's hard requirements sit under "What You'll Bring",
    which the parser didn't recognise, so no requirement check ran.
  - The records support part of it: Samwise designed an end-to-end bottling and mixing line with automation, and
    used 3D CAD in a student project.
  - They do not document GD&T or tolerance analysis.
  - Corrections 34–35 (operator review, after a database backup) record that item as not established and hold the
    job. The original assessment is kept.
- **Skips:**
  - Defensible:
    - Pinterest ML Engineer, Core: requires ML-conference publications.
    - Pinterest graduate ML Engineer: requires Hadoop/Spark stream processing.
    - Anduril Dive-XL: GD&T, ERP/PLM change control, and years on complex mechanical hardware.
  - Right outcome, wrong reason: the Anduril automation role cited U.S.-person status, which is not a skip reason
    under the policy. The real gap is 8+ years of mechanical automation design.
  - Mistake: the Formlabs entry-level Mechanical Engineer was marked "not relevant", although Samwise holds a
    mechanical engineering degree and held a mechanical engineering role.
- **Questions:**
  - Databricks citizenship and Secret clearance: legitimate.
  - Figure AI (travel 20%): should have been a skip, because "Expert at GD&T" was also unestablished.
  - Pinterest AI-review: a general ability that the AI-assisted development evidence arguably meets.
  - Pinterest Data Analytics Engineer II (orchestration): questionable, since the 2-year requirement is also open.
  - These are proposed corrections only; nothing was applied.
- **False exclusions (H):** both batches were screened before any evidence was loaded. Every data-science,
  analytics and IT title was set aside as "a different occupation" (for example Data Scientist at Cloudflare, Stripe
  and Zoox, Analytics Engineer at Reddit and Stripe, IT Engineer at Zipline), although Samwise's current role is
  Data Scientist and they were an IT administrator for 7 years.

## Defects found and fixed (offline; regression tests; not yet verified live)

| Found in | Defect | Fix |
|---|---|---|
| G | Rows could be shown and never judged (176 shown, 25 judged) | the next batch waits until every row has a verdict |
| G | "in the office… in-person… anywhere in the country" refused as a location condition | location pattern extended |
| H | "What You'll Bring" not a requirement heading; detached bullet marks; "What we look for" | parser fixed |
| H | A recommendation with no hard requirement recorded was accepted | refused |
| H | "about 5 requests left" at $0.2457 (14 requests then cost $0.109) | one reservation, then the largest recent actual cost |
| H | Titles screened without the candidate's roles | each batch and the opening state the roles, dates, occupations and degrees |

The brief allows one additional verification session after a fix, and H was that session. The H fixes have **not**
been run live; a third session needs Sathya's approval (the milestone has $0.686753 left).

## Session I (2026-11-30): authorized after the screening-context fix (`screening-2026-11-30`, commit `f06f325`)

`search-20261130T004042Z-408ca1`: one normal session with the $0.25 cap; $0.184595, 27 requests, $0 uncertain.
Stop: the model ended the search itself ("remaining budget too limited"), with about $0.065 of the session share
left. No ledger refusal occurred. The milestone total is $0.497842 and $0.502158 is unspent.

Offline checks run before it (SCRIPTED, software only): the real session-2 title screen
(`evals/discovery_coverage/session2_screen_replay.json`) was replayed. Its "different occupation" exclusions of
data, analytics, IT and ML titles are refused, unrelated contrast titles can still be set aside, and the
Formlabs-type "not relevant" skip is refused.

| Funnel stage | Count |
|---|---|
| Listings fetched | 10,550 |
| Screened by rules (U.S./unknown location) | 8,594 |
| Passed the rules | 1,173 |
| Shown to the model | 222 |
| **Titles judged by the model** | **170** (25 employers; the largest is 15%) |
| Investigate first / potentially relevant / clearly outside scope | 5 / 164 / 1 (the one exclusion is a non-U.S. location) |
| Earlier context-free exclusions screened again | 40 of 43, all potentially relevant; 2 read |
| Full postings investigated | 17 (9 employers) |
| Completed decisions | 11: 6 screening skips with a quoted required item, 5 full assessments |
| Supported eligible matches | **0** |
| Pending questions | 2 (Flexport Senior IT Systems Engineer: 3+ years of Mac/Windows endpoint management; Anduril Supplier Quality Data Analytics Engineer: travel 10%) |
| Held | 0 new (Zipline remains held) |

Screening titles cost $0.085 (7 requests), 46% of the session.

**Claude's inspection (separate from the Scout's record):**
- **10 of the 11 decisions rest on real posting requirements the records do not show:**
  - 8+ years as a data scientist;
  - active TS/SCI clearance plus 5+ years of SRE work;
  - GD&T, non-conformance work and test procedures;
  - 2+ years of machining;
  - 3+ years of C++/Python software development and a senior perception role;
  - interdisciplinary build-and-test process ownership;
  - ML-conference publications;
  - 5+ years of non-conformance dispositioning.
- **One mistake:** the Formlabs entry-level Mechanical Engineer, reopened because of the earlier "not relevant" skip,
  was skipped for "Include a portfolio with your application". That is an application instruction, not a
  qualification. The real open item is 3D CAD in SolidWorks/Onshape (Samwise's records show AutoCAD and 3D CAD in a
  student project).
- **Questions:** the Flexport endpoint question is a legitimate single ambiguity. The Anduril travel question is
  premature, because a named visualization platform (Tableau/Looker/Power BI) is also not shown.
- **Exclusions:** the title screen no longer excludes in-field roles. Only 1 of 170 was set aside, and correctly
  (non-U.S. location).

**Remaining failure: choosing what to read.**
- Title screening stopped separating prospects: 164 of 170 titles were "potentially relevant" and only 5 were
  "investigate first". Four of those five were ML or specialist hardware roles needing years or credentials the
  records don't show.
- 27 realistic, non-senior roles in Samwise's fields were marked potentially relevant but never read, for example:
  - IT: IT Engineer, IT Associate I/II, IT Support Engineer, IT Operations Engineer;
  - quality: Quality Engineer, Quality Engineer II, Supplier Quality Engineer, Manufacturing Quality Engineer;
  - Industrial Engineer;
  - analytics and systems: Analytics Engineer, Operations Systems Analyst;
  - Data Scientist at Stripe and Cloudflare.
- Because those jobs weren't investigated, zero matches cannot be attributed to the profile.
- Proposed next step (not implemented): rank investigation by whether the record plausibly meets the stated level
  (years per occupation from the summary against the title's level), and treat application instructions such as
  portfolios and cover letters as never qualifications.

## Sessions J and K (2026-11-30): investigating saved prospects, with no new title screening

Before these sessions two fixes went in (`0204b37`):
- **Application instructions** ("include a portfolio") are never qualifications, and the earlier Formlabs skip that
  rested on one was reopened.
- **SAVED PROSPECTS:** up to 40 already-screened, unread, in-field prospects without a seniority penalty, ranked by
  years in that field and then by rule score, appear in the opening message. New title batches wait until they are
  read.

| Session | Spend | Requests | Read | Decided | Stop |
|---|---|---|---|---|---|
| J `search-20261130T013321Z-219c66` | $0.064813 | 9 | 4 | 2 skips | software safeguard: a 374-character quote was resent 3× after the same refusal |
| K `search-20261130T014242Z-6340fc` (the one further session, after fix `c5c551b`) | $0.196982 | 27 | 24 (14 employers) | 10 | the model ended it with about $0.05 left (no ledger refusal) |

- No title batch was shown or judged in either session; the gate refused `next_candidates` four times.
- Milestone total: **$0.759637**, with $0 uncertain. $0.240363 is unspent, and no further session is authorized.

**Results:** 0 supported eligible matches, 1 held, 1 question, 10 skips. Fourteen postings were read in K but not
decided: Zipline IT Engineer, Scale AI IT Systems Engineer, Stripe IT Support Engineer, Stripe Analytics Engineer,
four quality-engineering roles, Formlabs Supply Chain Engineer and R&D Reliability/Test Engineer, two HelloFresh
operations roles, Redwood Reliability Engineer, and Palantir Forward Deployed Reliability Engineer.

**Claude's inspection (separate from the Scout's record):**

| Job | Scout's decision | The posting's requirement | Classification |
|---|---|---|---|
| Lucid Production Engineer, AD/ADAS | skip | 5+ years in automotive manufacturing, integration, diagnostics or quality | catalog mismatch |
| Anduril Senior Electro-Mechanical Mfg Engineer | skip | 8+ years in a relevant field (the record shows about 7) | catalog mismatch |
| Formlabs Materials Manufacturing Innovation Engineer | skip | 4+ years building manufacturing technology in chemicals, coatings, materials… | catalog mismatch |
| Anduril Materials and Process Engineer | skip | 2+ years in aerospace, defense or a related industry | catalog mismatch (borderline) |
| HelloFresh IT Manufacturing Operations Engineer | skip | Go back-end microservices experience | catalog mismatch |
| Reddit Analytics Engineer | skip | Airflow-type data workflows or front/back-end engineering; MPP database design | catalog mismatch |
| Fictiv Customer Quality Engineer | skip | fully conversant in GD&T | catalog mismatch |
| Anduril Mechanical Engineer and Senior Mechanical Engineer, Production | skip | U.S. Person status | **assessment error**: unknown legal status should attach to the pending U.S.-person question, not be a skip |
| Anduril Senior Supply Chain Mfg Engineer | skip | travel 50% | **assessment error**: travel is unknown, not absent (a question, not a skip) |
| Anduril Mfg Engineer, Dive-XL | question (clearance) | GD&T (ASME Y14.5) and 3D CAD were also unmet | **assessment error**: should have been a skip |
| DoorDash Associate Manager, Retail Strategy & Ops | held | degree support quoted "completed 2015" without the line naming the B.S. | **software error** (fixed offline after K, not re-run) |
| Relativity Mfg Engineer (J) | none recorded | GD&T not shown; the long quote was refused | software stop (fixed); it would not have been supported |

DoorDash is the one plausible match the records appear to support:
- a completed B.S. (edu-03);
- 4–6+ years of experience (job-02, 2017–2024);
- operating experience in a small manufacturer and e-commerce business;
- SQL, Excel and AI tools (job-01, job-02, projects).

It is held, not shown as a match. Its degree support fails only because the software reads the quoted line and not
the record heading. That check now accepts a cited record's heading for credentials, but no session has re-run it.
A targeted recheck would record a fresh decision.

## Fit policy `fit-2026-11-30`: targeted reassessments and the authorized preparation (2026-11-30)

**Policy change (`2c946ac`):**
- Job fit is separate from document truthfulness. A match is strong, reasonable or stretch.
- Ordinary unmet requirements are disclosed gaps, never marked met.
- What still blocks a match and preparation:
  - a legal or licensing prerequisite that is unknown or contradicted (unknown means a question, never inferred);
  - a "met" claim whose support was not shown;
  - a stated requirement not yet assessed.
- Unknown travel is "to confirm".
- The Judge accepts truthful gap framing.

**Targeted reassessments** (discovery authorization; account allowance unchanged at $2.686361):

| Run | Work | Spend | Result |
|---|---|---|---|
| `search-20261130T024651Z-27628e` | DoorDash recheck | $0.039320 | stopped: 3 refusals, one problem class each (fixed `25610e5`) |
| `search-20261130T025517Z-f0761f` | DoorDash recheck | $0.036427 | stopped: 3 → 2 → 1 problems while converging (fixed `3178497`) |
| `search-20261130T030358Z-f88e42` | DoorDash recheck | $0.038054 | **recommended (strong)** |
| `search-20261130T030426Z-2f01d0` | Anduril Senior Electro-Mechanical Mfg Engineer (7 vs 8+ years) | $0.017575 | question: clearance eligibility (was a skip) |
| `search-20261130T030438Z-ddc8ea` | Anduril Senior Supply Chain Mfg Engineer (travel) | $0.014541 | question: eligibility (was a skip on unknown travel) |
| `search-20261130T030451Z-f7c8cf` | read the saved prospects | $0.045699 | 4 read, 0 decided; stopped by the allowance (needed up to $0.0541, $0.0487 left) |

Discovery authorization: **$0.951253 of $1.00**, with $0 uncertain. The $0.048747 left can't fund a request.

**Claude's inspection of DoorDash** (separate from the Scout):
- Supported:
  - 4–6+ years of experience (job-02, 2017–2024, plus job-03);
  - the completed B.S. (edu-03 heading and its "completed 2015");
  - SQL, Excel and AI tools (job-01, job-02, proj-06, skill-06);
  - 2+ years of building and scaling in an operational setting (the bottling line).
- "Operating experience at a startup, tech company or retailer" is shown only indirectly: a small beverage
  manufacturer that also ran e-commerce sites.
- My label would be **reasonable**, not strong. It is a supported, worthwhile opportunity.

**Preparation** (separate $0.25 authorization; the allowance was raised once from $2.686361 to $2.887614, the ledger
total plus $0.25):
- The first launch failed before any request ($0): the recheck-recorded brief had no source, so the posting was looked
  up as a fixture file. Fixed in `bf04689`; the release-time availability check is kept.
- `prep-20261130T031524Z-84428e`: **stopped after 12 Preparer requests ($0.131780)**, with 0 Judge requests and no
  package. Each evidence-plan revision listed only new line decisions and replaced the whole plan, so the plan was
  never complete. That caused three refusals in a row.
- The plan was fixed offline: a revision now builds on the latest plan. Not re-run (no automatic restart).
- Drafts kept, unreleased: `resume-v1`, `resume-v2`, `cover_letter-v1`.
- The free baseline (`baseline-rules-2026-11-30b`) was generated. The comparison was not run (no finished pair).
- Preparation authorization: $0.131780 of $0.25 spent, $0.118220 unspent.

## Discovery list (2026-11-30): $2.00 authorization, 4 normal sessions

**Authorization:** $2.00 from a ledger total of $2.769394. It replaced the $0.048747 remainder. The account allowance
was raised once, from $2.887614 to $4.769394, and is recorded. Each session had the standard $0.25 discovery share.
No title screening was done (saved prospects and earlier near-miss skips first), and no preparation.

| Session | Run | Spend | Requests | Decided | Active after |
|---|---|---|---|---|---|
| 1 | `search-20261130T034744Z-ffef8f` | $0.202846 | 25 | 3 recommended, 2 held, 1 skipped | 4 |
| 2 | `search-20261130T035003Z-ff52aa` | $0.108381 | 15 | 1 held, 1 question, 2 skipped | 4 |
| 3 | `search-20261130T035119Z-b36d33` | $0.211653 | 29 | 4 recommended, 2 held, 4 skipped | 9 |
| 4 | `search-20261130T035323Z-d175ad` | $0.049577 | 6 | 1 recommended, 1 question | 10 |
| **Total** | 4 sessions | **$0.572457** | 75 | | |

- Uncertain spend: $0. $1.427543 of the $2.00 is unspent and won't be used.
- The last session stopped on reaching the target.

**Current-state fixes made after inspection, with no new model calls:**
- A "met" claim whose quoted support did not show it is rejected as a claim. It becomes not established, marked
  "support not shown", and is disclosed as a gap, never treated as met. The job stays worth considering. This
  returned four held jobs to the list.
- A recommendation whose posting requirements could not be identified (Fictiv IT Operations Engineer) is held for
  review in Jobs and in the preparation gate.

**Samwise's active opportunities (13):**

| Fit shown | Job | Employer | Important gaps (posting's required wording, not shown by the records) |
|---|---|---|---|
| Strong | Associate Manager, New Verticals – Retail Strategy & Ops | DoorDash | none recorded |
| Strong | Associate Manager, New Verticals – Grocery Merchant Strategy & Ops | DoorDash | none recorded |
| Strong | Associate Manager, New Verticals – Convenience Strategy & Ops | DoorDash | none recorded |
| Strong | Associate, DashMart – Supply Chain Profitability Strategy & Ops | DoorDash | none recorded |
| Strong | Procedures & Quality Associate – Pilot Support Team | Figure AI | none recorded |
| Strong | Quality Associate | HelloFresh | none recorded |
| Reasonable | Associate Manager, Digital Ordering – Strategy & Operations | DoorDash | none recorded |
| Reasonable | Associate Manager, Marketplace – Restaurant Growth Strategy & Ops | DoorDash | 4–6+ years in a problem-solving role (consulting, tech, banking), support not shown |
| Reasonable | IT Support Engineer | Stripe | hands-on SaaS administration at scale; automation scripting |
| Reasonable | Industrial Engineer | Zipline | time studies; several items claimed without quoted support |
| Reasonable | Hardware Reliability Engineer | Zipline | safety-critical electromechanical validation; DFMEA/accelerated-life methods |
| Reasonable | Manufacturing Engineer | Figure AI | MES experience; equipment specification (support not shown) |
| Reasonable | Production Associate, Energy | Redwood Materials | on-site abilities (forklift certification through training, lifting) |

**Held:** Fictiv IT Operations Engineer (requirements not identified) and Zipline Lead Mechanical Engineer (earlier
correction).

**Questions:** two new eligibility questions were asked during these sessions. Pending eligibility questions total 13.

**Claude's inspection (separate from the Scout):**
- The DoorDash strategy and operations "strong" labels are generous. The records support analytics, SQL, Excel and
  7 years of operations work. "Startup, tech company or retailer" experience is indirect, so I'd call most of them
  reasonable.
- Six of the 13 are similar DoorDash roles, which are distinct postings.
- The Industrial Engineer entry lists "spreadsheet and data-analysis skills" as a gap although the records show both,
  an understatement in the Scout's assessment.
- No recommendation claims a qualification the records lack; unsupported claims are shown as gaps.
- No stretch category was assigned in these sessions.
