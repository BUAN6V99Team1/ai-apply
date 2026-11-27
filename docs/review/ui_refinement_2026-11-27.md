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
- **The three "You will" items:** resolved in the follow-up below (corrections 20-22).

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
- Duties versus qualifications grouping depends on matching each recorded requirement to a line under a
  recognised heading. It was checked on four saved Flexport postings and the fixture postings. Unmatched items
  simply show no grouping hint.
- The decision panel is rendered twice (desktop panel and phone inline copy, one hidden by CSS). Hidden copies
  are not in the accessibility tree, but the page does the work twice.
- Correction 16's requirement text contains a replacement character ("Bachelor�s") from earlier data entry. It
  still matches by normalised text and is shown as recorded.

## Follow-up (2026-11-27): duties, one classification, and two phone fixes

### The three "You will" items (corrections 20-22, live data)
Read against the saved posting and Dana's profile (`pv-5f521747eb3980cd`). The posting lists them under "You will"
(what the job involves). Its qualifications ("You should have") ask for no prior shipment experience: degree OR 1+
year of relevant experience is only preferred, and new graduates are encouraged to apply.

| Recorded item (Scout: required, met) | Now | Why |
|---|---|---|
| Execute ocean and air shipment lifecycle operations with strong attention to detail | job duty, prior experience **not established** | job-02 reconciled carrier invoices and reported on-time delivery for regional lanes; skill-05 is collaboration. That is adjacent analytical work, not executing shipments. |
| Maintain communications with transportation and warehousing partners and work cross-functionally | job duty, prior experience **not established** (looked at proj-01, skill-05) | Internal cross-functional work is documented; communication with external transportation/warehousing partners is not. |
| Use metrics and data quality checks to improve operational performance | job duty, **met** (job-01, job-02, skill-02) | The re-slot analysis (118 to 131 picks per labor hour), control charts, invoice reconciliation, and the KPI report document it directly. |

- **Backup first:** `runs/app/backups/workspace-sathya-before-duty-corrections-20261127T183155Z.sqlite3` (SQLite
  online backup; integrity ok; 19 corrections).
- **Recorded with the audited command:** `python -m aiapply.admin correct-assessment … --duty`, source "Duty review
  2026-11-27". The original assessment and corrections 1-19 are byte-identical. Every other table is unchanged
  except `sqlite_sequence`.
- **Eligibility does not change: still recommended, nothing unresolved.**
  - The job's required qualifications are spreadsheet-suite proficiency (met) and English/communication (met,
    correction 1). The degree item is preferred (correction 19).
  - A duty never gates. The posting does not ask for prior experience of these duties, so their not-established
    status is not a reason to hold the job.
  - The Judge's "shipment execution" finding on the Associate package was not used. It concerned wording in another
    application. This decision rests on this posting and the evidence records.
- **Effect on a future package:** the Preparer's brief now lists the two not-established duties as gaps, labelled
  "job duty; prior experience". A résumé or letter claiming shipment execution or partner communications would be
  unsupported.
- **Not changed:**
  - The Scout's recorded fit reason ("map well to shipment execution") stays in the history as written.
  - "Strong attention to detail", "Team-centric mindset" and "compliance first attitude" are traits under "You
    should have". Like the Scout before, they are not assessed as hard requirements under the existing materiality
    rule.

### The UI grouping could contradict preparation (fixed)
- **What was wrong:** the Jobs/Scout display moved a row to "Job duties" whenever its best-matching posting line was
  under a duties heading, even though gating still counted it as a hard requirement. That meant shown as a duty,
  blocking as a qualification. The display also used its own heading list and section walk, separate from the one
  that finds stated-but-unassessed hard requirements. For example, "In this role, you will need:" was duties in the
  UI and required in the gate.
- **Now:**
  - Groups come from `requirements.requirement_category`, the same classification `current_state`/`unresolved_mandatory`
    use. A correction may set the category to `duty`; only `required` items gate.
  - The posting's headings never move a row. A disagreement becomes a "Check type" note, for example "Listed under
    'You will' … the assessment treats it as a required qualification, so it counts toward eligibility."
  - Headings are read by one shared walk (`requirements.posting_items` / `heading_kind`). The gate's
    required-heading results are unchanged.
  - (Superseded by the nested-heading follow-up below.) Lines under an unrecognised sub-heading (for example "Hard Skills") stay as match candidates, so a requirement
    matches its own line and makes no claim. Before, it could match a weaker line in another section.
  - The match count reads "N of M required met".
- **Storage:** `assessment_corrections.category` (added in place to older databases; older rows read as before).
  `admin correct-assessment --duty`.
- **Regression tests** (`tests/test_ui_refinement.py`, 7 new):
  - a required row under a duties heading stays required, is flagged, and still holds the job when unmet;
  - a duty correction moves the row and the gate together and leaves the original intact;
  - the UI and the gate read headings the same way;
  - the unrecognised sub-heading case (from the saved Senior Financial Analyst posting);
  - category fallback;
  - the column migration and duty round trip.
  The new UI tests fail on the previous code.
- **Saved data rechecked:** across the four saved assessments with posting text, no "Check type" note remains.

### Phone fixes
- **Profile name:** on a phone the profile selector has its own full-width row under the name and account menu. A
  name longer than 30 characters is also written in full under the header, on phones only. The selector's
  accessible name stays "Profile", and its value is the full name.
- **Opening a job / Back to matches:**
  - A small in-page script (`st.html(..., unsafe_allow_javascript=True)`) remembers the list's scroll offset when
    View job is pressed and brings the job's heading into view.
  - After Back to matches it restores that offset on the same page of the list.
  - Nothing is stored or sent; it runs in the browser only.
- **Verified in Chrome device emulation (393 × 851, touch, 2× scale); this is emulation, not a physical-phone
  test:**
  - Fixture server, 15/15: opened the 7th job on page 2 at scroll offset 1992 px. Its heading and Back to matches
    were in view, and the list was hidden. Back returned to page 2 at 1992 px with that row on screen. A second
    round trip from another row was also restored.
  - Long name, 2/2 (phone and desktop).
  - Desktop, 8/8.
  - Copy of the saved data, 11/11 at phone and 11/11 at desktop width. The Specialist shows "2 of 2 required met",
    Required (2), Preferred (1) and Job duties (3), with no Check type note. Prepare is disabled with its reason.
  - No spending, reservation, or journey row changed.

## Follow-up (2026-11-27): nested headings in the requirement check

- **What was wrong:** any short non-bullet line reset the section. In the saved Flexport Senior Financial Analyst
  posting, "Hard Skills" and "Soft Skills" under "You Should Have" therefore dropped their bullets from the gate.
  Only the items that said "(required)" stayed. The check that finds stated hard requirements the assessment
  omits never saw the rest. "What We Require" (Palantir) was not recognised as a required heading, and "Core
  Responsibilities" was not recognised as duties. The gate also treated a whole bullet as optional when "is a
  plus" appeared in a later sentence of it. The display used a stricter rule.
- **Now (one walk, `requirements.posting_items`, used by the gate, the current state and the display):**
  - Typed headings (required, preferred, duties) start a section of that type.
  - Neutral sub-headings ("Hard Skills", "Technical skills", "Education", ...) keep the enclosing type. "Requirements
    > Hard Skills" bullets are required and checked. "Preferred qualifications > Hard Skills" stays preferred, and
    "Hard Skills" under duties stays a duty.
  - Bullets under a trait sub-heading ("Soft Skills", "Interpersonal skills") are listed but are traits. That is the
    existing materiality policy, applied by heading because "Excellent time management" matches the word-level
    `excel` pattern.
  - Closing headings (About, Benefits, Salary, legal notices) end the section.
  - Any other heading after a required section (for example Samsara's "An ideal candidate also has") gives kind
    `review`. Its material bullets are shown as "Posting lines to review" with the heading. They are not counted
    toward eligibility, because the posting does not say they are required. They clear when assessed or corrected.
  - One item-level rule (`item_preferred`): a marker in the first sentence makes the item preferred; a marker in a
    later sentence or inside a longer parenthesis does not.
  - `current_state` re-reads the saved posting text and adds newly found unassessed hard requirements to the
    recorded list. Recorded items are never dropped. The display's "Stated requirements not assessed" table is
    built from that same state.
- **Saved assessments checked (18 saved posting snapshots, 4 recommended assessments):**
  - Item types changed in 4 postings: Senior Financial Analyst (11 stated required, was 2), the two Palantir postings
    ("What We Require", "Core Responsibilities"), and Samsara (4 review lines). The Palantir and Samsara rows are
    questions or skips with no assessment brief, so no gate applies to them.
  - **No eligibility change:** Global Operations Associate and Specialist stay recommended; Transportation Strategy
    stays awaiting an answer; Senior Financial Analyst stays skipped. Its new Hard Skills items are all covered by
    the assessment, and its Soft Skills items are traits. No display note, no not-assessed line, and no review line
    appears for the current states.
  - No live disposition, correction, trace or spending record was modified, and no database write was needed.
- **Tests:** `tests/test_nested_headings.py` (14) covers:
  - Requirements > Hard Skills;
  - Requirements > Soft Skills;
  - Preferred > Hard Skills;
  - requirements to duties;
  - ambiguous headings;
  - gate/display agreement;
  - the partial preference marker.
  The earlier UI test that pinned the limitation now expects the matching "You Should Have > Hard Skills" line.
- **Not changed:** the Scout's one-time omission reminder lists only stated hard requirements, not review lines.
  The word-level `excel` pattern still matches "Excellent". Both would change paid-agent observations or
  materiality more broadly.
- **Known limitations (open):**
  - The skills matcher can still count "Excellent" as Excel: the word-level `excel` pattern in `_CONCRETE` has no
    word boundary. Under a trait sub-heading this no longer matters, but elsewhere such a bullet can still be read
    as a concrete qualification.
  - Run against the previous code, the new tests in `tests/test_nested_headings.py` fail only on import, because
    the new functions do not exist there. That does not show they detect the original behavioural regression: no
    test was run against the old behaviour through an unchanged interface.
  - The new "Posting lines to review" table (and "Stated requirements not assessed") has unit coverage of its data
    (`story.uncovered_lines`). It was not exercised in the reported browser walkthrough, because no saved
    recommended job has such lines.
