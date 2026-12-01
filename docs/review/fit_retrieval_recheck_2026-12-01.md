# Discovery, fit policy and answered-job rechecks (2026-12-01)

Task limit: $2.00 of the remaining shared allowance (ledger total $5.332681 at the start). Spent **$1.182740 over 169
requests, $0 uncertain**, 0 open reservations. Incident: INC-015. Evidence: `evidence/workspace/LIVE-fit-retrieval-20261201/`.
Offline evaluation data: `evals/retrieval_2026-12-01/`.

## 1. Why Zipline "Mechanical Engineer, Production Test" was excluded after the answer

From the recorded runs in Sathya's account (nothing was rerun to diagnose it):

1. Search `search-20261201T004143Z-c12377` assessed it with 9 items: 4 required items met (degree, production
   improvements, vendor coordination, traits), 2 location items covered by the U.S.-wide preference, and 3 ordinary
   gaps (2+ years building production test systems, instrumentation/PCBA, embedded interfaces). The Scout then asked
   about travel ("up to 15%") instead of recommending with travel to confirm.
2. The answer "Yes, I am willing to travel." was supplied to the recheck `search-20261201T004556Z-8e605f` with its full
   question, and cited.
3. **The recheck ran under a different, older instruction text.** A targeted recheck has no candidate pool, so it used
   `LIVE_DISCOVERY_INSTRUCTIONS`, which still said "Skip clear minimum-qualification mismatches (for example ... years
   of experience the evidence does not establish)" and "never cite [answers] as refs". The search itself had used the
   current fit policy (ordinary gaps are disclosed; stretch matches are allowed).
4. The recheck rebuilt the assessment from 3 items (the earlier 9 were not supplied to it), cited the travel answer for
   the manufacturing-floor item (a scope error; skips were not checked for answer scope), and skipped the job for the
   "core minimum qualification" gap, which the current policy treats as a disclosed gap. Two of its three requests were
   that skip (one refused only for a status label, "met" instead of "candidate_confirmed").

Databricks became a match because its remaining items happened to be met; the same old text applied to it.

## 2. What changed

**One fit policy (`aiapply/scout/agent.py`).** `FIT_AND_EVIDENCE_RULES` is shared by the pool search and by every
poolless session (targeted rechecks included); the old strict screening text is gone. Skip means no credible
connection or a contradicted eligibility prerequisite; an unmet core requirement in the candidate's own or a
neighbouring field is a stretch gap. Expected degrees are described as expected. Unknown travel is "to confirm" and
needs no question (`ask_candidate` refuses travel-only questions). A skip whose own assessment shows two or more
required items met gets one reminder from that assessment; the Scout's second choice stands.

**Targeted rechecks (`aiapply/live.py`).** The recheck receives the job's saved assessment (listed in its note and kept
in its draft); the Scout restates only what changes; items it does not restate are kept. The question and answer are
read together ("a plain yes accepts what the question states"). After the recheck, the Jobs message says what the
answer confirmed, what still stands in the way, and which items changed (`recheck_explanation`). A clearance held now
is not shown by eligibility to obtain one (live case, below).

**Avoidable refusals (`aiapply/scout/tools.py`, `support.py`).** Measured in six earlier runs: refused or repeated
actions were 36% of spend. Now:
- corrections and rechecks may restate only the changed items (merged with the last attempt or the saved assessment);
- exact quotes are accepted at any length up to 1,200 characters; a near-exact quote (ratio >= 0.85 to one record line,
  or a quote that starts with the record heading) is repaired to the record's own wording;
- the cited records are read in full for qualifiers; a qualifier they still do not show is recorded at once as a
  disclosed gap (`not_established`, `support_not_shown`), never as met; only a legal prerequisite keeps its reminder
  and then needs a question;
- a second contract problem for the same posting records the item as not shown instead of a further refusal;
- requirements the assessment left out are added as "not assessed" (a gap, travel to confirm, a location condition
  accepted by the U.S.-wide preference) instead of a refusal;
- label rules applied without a refusal: "strong" with a gap -> reasonable; "met" citing only an answer ->
  candidate_confirmed; "candidate_confirmed" citing an unanswered question -> not_established; bare record IDs are
  qualified; a posting ID missing its board resolves when exactly one posting matches; an alternative not copied from
  the requirement is dropped;
- an accepted recommendation sent again changes nothing ("already recommended (unchanged)");
- `next_candidates` answers with the saved prospects (it refused); a few unscreened rows return to the pool;
- `review_assessment` returns the refused draft; refusal results list the finalists not yet decided.

**Cut-off responses.** Recovery from `max_output_tokens` (INC-014) now names a detected repetition loop (live: an
`ask_candidate` listed the same evidence references until the cap) and asks for only what the decision needs.

**Retrieval before paid assessment (`aiapply/sources/retrieval.py`, `pool.py`, `adapters.py`, `http.py`).** Greenhouse
listings are downloaded once with descriptions (gzip, a 64 MB cap, one at a time) only to compute each posting's term
counts and a few rule-extracted facts; the text itself is not kept (descriptions are still fetched when the Scout reads
a posting). BM25 over each posting's requirement and duty lines against the whole profile (roles, skills, projects,
degrees; employer, school and city names excluded) is a tie-breaker for title matches (up to 1.5 points) and admits
listings whose title names no profile term (up to 4 points, below strong title matches); every level, internship and
domain rule still applies. Rows show `posting_states` (a clearance, citizenship or export control, the most years
asked). Cached by board download (retrieval terms) and profile version (query); a cache saved by an older version is
downloaded again. Measured refresh: 10,528 postings, 22-34 s, Python peak 229 MB, cache 27 MB.
Not added: a BGE-style embedding model (fastembed + onnxruntime + model, about 130 MB, minutes of CPU per refresh on
the 1 GB shared-CPU machine) and LSA; BM25 needs no download or new dependency.

Title screening accepts compact lists (`investigate_first`, `potentially_relevant`); a reason is needed only for an
exclusion.

**Results and reasons in the UI (`streamlit_app.py`, `aiapply/story.py`).** Jobs -> **All checked**: every job the Scout
checked for the profile across searches and rechecks, with its current status, a filter, its reason, and **Why this
result?** (also on each match and waiting job), which opens the Scout page at the run that produced the current
assessment with the job selected. The Scout page separates "a job checked in this run" from all current jobs, shows
**Decisions about this job over time** (each run's decision, then "Now: ..." including recorded corrections), and a
recheck says it was given the saved posting and assessment (no board searched). Refused steps read "Refused for <job>:
<kind> — <specific reason>. Recovered / Not resolved in this run." with the exact recorded message under **Details**.

**Other inconsistencies.** "Extensive/several/many years" is a years qualifier (a 2026 role does not show "extensive
years"). "(Python preferred)" inside a required item no longer marks the whole item preferred (one clause-scoped rule
for the display). A recheck no longer reports "collected from job boards, 0 read". The preparation label uses the job's
own search allowance (it used the latest search's) and says which limit it is: what remains of the $0.50 search-plus-
application allowance, or a further application's $0.25. No limit was changed.

## 3. Where the money went

Six earlier runs (Sathya's two searches and two rechecks, and two verification searches; first-request cut-off of
INC-014 excluded):

| Category | Requests | Cost | Share |
|---|---|---|---|
| Screening / ranking | 13 | $0.111710 | 16.1% |
| Reading postings | 25 | $0.097419 | 14.1% |
| Evidence lookups | 8 | $0.030746 | 4.4% |
| Accepted assessments | 9 | $0.110650 | 16.0% |
| Questions | 7 | $0.050201 | 7.2% |
| Rechecks | 4 | $0.023663 | 3.4% |
| **Refused or repeated** | 23 | **$0.249294** | **36.0%** |
| Duplicate recommendations | 2 | $0.015630 | 2.3% |

Refused or repeated actions, per fresh-start search in this task: 26.9% (F1, before the second round of fixes), 40.2%
(F2), 30.7% (F3), **6.1% (F8, final code)**. Actual charges are per request; each request first reserves a conservative
upper bound (about $0.035-0.06 here) against the search's $0.25 share, which is why a search stops with a few cents of
its share unused.

## 4. Fresh-start results (live, isolated `demo-test` account, unchanged built-in Samwise profile)

| Click | Code | Cost | Time | Result |
|---|---|---|---|---|
| F1 (fresh start) | first fixes | $0.190369 | 181 s | 1 match (Nuro, reasonable), 2 eligibility questions |
| F2 | + quote repair, soft qualifiers | $0.191252 | 146 s | +3 matches (Zipline Production Test, Zipline Lead ME, Anduril Process Eng), 3 questions, 4 skips |
| F3 | + not-assessed items, saved prospects | $0.187856 | 149 s | +6 matches: DoorDash S&O (strong), Flexport IT Systems, Stripe Analytics Eng, Databricks Automation, Pinterest Data Analytics Eng, Zipline Hardware Reliability (stretch); **10 active** |
| F8 (fresh start again) | final | $0.213294 | 159 s | 5 matches (Stripe DS, Zoox DS, Reddit Sr DS, Stripe ML Eng stretch, Zoox DS V&V stretch), 1 held, 1 question, 2 skips |
| F7 Renata (fresh start) | before the loop fix | $0.174081 | 166 s | 3 matches (DoorDash capacity planning, strong; Relativity, Anduril inventory supervisor), 1 question; stopped after a looping response was cut off twice ($0.071) |

Fit categories across the matches: strong, reasonable and stretch, each with disclosed gaps and travel to confirm.
Employers across Samwise's 10: Zipline, Anduril, DoorDash, Flexport, Stripe, Databricks, Pinterest, Nuro.

**One $0.25 click did not reach 10.** The best click added 6; the final fresh-start click found 5. The remaining
bottleneck is the number of paid requests per match: F8 used 31 requests for 5 matches (about 6 per match), and each
request carries about 20,000 tokens of mostly cached input (about $0.003 even with a short answer). Screening (9
requests, 32%) and full assessments (6, 32%) dominate; refusals are now 6%. Reaching 10 in one click would need roughly
half the requests per match (for example fewer title-screening rounds once ranking is trusted, or several assessments
per request).

**Repeated searches progress without duplicates.** In F2, F3 and the refill: 0 postings decided again, 0 read again,
0 duplicates in the list, every earlier job kept. Dismissed jobs were not rediscovered by the refill; a full clearing
removed every job, run, answer, application and dismissal while keeping all spending records.

**Rechecks with labelled fictional test answers (F4).** "Are you a U.S. person?" -> Anduril Prototype Manufacturing
Engineer became a reasonable match; the message listed two items that changed from met to not shown. A clearance answer
("eligible to obtain and maintain") was cited for "Currently possesses ... an active Secret clearance": an overstatement.
Fixed offline (current-clearance scope rule) and recorded as audited correction 2 in `demo-test` (the job is on hold).

**Dismiss, refill, restore (F6).** At 10 the click was refused with 0 requests; after dismissing two, one click
($0.052712) added two matches (a distinct Flexport opening and Zipline IT Engineer); restoring both made 12.

**Preparation (F5).** Zipline Mechanical Engineer, Production Test (reasonable): queued, 14 requests, $0.116130; the
Judge's first review was invalid, the second clear; the comparison preferred AI Apply for both documents. The documents
make no test-system claim.

## 5. Retrieval comparison (offline, board snapshot of 2026-12-01)

| Measure (Samwise) | Title-only | Title + text (shipped) |
|---|---|---|
| Listings in the pool | 1,177 | 2,244 |
| Plausible in the first 40 / 80 offered (Claude's labels, 123 labelled) | 33/40, 58/80 | 31/39, 56/80 (+1 labelled after) |
| Median offer position of jobs a live Scout recommended (9) | 67 | 56 |

For Renata and Dana the front of the list is essentially unchanged (recommended jobs 136.5 -> 139.5 and 31 -> 32);
pools grow by about half. The first 80 are not measurably better on these labels; text relevance mostly helps recall
and tie-breaking, and listing facts let the Scout see clearance and years before reading. A larger text weight
(6 points) pushed held IT roles down (IT Support Engineer 67 -> 110) because Samwise's profile is mostly data-science
coursework, so it was not shipped.

## 6. Verification

- Offline: new `tests/test_fit_recheck.py` (recorded cases), `tests/test_retrieval.py`, additions to
  `tests/test_output_limit.py`; updated tests that encoded the old refusals. Full suite: **691 tests, OK**.
- Browser (Chrome, Playwright) on a copy of the data (paid off, no key, password changed on the copy only):
  desktop **19/19** (All checked and its filters, Why this result? to the right run and job, decision history with the
  correction, recheck caption, refusal lines with details, run vs current jobs, dismiss and restore, clear all jobs,
  delete history and memory, fresh start, spending kept, Renata unaffected); phone width **5/5**.
- Live (above): 7 searches/rechecks/refill, 1 preparation, all in the isolated `demo-test` account.

## 7. Remaining defects

- **"Met" from adjacent evidence.** F2 marked "2+ years building production test systems" and "instrumentation ...
  PCBA debug" met from QuickBooks, facility-layout and HVAC lines. Software checks quotes and named qualifiers, not
  whether adjacent work amounts to the requirement. Corrected in `demo-test` (corrections 3-4); the Zipline job keeps
  its recorded "reasonable" label with three disclosed gaps. Live fit labels can be generous (a Reddit "Senior Data
  Scientist" was recommended as reasonable for under a year of data-science work).
- One click yields about 5 matches, not 10 (section 4).
- The loop recovery note is verified offline only.
- Answer scope on skips: a skip is not checked for answer scope (the Zipline recheck cited the travel answer for a
  floor-experience item).
- Defense postings still produce clearance and U.S.-person questions; they are genuine eligibility prerequisites.
- Retrieval improves recall more than precision (section 5).
