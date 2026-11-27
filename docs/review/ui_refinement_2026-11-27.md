# UI refinement (2026-11-27): what changed, one data correction, and what remains

This builds on the redesign `b9573e0`, the audit `docs/review/ui_audit_2026-11-27.md`, and the mockups in
`design/mockups/`. It was verified in a browser by Claude Code; it is **not** human usability testing.

## Layout now implemented
- **Header:** the name, the profile selector, and an account menu. The account menu holds the balances, the
  administrator's configuration notes, and Sign out.
- **Navigation:** real tabs (Jobs | Scout | Preparer | Judge | History & Memory | Evaluation | Deployment). They wrap
  onto two rows on a phone instead of hiding pages behind a scroll arrow (audit B7). One blue primary action per
  view (`.streamlit/config.toml`).
- **Jobs**
  - View profile and Upload profile sit directly below the header.
  - Find jobs is one card with a single summary line: "17 job postings assessed across 3 runs · 659 more listings
    not reviewed yet". The cost limit, or the reason searching is unavailable, sits beside the button (B6).
  - Your jobs has four subtabs with counts. Only the selected one is rendered.
  - **Matches:** compact rows, 10 per page, each with title, employer, location, fit label, View job, and a
    secondary Dismiss. View job opens a detail panel beside the list on desktop. On a phone it opens a focused view
    with Back to matches, which keeps the selection and the page.
  - The detail has one primary action (Prepare résumé & cover letter) with its cost or reason, Why it fits, Open
    posting (new tab), Requirements and your evidence (collapsed), and Full job description.
  - Requirements are wrapped tables grouped as the posting lists them: Required qualifications, Preferred
    qualifications, and Job duties when the posting's headings show that. On a phone each requirement is a stacked
    item. Unmet rows say "No evidence record establishes it" and list what was looked at (A3, A4).
  - **Needs your answer:** rows show title, employer, question topic, and status, and open one at a time. Unsent
    text is kept. Waiting questions in Memory link back with Answer on Jobs (B2, B3, B4).
  - **Prepared:** "Ready for your review. Nothing has been submitted." with Open application and both downloads
    visible. Mark as applied and Delete application are secondary.
- **Preparer:** three sections.
  - **Application result:** the run picker leads with date and outcome (B8), then one outcome statement, then Open
    application and both downloads. Failed, held, and returned runs say so.
  - **Feedback and revision:** the saved sentence with the changed words highlighted, the Judge's concern, the
    recheck and its exact document pair, and Evidence and full review underneath. A short explanation is built
    from the recorded facts. Final checks are listed separately.
  - **Explore the decisions:** a left-aligned timeline with badges for model choices, returned observations, and
    software checks (A1, A2). The selected decision appears beside the timeline on desktop and directly under the
    step on a phone. Options are shown as actions ("Write or revise the résumé"); the identifiers are in Technical
    details.
  - Draft versions and page counts are a secondary expander (B1: the revision is shown once).
- **Judge:** review rounds with status chips. Each finding is stacked as claim → evidence → feedback → response →
  recheck, reusing the Preparer's revision block (B5). Known misses are listed. The Judge is described as an
  independent reviewer.
- **Scout**
  - The outcome is scoped: "4 job postings assessed in this run, of 17 in this search so far" (A6).
  - The INC-009 known issue appears beside the recorded stop reason (A7).
  - Current qualification status is separate from the original assessment.
  - A software-check line gives the availability time.
  - The "rather than matching on the job title" claim was replaced by what the Scout recorded (B9).
- **Evaluation and Deployment:** wrapped tables. The INC-008 outcomes now read "Ran a full preparation; saving was
  refused as a duplicate" and "Refused before any Preparer or Judge request: preparation in progress" (A5).

## Wording corrections (section 4 of the brief)
- A refused `queue_for_review` reads **"Tried to save the application"**. Only a released package says "Saved the
  application for your review".
- A software check is a "Check" row, never an example of adaptation. The availability check is a "Final check".
- The repair explanation says "The model chose the repair … The replacement wasn't predefined." **only for LIVE
  runs**. Scripted runs say a script supplied it.
- A decision whose next step belongs to the other agent says so instead of listing the Scout's step as the
  Preparer's next decision.

## Qualification correction 19 (live data, separate from the code)
- **Found:** the saved Flexport Global Operations Specialist posting lists "Bachelor's/Associate's degree OR 1+ year
  of relevant experience preferred. New graduates are encouraged to apply!" under "You should have". The Scout's
  assessment recorded it as **required** (status met).
- **Unambiguous:** the item's own sentence ends with "preferred". This is the same pattern as correction 16
  (Associate role).
- **Done:**
  - Backed up the account database to `runs/app/backups/workspace-sathya-before-correction-19-20261127T142259Z.sqlite3`
    (SQLite online backup; 18 corrections in the backup).
  - Recorded correction 19 with the existing command (`python -m aiapply.admin correct-assessment … --preferred
    --status met --refs edu-01,job-01,job-02`), source "UI refinement review 2026-11-27". The original assessment
    is unchanged.
- **Effect:** the type only. Eligibility is unchanged: the job stays recommended with no unresolved hard
  requirement, so preparation gating is unchanged. No model call was made.
- **Regression cases:**
  - `tests/test_ui_refinement.py`: preferred wording recorded as required is flagged; a marker on part of an item
    is not; a type correction keeps the disposition and the original.
  - The case is also added to `evals/live_dev_cases.json`.
- **Still unresolved (needs Sathya):** the same assessment records three "You will" duties as required
  qualifications. One of them, "Execute ocean and air shipment lifecycle operations", is marked met from a junior
  data-analyst role and a collaboration skill. That is adjacent evidence, and it is the phrase the Judge later
  rejected as unsupported ("shipment execution") in the Associate package. The UI now shows these rows under Job
  duties with "(assessed as a required qualification)" but does not change them. Whether duties count as hard
  requirements, and whether shipment execution is established, is a policy and evidence decision. It was not
  guessed and not settled with a paid call.

## Verification (no key, paid execution off, no paid call)
- **Offline suite:** 328 tests OK.
- **Browser:** 121/121 checks. Playwright with installed Chrome, desktop 1440 px and phone 393 px (2× scale).
  - Fixture server (offline doubles, temporary data), 30 desktop + 33 phone checks: first visit and profile
    actions; 10-row pages; opening a job on page 2 and returning to page 2; requirements wrapping (and stacked on a
    phone); unsent answer kept across tab changes; preparation; both PDFs downloaded and checked; Preparer sections,
    the single highlighted change, and scripted wording; the phone detail placed directly under the selected step.
  - Byte copy of the saved real data, 29 desktop + 29 phone checks:
    - disabled Find jobs and Prepare with reasons beside them;
    - "job postings" wording;
    - five question rows;
    - "Tried to save" versus "Saved";
    - the real "shipment execution" → "logistics operations" revision;
    - selecting decision 11 and finding `queue_for_review` under Technical details;
    - the older 00:32 run with no package and no implied revision;
    - the Judge following the same run;
    - INC-009 on the Scout page;
    - Memory links;
    - INC-008 outcomes;
    - Deployment;
    - no change to any spending, reservation, or journey row.
- **Every captured page:** no exceptions, literal icon codes, cut-off buttons or table cells, nested scroll areas,
  or sideways scrolling.
- **Viewport (before scrolling) screenshots** were inspected as well as full-page ones.

## Remaining UI issues (known, not fixed)
- On a phone the profile selector truncates long names ("Dana Whitcor…") because it shares the header row.
- On a phone, after View job the browser keeps its scroll offset. The focused view replaces the list, but the
  page is not scrolled to the top of the job, and this was not checked on a real device.
- Duties versus qualifications grouping depends on matching each recorded requirement to a line under a
  recognised heading. It was checked on four saved Flexport postings and the fixture postings. Unmatched items
  simply show no grouping hint.
- The decision panel is rendered twice (desktop panel and phone inline copy, one hidden by CSS). Hidden copies
  are not in the accessibility tree, but the page does the work twice.
- Correction 16's requirement text contains a replacement character ("Bachelor�s") from earlier data entry. It
  still matches by normalised text and is shown as recorded.
