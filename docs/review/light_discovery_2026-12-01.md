# Discovery architecture: find first, verify at preparation (2026-12-01)

Policy `discovery-2026-12-01` (`aiapply/scout/light.py`). Spending authorization for this task: **$2.00 additional**,
from a starting ledger total of **$6.515421**. Spent: **$0.362661** (known), **$0 uncertain**, 0 open reservations.
Ending ledger total: **$6.878082**. The application allowance is unchanged at $13.602082 ($6.724 left). The `sathya` account is
unchanged ($4.275157 used); `demo-test` went from $2.240264 to $2.602924. Paid execution stays ON for the normal app.

## 1. What discovery no longer does

- It no longer assesses every hard requirement with quoted support before a job can be shown. Discovery decisions carry
  `assessment_level: "discovery"` and `requirements: []`, plus an `assessment_note` saying so. No requirement is labelled "met".
- No per-requirement quote checks, support reminders, qualifier reminders or "requirement not assessed" holds apply to a
  discovery match.
- It no longer runs one model round-trip per posting (`read_posting` then `recommend_posting`). `next_prospects` hands the
  Scout up to 6 postings, already fetched, as compact views. `record_decisions` takes a batch of recommend/skip/ask
  decisions with a short reason, record IDs, apparent gaps and items to confirm.
- It no longer asks the model to find travel and legal conditions. Software finds them in required lines
  (`light.conditions`) and asks about them in the posting's own words.
- Software no longer calls the model when one of these is true:
  - the next batch is deterministic;
  - a posting can't be read (software skip);
  - a recommendation goes past the target (it stays in the backlog, not resubmitted later);
  - an unambiguous scoped "Yes" covers the only open condition (applied by software, `answer applied (no model call)`).

The detailed workflow (`discovery_mode = detailed`) is kept for the scripted regression fixtures and historical runs. All
earlier assessments, corrections and Why this result? views are unchanged.

## 2. What is verified where

| | Discovery (light) | Preparation (unchanged) |
|---|---|---|
| Relevance and fit label | Model estimate (strong / reasonable / stretch) with reason and record IDs; "strong" with apparent gaps is recorded as "reasonable" | n/a |
| Record IDs cited | must exist in the profile | every claim's line refs must resolve and match the evidence plan |
| Requirements | not assessed one by one (shown as "Discovery assessment (an estimate…)") | evidence plan, citations, Judge review of each claim |
| Travel / legal conditions | found by software in required lines; asked or matched to a saved answer of sufficient scope | Judge checks claims; answers are cited with their question |
| Unsupported claims | none are made (no "met") | blocked by plan/citation checks and the Judge before release |

The Preparer receives the discovery brief, the full posting and its listing metadata at handoff (`handoff_level =
"discovery"` in the live trace).

## 3. Scout model comparison

See `evals/scout_models_2026-12-01/RESULTS.md`. These were frozen real postings, labelled by Claude before any run, with a
holdout group, and the Preparer and Judge were unchanged. Models compared: gpt-5.4-mini (current), gpt-5.6-luna and
gpt-6-luna. gpt-5.4-nano was not tested because its model page marks it deprecated. **Winner: gpt-5.6-luna.** It
matched all 59 labelled decisions in its five runs, holdout included, at about a quarter of gpt-5.4-mini's cost.
gpt-6-luna skipped plausible roles for ordinary gaps and never surfaced the travel jobs. gpt-5.4-mini finished early
with postings unread. There is no automatic fallback model.

## 4. Fresh-start live results (demo-test account, real boards, gpt-5.6-luna)

| Run | Click | Requests | Cost | Time | Active matches | Questions | Skips |
|---|---|---|---|---|---|---|---|
| Samwise L1 (first version) | fresh | 6 | $0.009105 | 68 s | 10 | 4 | 3 |
| Samwise L1c (final selection) | fresh | 4 | $0.005502 | 41 s | **10** | 2 | 0 |
| Renata L2 | fresh | 4 | $0.006128 | 43 s | **10** | 1 | 0 |
| Samwise L3 (after dismissing 3) | refill | 4 | $0.006035 | 46 s | 7 → **10** | +1 | 5 |

**10 was reached from one fresh click for both candidates.** The refill click added three different jobs. The dismissed
jobs were not rediscovered, nothing earlier was decided again and the list had no duplicates.

Earlier detailed-workflow comparison (no rerun): about $0.043 and 6 requests per match, and one click did not reach 10.

L1 had 7 of its 10 matches in data science while Samwise's IT, analytics and operations roles never came up. Prospects
are now taken round-robin across occupation groups from the best-ranked 90 (`light.varied`, at most 2 per employer).
The final L1c list spans data science, analytics engineering, IT systems, reliability, manufacturing, mechanical and
strategy/operations across 8 employers.

## 5. Travel behaviour

- Reversed: a required travel line with no covering saved answer becomes a clear question in the posting's words, e.g.
  "This job states: “Ability to travel up to 10% of the time.” Are you willing and able to travel as stated?".
  Driver's licences and other unrelated facts are never used.
- A saved answer covers the question only when its scope is sufficient. A travel percentage must be at least the
  posting's; "eligible to obtain clearance" does not cover "currently holds"; TS/SCI needs a TS/SCI answer. The same
  check runs for recommendations, skips, holds and `ask_candidate`.
- Live L4 used the labelled synthetic test answer "Yes" in demo-test only. The Anduril Supplier Quality Data Analytics
  Engineer job moved to Matches as reasonable, with its 4 ordinary gaps still disclosed. That took 0 requests, $0 and
  0.07 s, and was recorded as a correction with source "answer applied (no model call)". A hedged or partial answer
  goes to the model recheck and is not re-asked (offline test).

## 6. Coverage

On the 39 boards before this change there were 8,571 U.S./unknown-location listings. Anduril held 29.0% of them and the
top 5 employers 51.4%. IT/systems administration had 95 non-intern listings and data/analytics 295. Five verified
boards were added (Waymo, Okta, Airbnb, Sila Nanotechnologies, Mercury), adding 631 U.S. listings:

- business ops: +57
- data/analytics: +36
- quality: +25
- supply chain: +18
- IT: +9
- manufacturing: +7

Anduril's share falls to 27.0%. Dropbox, Duolingo, Asana and Toast were checked and left out for low gain in these
families. IT administration remains thin; the real gap is that few Greenhouse/Lever employers post such roles.

## 7. Preparation from a discovery match (live)

- Attempt 1 (`prep-20261201T055513Z-8e889c`, $0.116582, 19 requests) stopped at 16 steps:
  - the Preparer reviewed an unrendered résumé revision, which came back CLEAR;
  - the queue then refused it because it had never been rendered.
  - **Fixed:** `request_review` refuses, with no Judge call, a revision whose earlier version was rendered but which itself has not been rendered since saving. A test covers it.
- Attempt 2 (`prep-20261201T055958Z-f77730`, $0.097409, 14 requests): **QUEUED**. Judge CLEAR on the first review; the
  rule-based résumé and letter are also available.
- The comparison came back **invalid**. The rule-based résumé had printed the labelled synthetic travel answer as a line
  of content. **Fixed:** baseline rules `baseline-rules-2026-12-01` never render answers to travel or eligibility
  questions, and judge a labelled test answer on its own words, so a bare "Yes" is not rendered. Tests cover it.
  The live comparison was not rerun.
- Judge feedback acted on: not exercised this time (first review CLEAR). It is covered by the scripted tests and by the
  earlier live example `prep-20261127T010203Z-d6de3b`.

## 8. Verification

- Offline: `tests/test_light_discovery.py` (decisions, conditions, scoped yes, variety, label rule, service flow:
  click → answer applied with 0 provider calls → preparation queued with a discovery brief; hedged answer → model
  recheck without re-asking; second click without repeats; rule-based conditions) and `tests/test_judge.py` (unrendered
  revision). Full suite: see CLAUDE.md.
- Browser (a copy of the data, paid OFF, Chrome): desktop 12/12 and phone 7/7. Checked:
  - Jobs matches;
  - questions in the posting's words;
  - "Discovery assessment (an estimate…)" in All checked;
  - Why this result? with decision history "answer applied (no model call)";
  - the Scout light stages;
  - the match detail with "Why it may fit" and apparent gaps;
  - the prepared job;
  - clearing to a fresh start, with spending kept and Renata unaffected.
- The decision-history panel now also appears when a single run's decision was later changed by a recorded correction.

## Remaining defects and next steps

- Fit labels are estimates and can be generous (several "reasonable" labels carry 5 apparent gaps). The Zoox
  "Contract Student Worker" role recommended in L1 shows that intern or student roles are not filtered for experienced
  candidates. Both are disclosed as estimates, and detailed checking happens at preparation.
- The live comparison after the baseline fix and a live Judge revision of a discovery match were not exercised.
- Labels for the model comparison were written by Claude. Independent human labels are still needed for the formal
  evaluation.
- Next test steps:
  1. one normal click in the 8501 app for a new candidate;
  2. prepare a stretch match to see a Judge revision;
  3. rerun the comparison on a package without test answers.
