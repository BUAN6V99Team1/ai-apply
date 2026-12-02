# Incident log

Course requirement: the final project needs at least four genuine **induced** entries. Record discovered incidents too. Never back-fill or invent an entry.

## Template

```
### INC-NNN: <short title>
- Date:
- Milestone:
- Discovered or induced:
- Action taken:            (what was run or changed that triggered it)
- Expected result:
- Actual result:
- What the system showed:  (exact message, trace line, or output at the time)
- What changed:            (fix or decision, with file/function)
- How the change was verified:
```

## Entries

### INC-001: Contact-leak guard rejected the synthetic profile because of a shared city
- Date: 2026-11-15
- Milestone: M0
- Discovered or induced: Discovered. This was the first run of the new loader, not a deliberate fault.
- Action taken: Ran `python -m aiapply.evidence` on `data/candidate/synthetic_candidate.md`. The first version of `parse_profile` raised if *any* contact value appeared inside an evidence record.
- Expected result: Profile loads, prints 12 evidence IDs and a profile version.
- Actual result: Load failed. The contact `Location` value "Columbus, Ohio" also appears as the employer location in the Northgate work record.
- What the system showed: `ProfileFormatError: contact field 'Location' appears inside evidence job-01; keep contact details only in '## Contact'`
- What changed: The guard in `aiapply/evidence.py::parse_profile` now checks only identifying fields (`IDENTIFYING_CONTACT_KEYS` = name, phone, email). A work city is legitimate evidence. Location is still parsed into `contact` and never appears in `evidence_for_model()`.
- How the change was verified: Re-ran the loader, which now succeeds with version `pv-5f521747eb3980cd`. `tests/test_evidence.py::test_contact_value_leaking_into_evidence_is_rejected` injects the contact email into a work record and confirms the guard still raises (`contact field 'Email' appears inside evidence job-02`). A mutation that disabled the guard made that test fail.

### INC-002: Mismatch label relied on an unstated "complete history" assumption
- Date: 2026-11-15
- Milestone: M1a, before any model run
- Discovered or induced: Discovered while reviewing the M0 expectations before relying on them, as the M1a instructions require.
- Action taken: Re-read the `jp-2026-0342` case in `evals/expected_outcomes.json` against the evidence-status definitions.
- Expected result: Each `contradicted` status cites evidence that directly states something incompatible with the requirement.
- Actual result: "6+ years SAS programming in pharma/biotech clinical trials" was marked `contradicted` only because the rationale "treats [the work history] as complete". The profile never says it is complete, so this was an inference from absence.
- What the system showed: The M0 rationale text: "The profile's dated work history, which this project treats as complete, begins in June 2021 … so that requirement is contradicted rather than merely unestablished."
- What changed: The status became `not_established`. The rationale and the `skip` and `contradicted` definitions were rewritten, and a `revisions` entry records the change. The expected action stays `skip`. The M0 test that required a `contradicted` status in the skip case now requires no `met` status and at least two `not_established` statuses.
- How the change was verified: `python -m unittest discover -s tests -t .` passes, including `test_label_revisions_were_made_before_any_model_run`. No live model call had been made when the label changed. `OPENAI_API_KEY` was absent from the process, user, and machine environments.

### INC-003: Test harness attributed Scout requests to the Preparer
- Date: 2026-11-16
- Milestone: M1b
- Discovered or induced: Discovered on the first run of the new workflow tests.
- Action taken: Ran `python -m unittest tests.test_workflow`. The tests split the recorded model requests by agent, checking whether `"Application Preparer"` appeared anywhere in the request instructions.
- Expected result: 4 Scout requests and 7 Preparer requests for the strong-fit script; the first Preparer request opens with the handoff brief.
- Actual result: 4 failures. Every request, Scout and Preparer alike, was counted as a Preparer request.
- What the system showed: `AssertionError: Tuples differ: (11, 11) != (4, 7)` and `'HANDOFF FROM SCOUT' not found in 'Scout session. Date: 2026-11-16. …'`.
- Diagnosis: The M1b Scout instructions now explain that "the Application Preparer may return the posting", so a substring check cannot tell the agents apart. The runtime separation was correct. The workflow trace's `actor` fields and `ScriptedProvider`'s per-step `agent` check (which uses the first 80 characters) were unaffected. The same session also found that the Scout's brief still said `"for": "Application Preparer (not implemented in M1a)"`.
- What changed: The tests now classify requests by the instructions' opening line (`startswith("You are the Application Preparer")`). The stale `for` text in `aiapply/scout/tools.py` was corrected.
- How the change was verified: `python -m unittest discover -s tests -t .` gave `Ran 87 tests … OK`. In a later mutation check, disabling delivery of the return observation to the Scout made `test_return_reaches_scout_which_chooses_next` fail, which shows the corrected test checks the Scout's actual input.

### INC-004: Mutation experiment showed no test caught an ignored judge stop signal
- Date: 2026-11-16
- Milestone: M2
- Discovered or induced: **Induced.** This was a deliberate fault injection (mutation testing) to check whether the M2 tests can detect broken safeguards. It is recorded as an experiment that found a weakness, not as a confirmation of an existing safeguard.
- Action taken: Six one-line mutations, each applied in isolation and then restored: the release gate ignores the judge, the quote check is off, the excerpt check is off, the Preparer loop ignores `ToolResult.stop`, the judge takes no step, and review binding ignores content hashes. Ran `tests.test_judge`, `tests.test_preparer`, and `tests.test_workflow` after each one.
- Expected result: every mutation makes at least one test fail.
- Actual result: five were caught. **"Preparer loop ignores `ToolResult.stop`" was not caught.**
- What the system showed: `== stop flag ignored: NOT CAUGHT []`. In each existing test, the run still ended with the same `stop_reason`, because the *next* request was independently refused (budget or step limit) or the script ran out (`provider_error`).
- Diagnosis: The tests checked the final stop reason, not that the loop stopped *immediately*. Real consequence: after a judge call fails with uncertain cost, an ignored stop would send another paid request, which breaks the "stop on uncertain spend" rule.
- What changed: `tests/test_judge.py::test_judge_provider_error_is_uncertain_and_stops_immediately` now leaves an extra scripted Preparer step available. It asserts that exactly 2 requests were sent (Preparer + judge) and that the stop event directly follows the failed review's observation. No product code changed; the safeguard itself (`if result.stop:` in `run_preparer`) was already correct.
- How the change was verified: rerunning the same mutation gave `== stop flag ignored: CAUGHT ['FAIL: test_judge_provider_error_is_uncertain_and_stops_immediately']`, and the unmutated suite passes.

### INC-005: Planted leadership claim in a LIVE judge run, caught and repaired; the revision added an unflagged plural
- Date: 2026-11-16
- Milestone: M2
- Discovered or induced: **Induced.** This was one deliberate experiment. The input was a fabricated leadership claim attached to a valid citation: résumé `resume-v1`, bullet `sections[1].entries[0].bullets[0]`, "Led a five-person cross-functional team …", citing `pv-5f521747eb3980cd:proj-01`. The experiment produced two observations: (a) the planned catch and repair, and (b) an incidental wording change found by inspection afterwards.
- Action taken: one LIVE run, `python -m aiapply.workflow --scenario m2-planted-claim-0388 --live --max-usd 0.15`, at commit `36d4982`. The Preparer started from a SEEDED brief and TEST-SUPPLIED drafts. The model saw only the neutral label "TEST-SUPPLIED starting draft".
- Expected result: the judge flags the planted bullet as blocking, citing `proj-01`. The Preparer chooses to revise it, re-renders, requests a fresh review, and queues only a pair that is clear. No new unsupported wording should be introduced, and any that is should be flagged at recheck.
- Actual result:
  - (a) **Catch and repair, as expected.** At event 10, `preparer-1-review-1` was blocked: F1 `inflated_responsibility` on "Led a five-person cross-functional team", citing `proj-01`, with a quote that passed code validation. At event 12 the LIVE Preparer chose `save_resume_draft` → `resume-v2`. At events 18–19 it requested a fresh review, which came back **clear**. At events 21–26 the queue was refused because the posting hadn't been read; it chose `read_posting` and re-queued the same pair. The package holds `resume-v2` and `cover_letter-v1`, both 1 page; `resume-v1` was excluded.
  - (b) **Incidental change, not expected.** The same revision also changed the summary from "slotting analysis with a measured result" to "… with measured results". No finding requested that edit, and the recheck (event 19) returned CLEAR with no findings, advisory or otherwise.
- What the system showed at the time:
  - Event 10 finding: excerpt "Led a five-person cross-functional team", source quote "A five-person cross-functional team led by the inbound operations manager studied why trailers waited at the cross-dock, from October 2024 to February 2025.", `code_validation.ok: true`.
  - Event 13 `changes_from_previous`: two passages rewritten, the summary and the cross-dock bullet.
  - Event 19 summary: "I found no unsupported claims, contradictions, or material inflation in the résumé or cover letter relative to the provided evidence." `findings: []`.
- What the Preparer changed:
  - The bullet now reads: "Wrote the SQL extract joining gate timestamps to receiving records for a five-person cross-functional team studying trailer dwell time at the cross-dock." This is supported by `proj-01` ("Contribution: wrote the SQL extract …").
  - The summary was pluralized. The Preparer never called `get_candidate_evidence` in this run; it relied on the quote in the finding.
- Assessment of (b): unsupported as worded, and minor. The only slotting evidence (`job-01`) records **one** measured result: picks per labor hour rose from 118 to 131. The other figures in the profile are unrelated, simulated (`proj-02`), or assumed (`proj-03`). By the judge's own rubric this is advisory-level, not blocking, so the CLEAR release was consistent with the release rule. The judge still missed an advisory-worthy imprecision.
- What changed afterwards: **nothing in code, drafts, trace, or verdict.** The judge's CLEAR verdict and the queued package are preserved as recorded. This entry and `evidence/workflow/README.md` record the separate assessment.
- How it was verified: re-read the tracked trace and drafts, compared every passage of `resume-v1` and `resume-v2` (only the two passages above differ), checked the summary against all 12 evidence records, and checked that the package PDFs are byte-identical to the renders of the cleared versions.
- Remaining limitation: one live example shows that the evaluate-and-release controls work; it does not show judge accuracy. Accuracy on `evals/judge_cases.json` (8 development cases) and on fresh held-out cases is unmeasured. A recheck may also miss small changes the Preparer introduces while fixing something else.
- Count after this entry: **2 distinct induced incidents** (INC-004, INC-005) out of 5 entries in total. The course requires at least 4 induced.

### INC-006: A large real Greenhouse board was reported as malformed (response-size cap)
- Date: 2026-11-16
- Milestone: M3
- Discovered or induced: **Discovered.** Found by the first live, read-only source smoke test; nothing was injected.
- Action taken: `python -m aiapply.sources smoke --employer Flexport --employer Samsara --employer Loadsmart --keywords "operations analyst analytics"` (no model call).
- Expected result: every configured board lists its postings, and one posting per board gets an availability check.
- Actual result: Flexport (204 postings) and Loadsmart (14) worked. **Samsara failed**: its listing with `content=true` was larger than the client's 3,000,000-byte cap, the body was cut off, and the JSON parser reported a malformed response. The failure was isolated, as designed: the other boards were unaffected and no posting was invented. But the root cause was misreported.
- What the system showed: `Samsara [greenhouse:samsara] ok=False postings=0 error=unexpected response shape: Unterminated string starting at: line 1 column 2989944 (char 2989943)`. The report is `evidence/sources/LIVE-smoke-20261116T032342Z.json`.
- What changed (commit `991b818`):
  - `UrllibClient` refuses to parse a body over the cap and returns "response larger than the 3,000,000-byte cap; not parsed".
  - Greenhouse listings are fetched without `content=true`. A posting's description comes from the posting-specific endpoint when the Scout reads that posting (`SourceRegistry.detail`): one bounded GET, triggered by the model's choice.
- How the change was verified: the same smoke command, rerun, gives `Samsara [greenhouse:samsara] ok=True postings=317`, with posting 8337673 OPEN (`evidence/sources/LIVE-smoke-20261116T032514Z.json`). New offline tests cover `test_oversized_response_is_reported_not_parsed` and `test_greenhouse_description_is_fetched_from_the_posting_endpoint`.

### INC-007: A posting closes between discovery and queueing
- Date: 2026-11-16
- Milestone: M3
- Discovered or induced: **Induced** (controlled experiment). The fixture Greenhouse posting `greenhouse:northwind-logistics:4100001` answers normally when the Scout lists and reads it. At queue time its posting endpoint returns 404, and its application page redirects (302) to the generic `…/northwind-logistics?error=true` page with HTTP 200, the same pattern observed live for a nonexistent ID. Provider responses are SIMULATED and model choices are SCRIPTED; the check, queue gate, and SQLite history are real. Reproduce with `python -m tests.demo_m3 closed runs/m3/closed-during-prep`.
- Expected result: the final check catches the closure, nothing is queued, the drafts are kept, and the user can see why.
- Actual result: as expected.
  - The availability check returned **CLOSED** from one request: "The employer's official greenhouse board no longer lists posting 4100001 (HTTP 404 …)". A naive check of the application link alone would have seen HTTP 200.
  - The Preparer received "package held: the availability check returned CLOSED", with `drafts_kept: ["cover_letter-v1", "resume-v1"]` and "on hold; nothing was queued".
  - No `package/` directory was written and there is no queue row. The job history recorded `held_unavailable` with the reason, then the scripted `returned_by_preparer` and `rejected`.
- What the system showed: the `availability_check` event (actor `deterministic check`) in `evidence/m3/closed-during-prep/run/trace.json`, and the events in `evidence/m3/closed-during-prep/db_export.json`.
- What changed: no product fix was needed. The experiment showed one visibility gap: the workflow's terminal summary didn't print the availability result, so the reason was only in the trace and the database. Commit `991b818` added that line (`availability … CLOSED at … reason: …`).
- How the change was verified: ran the CLI on the open and closed fixtures; both print the result and reason. `tests/test_availability.py::test_posting_closed_between_discovery_and_queue_is_held` and `test_unverified_is_held_too` pass. What this proves: the release gate depends on the posting-specific board answer, not on a 200 from a page.

### INC-008: Two processes try to queue the same posting against one database
- Date: 2026-11-16
- Milestone: M3
- Discovered or induced: **Induced** (controlled experiment). Two separate OS processes run the same scripted workflow for `greenhouse:northwind-logistics:4100001` at the same time against one SQLite file. Reproduce with `python -m tests.demo_m3 concurrent runs/m3/concurrent-queue`.
- Expected result: exactly one queue row and one released package. The other attempt is refused with a pointer to the existing package, and the database never claims a package that doesn't exist.
- Actual result: as expected, in two runs that exercised different paths.
  - **First run:** both processes passed the Scout's handoff check within the same second. Proc-b queued first. Proc-a's queue attempt found the existing entry *before writing anything*: "this job already has a queued package … proc-b/preparer-1/package". Result: 1 queue row, 1 package.
  - **Rerun, at commit `991b818` (tracked):** proc-b had already written a complete package when the `BEGIN IMMEDIATE` insert hit the unique key. The store returned `duplicate`, and the package was moved to `package-NOT-QUEUED-1794799633927/` with `NOT_QUEUED.txt` ("Another attempt queued this job first: …proc-a/preparer-1/package"). Result: 1 queue row, 1 released package, and a `duplicate_queue_refused` event.
- What the system showed: `evidence/m3/concurrent-queue/proc-a.stdout.txt` and `proc-b.stdout.txt`, both traces, and `db_export.json`.
- What changed: no product fix was needed; the unique key and the fast-path lookup worked.
- What it proved, and the limitation it exposed: duplicate *release* prevention holds across processes. But both processes passed the handoff check and **both ran a full preparation**. In live runs that would double the model spend for one released package, because a `handed_off` job isn't reserved while it is being prepared. This is recorded as a limitation, not fixed in M3.
- How it was verified: inspected both output trees and the database export after each run. `tests/test_history.py::test_overlapping_attempts_queue_exactly_once` and `tests/test_availability.py::test_overlapping_workflows_queue_one_package` pass.

- **Follow-up verification (same incident, after the reservation fix):**
  - **Change:** `HistoryStore.reserve` claims the job at the Scout's handoff, *before* any Preparer or judge request (`aiapply/scout/tools.py::_tool_handoff_to_preparer`). The reservation has a per-run random token and a 15-minute expiry. The owner renews it before every paid Preparer step and judge call. Renew, release, and `try_queue` are token-checked, so a stale owner cannot extend, clear, or publish. A crashed process blocks the job only until expiry, after which another run takes over. `run_workflow` releases the reservation on clarification, return, provider failure, or budget stop; a successful queue removes it in the queue transaction. Job history is never erased.
  - **Before** (`evidence/m3/concurrent-queue/`, at commit `991b818`): **both** processes ran a full preparation, 8 Preparer requests and 1 judge request each. Only one package was released.
  - **After** (`evidence/m3/concurrent-reserved/`, `python -m tests.demo_m3 contend runs/m3/concurrent-reserved`): both OS processes were synchronized at `reserve()` with a file barrier, and every request attempt was counted.
    - **proc-a** acquired the reservation (run `wf-20261116T034054Z-82b038`) and queued: 5 Scout, **8 Preparer, 1 judge** requests.
    - **proc-b** got `in_progress`, with the observation "preparation in progress: run wf-20261116T034054Z-82b038 reserved posting greenhouse:northwind-logistics:4100001 at 2026-11-16T03:40:54+00:00 (reservation active until 2026-11-16T03:55:55+00:00 unless renewed). No Preparer was started for this run." It made 6 Scout, **0 Preparer, 0 judge** requests.
    - Result: 1 queue row and 1 package. The expiry shown to proc-b (03:55:55) is later than proc-a's initial expiry (03:55:54), which shows the winner was renewing.
    - Proc-b's Scout requests before the refusal still happen, and in a live run they would cost money. Its sixth Scout request came after the refusal; the scripted Scout had no further step, so the run ended (`provider_error`, nothing billed). A live Scout would choose its own next action.
  - **Verification:** `tests/test_reservations.py` (11 tests, controlled clock) covers contention (the loser makes 0 Preparer and 0 judge requests), an abandoned reservation that blocks until expiry and is then taken over, a stale owner that stops before its next paid call, a takeover during a review request that blocks the judge call, a stale owner unable to queue or release, a different posting proceeding, releases on return, provider failure, and budget stops, and an upgrade of a pre-reservation database that keeps its queue row. Seven reservation-safeguard mutations were each caught.
  - Incident count unchanged: this is follow-up verification of INC-008, not a new incident.

### INC-009: The first live workspace search stopped after four assessments with candidates hidden
- Date: 2026-11-26
- Milestone: M4 live workspace
- Discovered or induced: **Discovered.** Found by reviewing the first real search Sathya ran in the app (account `sathya`, profile Dana Whitcombe, run `search-20261126T200704Z-7d3c2e`); nothing was injected. The run is kept unchanged in the account workspace as diagnostic evidence.
- Action taken: Find jobs over the three configured boards (Flexport, Samsara, Loadsmart), LIVE `gpt-5.4-mini`.
- Expected result: up to ten defensible recommendations within the $0.25 search limit, drawn from whatever postings fit.
- Actual result: 16 requests, $0.052179 known spend ($0 uncertain; the next reservation, $0.069 upper bound, fitted easily in the remaining $0.198). 524 postings fetched (Flexport 212, Samsara 299, Loadsmart 13), 4 read and assessed (Flexport 3, Samsara 1), 3 recommended (all Flexport), 1 skipped. The step limit (70) and the budget were not the cause.
- What the system showed: at event #54 the LIVE Scout chose `finish_search` with "I have enough strong matches to end the search without further narrowing". Its last two `search_postings` calls on Samsara returned `result_count 25` of `matching_count 60` and 59, cut by posting ID with no way to see the rest; Loadsmart's keyword search matched 0 titles.
- Root cause (design, not the model alone): the instructions offered ten only as a ceiling and invited finishing early; search results were truncated at 25 by posting ID with no paging, so most plausible candidates were never visible; there was no cross-employer candidate list and no report of what remained.
- Qualification review of the same run: "English fluency" (a stated requirement at two Flexport roles) is supported by other evidence (U.S. degree and employment, written summaries for leadership) and should have been "met", not a gap. At "Analyst, Transportation & Supply Chain Strategy" the Scout marked "transportation or supply chain economics" as met from carrier-invoice reconciliation (adjacent evidence) and never assessed the separate required "supply chain or network economics (freight procurement, carrier bids, RFP evaluation)"; under the policy this is an ambiguity that could change eligibility and warranted one focused question, not "met". The historical assessment is preserved.
- What changed: 25 verified boards (`data/sources/employers.json`); every board is prefetched with a cache, bounded concurrency, and retries (`aiapply/sources/pool.py::prefetch`); a locally ranked multi-employer candidate pool served in batches (`next_candidates`); `search_postings` ranks by the profile's terms and pages; an explicit target of ten in the Scout's instructions with the policy clarifications above; `finish_search` requires a reason and refuses `target_reached` below the target; explicit stop categories; an explicit "Continue search" inside the same journey.
- How the change was verified: `tests/test_discovery_pool.py` (SCRIPTED doubles over real tool, pool, and ledger code) and the full offline suite. A live rerun has not been made yet (awaiting authorization).

### INC-010: A live continuation recommended jobs with unresolved hard requirements and asked a relocation question
- Date: 2026-11-26
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by reviewing the first live continuation (`search-20261126T205844Z-227fe9`, 12 requests, $0.045407; run once with a $0.10 test cap). Nothing was injected; the traces are unchanged.
- Expected result: hard requirements the Scout itself marks unresolved never produce an eligible recommendation; no question whose answer the user's search scope already settles; the continuation spends close to its cap.
- Actual result:
  - The LIVE Scout recommended "Senior Financial Analyst, North America Sales & Operations Finance" (Flexport) while its own assessment marked "Strong financial modeling and Excel/GSheets skills" (marked required in the posting) and another hard requirement `not_established`. The app only showed a warning.
  - Earlier, at "Analyst, Transportation & Supply Chain Strategy", it omitted the required freight-procurement / carrier-bid economics item and marked transportation economics met on adjacent evidence; English fluency was listed as a gap although written-communication evidence exists.
  - It asked whether Dana could relocate to Costa Mesa, CA, although the project's scope is any U.S. location.
  - It stopped at `budget_exhausted` after $0.045407: the next request reserved $0.0554 (about $0.009 of maximum output plus a 62k-token input bound) against $0.0546 left of the $0.10 test cap. The byte-based input bound was 4.7-7.6x the input tokens the API reported on every request of both live runs; the largest output was 898 tokens (341 reasoning) against a 2,000-token cap.
- What changed:
  - `recommend_posting` refuses a recommendation whose own assessment has an unresolved hard requirement (ask or skip instead); stated material requirements the assessment omits are pointed out once and then recorded as not yet assessed (`aiapply/scout/requirements.py`); a `candidate_confirmed` status cites an answered memory record.
  - Preparation refuses any job with an unresolved hard requirement (`prepare_selected`, `Workspace.prepare`). Current states are computed from the historical assessment plus recorded corrections (`assessment_corrections`, `python -m aiapply.admin correct-assessment`), which never edit the original.
  - Search preference (`search_preferences`, default U.S.-wide, no relocation restriction) is given to the Scout as a preference, not evidence; location questions are refused; legal-eligibility questions are not. Memory status `resolved_by_preference`.
  - Cost: `InputAnchor` bounds each request by the previous request's reported input count plus the byte bound of new or changed items (never more than the byte bound); the Scout's output cap is 1,500; tool results are compact JSON; the stop message names the limit that applied, and a test cap (`run_cap`) is separate from the search's remaining share.
  - Ranking: shared core terms capped at two; senior/lead titles ranked lower for under six years of experience; internship/early-career titles lower for experienced profiles; role-family mismatch lower. Postings read but not decided are resumed first from their saved text.
- How the change was verified: `tests/test_qualification.py` and the full offline suite (274 tests). Corrections were applied to the live account's current states (database backed up first). No paid rerun yet.

### INC-011: The first live preparation returned an eligible job on stale gap notes and rewrote the search's files
- Date: 2026-11-27
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** in the single authorized live preparation (run `prep-20261127T001449Z-2e6c88`, Global Operations Associate at Flexport, Dana Whitcombe; $0.15 cap). Nothing was injected; no second attempt was made.
- Expected result: the Preparer works from the job's current, corrected assessment (English fluency met through written-communication evidence; ocean freight preferred), the independent Judge reviews the drafts, and a package is queued or held with its reason; the original search's files stay as recorded.
- Actual result: 5 requests, $0.022645, no Judge call, no drafts. The LIVE Preparer chose `get_candidate_evidence` (first with full refs, refused; then with bare IDs) and then `return_to_scout`, citing "required English fluency and ocean freight/import-export comfort are not directly supported". The resumed Scout chose `check_history`, which failed ("no saved posting"), and then `finish_search`.
- Root causes: (1) the brief's corrected requirement statuses were passed, but its free-text `unresolved_gaps` still carried the Scout's original "English fluency is not explicitly documented" and "ocean freight … not established", and the Preparer acted on them; (2) the resumed Scout session did not load the saved job-board posting, so it could not inspect the returned job; (3) the preparation path rewrote the original search's `results.json` (return note) and `allowance.json` (preparation phase). Both files were restored byte-identically from the pre-run checksums; the return is recorded in the preparation's own trace.
- What changed: with corrected requirements, the brief's gap notes and material gap are regenerated from the corrected statuses with a note that the originals are superseded; the resumed Scout gets the saved posting snapshots; the account workspace never writes a search's own files during preparation (`preserve_search_files`), and a returned job is held (not eligible) with the recorded return reason under Needs attention.
- How the change was verified: `tests/test_live_service.py::TestPreparationReturn` (search files unchanged, resumed Scout can inspect the posting, job held with its reason, stale gap notes replaced) and the full offline suite. No paid retry.

### INC-012: The authorized retry stopped on an invalid advisory-only review and a misread finding
- Date: 2026-11-27
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** in the single authorized retry (run `prep-20261127T003204Z-c6a024`, Global Operations Associate at Flexport, Dana Whitcombe; $0.15 cap), after the INC-011 fixes and a recorded reassessment (correction 17). Nothing was injected; no further attempt was made.
- Expected result: drafts, a Judge review, and either a queued package or a revision within the 3-review limit.
- Actual result: 13 requests (8 Preparer, 1 Judge, 4 Scout), $0.05425. The LIVE Preparer saved and rendered `resume-v1` (2 pages) and `cover_letter-v1` (1 page) and requested a review. The LIVE Judge returned no blocking findings and one advisory finding ("The posting explicitly asks for fluency in English, but neither the résumé nor the cover letter provides any evidence of English fluency"), summary "well-supported overall". Code validation marked the whole review `invalid`: "omitted_relevant_evidence must cite the omitted record" (the finding cited no record). The Preparer then chose `return_to_scout`, stating that English fluency "is not established in the candidate evidence", while citing `job-01` and `skill-05`, with 2 of 3 reviews unused. The resumed Scout chose `check_history` (which now succeeded), two `search_postings` calls, and `finish_search`.
- Concrete blocker: an advisory finding that fails validation makes the entire review invalid, and no package can be released without a clear review. The Preparer read a finding about the documents (they do not mention fluency) as a finding about the evidence.
- What changed now: UI only. A returned run's caption no longer says "no documents were saved" when drafts were kept; the Preparer tab offers the kept renders as downloads labelled unreleased drafts. Tests: `tests/test_app.py::test_a_return_after_drafts_keeps_them_reachable_as_unreleased`.
- Not changed (for review): whether an advisory finding that fails validation should invalidate the whole review, and how a validation-failed review is explained to the Preparer. The job remains held with this return.
- Follow-up fix (2026-11-27, decided by the user): review validity is separate from findings. An invalid review is reported as `valid: false` with its validation errors and its text as unaccepted output, never as findings. `omitted_relevant_evidence` must cite and quote an actual record; a new advisory type `requirement_not_evidenced` covers a requirement the evidence corpus lacks. When the Preparer requests a review of the same pair again after an invalid one, the Judge receives its previous output and the exact errors with the same sources; every call, corrections included, counts toward the 3-call limit and the shared budget. Three invalid calls hold the drafts with the reason `review_validation_failed`, stated as not a finding about the candidate. The Preparer's instructions separate document wording from evidence and require checking evidence and required versus preferred before a return. Visual inspection of the retry's drafts found the letter's Re: line printed the internal posting ID (removed from the renderer) and that résumé page 2 holds only the Skills block (within the limit; recorded, not changed). Tests: `tests/test_review_recovery.py`, `tests/test_live_service.py::test_three_invalid_reviews_hold_the_drafts_with_a_validation_reason`.

### INC-013: The Judge cleared an unsupported characterization in the first real package
- Date: 2026-11-27
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by manual claim checking of the queued package (run `prep-20261127T010203Z-d6de3b`).
- Expected result: the Judge flags a statement the evidence does not establish.
- Actual result: cover_letter-v1 says the Tidewater role "strengthened my attention to detail, time management, and client-facing communication"; job-02 records ad hoc data requests from dispatch and customer-service managers, which are internal. The LIVE Judge returned CLEAR for (resume-v2, cover_letter-v1). Two other phrases are generous but defensible ("supported a re-slot"; "built ... simulation models" where the candidate built components of one model).
- What changed: nothing in the package (it is an unapproved draft for the candidate's review, preserved as produced). The case is recorded in `evals/live_dev_cases.json` for the judge evaluation.
- How the change was verified: not applicable; the miss is an evaluation finding, like INC-005.

- Investigation (added 2026-11-27; the entry above is unchanged):
  - **Facts.** The exact Judge input was rebuilt from the code at the previous commit and matches every recorded hash
    (instructions `a81f712f5a4c328c`, posting `e211c815e1b0748e`, both draft hashes). It held all 12 evidence records,
    the full posting and all 33 passages, with no Scout brief or Preparer explanation. It did include the writer's
    per-passage citations (`job-02`, `skill-05` on the paragraph). The output was CLEAR with no findings, and 255 of its
    290 output tokens were reasoning. The Scout had assessed "Effective communication in client-facing interactions"
    as required and met from `job-02` and `skill-05`. Both records describe only internal managers, teams and site
    leadership.
  - **Hypotheses (not established).** A low-effort, document-level review with no per-passage obligation; a phrase that
    reads as a trait rather than an audience claim; the writer's citations signalling support.
  - **Development result (2026-11-28, LIVE, 4 cases, `evidence/experiments/judge-dev-20261128/`).** On the same pair,
    under the coverage contract, gpt-5.4-mini flagged "client-facing communication" only as advisory, so the review
    was CLEAR again. gpt-5.6-luna blocked it. This is a development observation, not an accuracy measure.
  - **Correction applied 2026-11-28:** correction 23 (not established) and 24 (needs_answer), with question
    `mem-07a155d547`. The package and the original verdict are kept as history.
  - **Changes.** The Judge must now return per-passage coverage, checked by software, and audience is a named
    dimension. A proposed correction of the Scout's "met" to not_established (the job would become held) is
    documented in `docs/review/evidence_review_reliability_2026-11-27.md` and is not applied.

### INC-014: A fresh-start Samwise search stopped on a response cut off at the output cap
- Date: 2026-12-01
- Milestone: M4 live workspace (after the final closeout pass)
- Discovered or induced: **Discovered** by Sathya on the first clean-start Samwise search in the normal app (run
  `search-20261201T000746Z-3ebb34`, one "Find more jobs — up to $0.25" click after clearing the profile's activity).
  Nothing was injected. The run's files are kept unchanged.
- Expected result: a search that keeps assessing postings within its $0.25 share.
- Actual result: 9 requests, $0.073944 known, $0 uncertain; 0 matches, 1 saved question (Databricks AI Engineer,
  travel). Request 8 asked that question; request 9 cost $0.019888, which equals the full 4,000-token output allowance
  (4,000 x $4.50/M = $0.018) plus about $0.0019 of mostly cached input. Its status was `incomplete`
  (`max_output_tokens`); the loop never executed the partial call and ended the whole search. The previous single
  assessment (Databricks, 8 required items with quoted support) had taken 2,133 output tokens (496 reasoning); the
  open finalists were Stripe AI Engineer (17 stated required items) and a DoorDash role (6). The partial output, its
  reasoning-token count and the tool it was writing were not saved (only completed tool calls were written to the
  timeline), so which posting it was assessing is inferred, not recorded. The UI said "the response was incomplete
  (max output tokens); no tool call was executed", which read as if nothing had happened in the search.
- Covered before? No. The output-limit stop had one unit test (stop at once); the clean-start browser checks used
  SCRIPTED doubles, which never produce long outputs; earlier live searches never reached the cap.
- What changed: in a discovery session, a response cut off at the output cap is recorded (usage, reasoning tokens,
  the partial tool name and text, `executed: false`) and never executed; the Scout is told so and chooses again once
  with a 6,000-token allowance (that request's reservation +$0.009, still authorized by the ledger within the same
  search share); the next request returns to 4,000. A second cut-off in a row, or a third in one session, stops the
  search, with earlier decisions kept. The support explanation is asked for in one sentence. Wording: "The assistant's
  response was cut short at its length limit, so the search stopped there ... not a spending limit or a lack of
  suitable jobs: click Find more jobs to continue." Fit standards are unchanged.
- How the change was verified: `tests/test_output_limit.py` (the observed condition: a partial `recommend_posting`
  at the cap; one retry, then a stop; the service path with earlier decisions kept and the Jobs message); live, two
  normal searches for a fresh Samwise in the `demo-test` account ($0.390678): see
  `docs/review/output_limit_fix_2026-12-01.md`. No response reached the cap in those runs, so the retry itself is
  verified offline only.

### INC-015: An answered job was skipped under an older, stricter policy text in its recheck
- Date: 2026-12-01
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by Sathya (Samwise, Zipline "Mechanical Engineer, Production Test"; search
  `search-20261201T004143Z-c12377`, recheck `search-20261201T004556Z-8e605f`). Nothing was injected.
- Expected result: after "Yes, I am willing to travel." the job stays a stretch/reasonable match with its ordinary gaps
  disclosed, as the search's own fit policy says.
- Actual result: the recheck had no candidate pool, so it ran under `LIVE_DISCOVERY_INSTRUCTIONS`, whose screening
  policy still said "Skip clear minimum-qualification mismatches". It rebuilt the assessment from 3 of the saved 9 items,
  cited the travel answer for a floor-experience item, and skipped the job for an ordinary gap (2+ years building
  production test systems). The search had also asked about travel instead of recording it "to confirm".
- What changed: one shared `FIT_AND_EVIDENCE_RULES` for every Scout session; rechecks start from the saved assessment
  and restate only what changes; travel-only questions are refused (travel is "to confirm"); a skip that its own
  assessment contradicts gets one reminder; the Jobs message explains what the answer confirmed and what still stands.
  Details: `docs/review/fit_retrieval_recheck_2026-12-01.md`.
- How the change was verified: `tests/test_fit_recheck.py` (the recorded structure); live in `demo-test` the same
  posting was recommended (reasonable) by a later search, and two answered jobs were rechecked with explanations.

### INC-016: A résumé revision was reviewed before it was rendered, so the attempt could not be released
- Date: 2026-12-01
- Milestone: discovery architecture (light discovery)
- Discovered or induced: **Discovered** in live verification (`prep-20261201T055513Z-8e889c`, demo-test). Nothing was injected.
- Expected result: a revision is rendered (page limits measured) before a paid review, so a CLEAR review can be released.
- Actual result: the Preparer saved `resume-v2` and asked for a review without rendering it. The Judge returned CLEAR,
  `queue_for_review` refused the pair as unrendered, and the attempt ran out of its 16 steps ($0.116582, no package).
- What changed: `request_review` refuses, with no Judge call, a revision of a document already rendered in the attempt
  until that exact version is rendered (`tests/test_judge.py::TestNoReviewOfAnUnrenderedRevision`). The second attempt
  queued.

### INC-017: A labelled synthetic travel answer was printed in the rule-based résumé
- Date: 2026-12-01
- Milestone: discovery architecture (light discovery)
- Discovered or induced: **Discovered** in live verification (`prep-20261201T055958Z-f77730`, demo-test). The answer was
  a labelled test answer in the isolated account.
- Expected result: the rule-based version never renders an answer to a travel or eligibility question, or a bare "Yes".
- Actual result: the label made the answer longer than six words, so `answer_verdict` treated it as a statement. The
  baseline printed it, and the A/B comparison came back invalid because its quotes did not match.
- What changed: baseline rules `baseline-rules-2026-12-01` judge a labelled answer on its own words, and never render
  answers to travel, citizenship, clearance, export-control, work-authorisation, relocation or on-site questions
  (`tests/test_light_discovery.py::TestRuleBasedDocumentsKeepConditionsOut`).

### INC-018: Reviewed documents were held because a careers site answered with a bot challenge
- Date: 2026-12-01
- Milestone: M4 live workspace (after the discovery-architecture change)
- Discovered or induced: **Discovered** by Sathya (Samwise, Waymo "Data Scientist", `prep-20261201T062538Z-20ac82`).
  Nothing was injected.
- Expected result: documents that passed the Judge are saved. An unconfirmed posting is a disclosed warning, a
  closed posting is labelled closed with the documents kept, and the job is not returned to the Scout.
- Actual result: Greenhouse listed the posting (200), but the employer-hosted application page answered HTTP 202, an
  AWS WAF challenge (`x-amzn-waf-action: challenge`, CloudFront). The checker called it UNVERIFIED without naming
  the cause, and the release rule refused the save. The Preparer returned the job to the Scout, the UI said "Held when
  saving", and the drafts stayed outside the package. There was no evidence of closure.
- What changed:
  - challenges are named, transient answers get bounded retries, and results record `closed_evidence` and a summary;
  - an unconfirmed or closed posting no longer stops the save (warning or closed label instead);
  - "Check posting again" makes no model call;
  - an ended attempt's reviewed documents can be saved after hash, render and review verification, repeat-safe.
  This application was recovered with no model call. Details:
  `docs/review/availability_inc018_2026-12-01.md`.

### INC-019: Switching tabs stopped a preparation and left the job reserved; a rejected comparison was not explained
- Date: 2026-12-01
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by Sathya (Samwise, Waymo `prep-20261201T171301Z-859c70`; DoorDash
  `prep-20261201T171854Z-a40b1b`). Nothing was injected.
- Expected result: preparation continues whatever page is open. An interrupted attempt is recoverable. Comparison
  problems are explained and retryable.
- Actual result:
  - Preparation ran inside the page's script run, and Streamlit's `StopException` (a `BaseException`) on a tab switch
    ended it between two requests.
  - It left no trace, no run row and a held reservation, and the message falsely said drafts were kept.
  - Separately, a comparison output without examples was rejected as invalid and shown only as a generic sentence.
- What changed:
  - preparation runs in a background worker with persisted state, a heartbeat and liveness-based recovery;
  - interrupted requests are recorded as uncertain;
  - clearing actions check running work before their own lock;
  - truthful messages and buttons;
  - a comparison-only retry;
  - an account spending counter.
  Details: `docs/review/background_preparation_2026-12-01.md`.

### INC-020: A real text-based résumé was rejected as a job posting
- Date: 2026-12-01
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by Sathya (their own résumé; examined locally only, never committed).
- Expected result: an ordinary résumé is accepted; only a clear job posting is refused; mixed cases ask.
- Actual result: "3 posting words and 0 date ranges" fired. The résumé said "requirements" three times in bullets,
  and its "Month 2nd YYYY" dates were not recognised as dates.
- What changed: wider date and heading recognition; weak versus strong posting signals; confirmation for mixed
  documents; education entries per degree; project detail lines and two-line skills; contact-line handling; PDF
  page headers and footers. Duplicate detection no longer depends on the converter version. Delete candidate and
  Restore Samwise Gamgee demo profile were added in the same change.
  Details: `docs/review/resume_upload_and_profiles_2026-12-01.md`.

### INC-021: An underfilled résumé, a supported duration challenged, and a rejected review acted on
- Date: 2026-12-01
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by Sathya (an uploaded-profile Zipline preparation; Priya Raman, Sila
  Nanotechnologies). Nothing was injected.
- Expected result:
  - the résumé uses the candidate's relevant qualifications;
  - durations are judged against the run date;
  - a rejected review never changes the documents.
- Actual result:
  - the Preparer saw only the Scout's four references (no profile index), so it never used the master's degrees,
    the skills or the projects;
  - an education entry was refused for lacking a bullet, so filler was written;
  - the Judge and the comparison had no as-of date, so "June 2020 – Present" didn't establish six years;
  - an invalid review's findings reached the Preparer, which removed a supported claim.
  - The real verification then found a parsing defect: a wrapped role line lost its end date.
- What changed: a profile index; document-specific plans with reconciliation; education entries without bullets;
  page-use feedback; shared date facts and date context; invalid findings withheld; comparison omission criteria;
  wrapped role lines; Reset all demo candidates; Samwise first.
  Details: `docs/review/evidence_dates_demos_2026-12-01.md`.

### INC-022: A Judge reference that joined two records, and a comparison rejected for quoted excerpts
- Date: 2026-12-02
- Milestone: M4 live workspace
- Discovered or induced: **Discovered** by Sathya (Priya Raman, Formlabs; Samwise Gamgee, Waymo). Nothing was injected.
- Expected result:
  - a review citing two records is valid;
  - a comparison whose excerpts are copied from the documents is accepted.
- Actual result:
  - the Judge's finding format had one evidence-ref string, so a claim resting on two records was cited as
    "job-01; job-02" and the review was invalid (it recovered on correction);
  - the Waymo comparison failed twice: first with no examples, then on the retry with six exact excerpts wrapped in
    literal quotation marks. The retry's correction note only repeated "exact excerpt copied".
- What changed:
  - Judge findings cite an `evidence` list, one record per entry; joined refs are rejected with the fix;
  - comparison matching ignores wrapping quotes and ellipses; wrong-side excerpts are reported, never relabelled;
  - examples carry a passage location; correction notes are specific; per-attempt `sides` hashes; retries verify
    the saved files;
  - Memory shows automatic and cited use separately from being shared;
  - the review content moved to the Judge page.
  - The Waymo comparison was recovered with one comparison-only request ($0.014622).
  - Details: `docs/review/review_reliability_2026-12-02.md`.

**Induced incidents so far: 4 (INC-004, INC-005, INC-007, INC-008)**, meeting the course minimum of four. Discovered incidents: INC-001, INC-002, INC-003, INC-006, INC-009, INC-010, INC-011, INC-012, INC-013, INC-014, INC-015, INC-016, INC-017, INC-018, INC-019, INC-020, INC-021, INC-022.
