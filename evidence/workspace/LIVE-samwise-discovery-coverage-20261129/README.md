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
