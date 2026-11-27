# Design references (public pages, read 2026-11-27)

Only public pages were read, with no accounts, uploads, or purchases. Each pattern is recorded from the page's
own text. These are patterns, not brands to copy.

| # | Source | Loaded | Use |
|---|---|---|---|
| R1 | GOV.UK Design System, Task list: https://design-system.service.gov.uk/components/task-list/ | yes | status and next action per row |
| R2 | GOV.UK Design System, Summary list: https://design-system.service.gov.uk/components/summary-list/ | yes (page cut at about 40k characters; the last points were summarised by the fetch tool) | key facts with change actions; summary cards |
| R3 | Primer (GitHub), Timeline: https://primer.style/product/components/timeline/ | yes | activity timeline |
| R4 | GitHub Docs, Reviewing proposed changes in a pull request: https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/reviewing-changes-in-pull-requests/reviewing-proposed-changes-in-a-pull-request | yes | document review, comments, re-review |
| R5 | USAJOBS search help: https://www.usajobs.gov/help/how-to/search/ | **no useful content** (a redirect stub to a help centre on another host; not followed) | intended for job lists; not used |

No job-search interface was reviewed successfully (R5 failed), so the job-list proposal below rests on R1 and R2,
which are general list patterns, not job-board evidence.

## Patterns and how they apply

**Profile and workspace navigation**
- R1: "the whole row is linked, allowing users to select anywhere within it". Status sits at the right of each row
  in sentence case. Completed items are plain text, so incomplete ones stand out.
- For our app: Needs your answer rows become whole-row links with a right-aligned status ("Question waiting",
  "Answered — resume when ready"). This replaces five red "Open" buttons (audit B2).

**Compact job lists and details**
- R2: a key, value, and action per row. When information is missing, the value shows an action ("Enter contact
  details") instead of a "Change" link. Summary cards put a title and two or three short actions in the header.
- For our app: a match card shows title, employer, and location, then a three-row summary (Fit · Requirements met
  · Open question), with at most two header actions (Prepare, Dismiss). A missing piece of evidence becomes an
  action ("Answer 1 question") rather than a warning paragraph.

**Document review**
- R4: each file has a "Viewed" control, and "If the file changes after you view the file, it will be unmarked as
  viewed". Reviews end in one explicit choice (Comment, Approve, Request changes).
- For our app: the Prepared view could let the candidate mark each document "Reviewed". A new version clears that
  mark, matching our exact version binding. Mark as applied stays a separate explicit action. This is a
  **proposal** that needs a small state change, so it is not in the mockups as a working feature.

**A readable activity timeline**
- R3: a vertical list where each item has a badge (icon plus colour variant) and a body sentence ("Mona added the
  first commit"). Timestamps are muted, with the exact time available. Each event has a permalink that highlights
  its badge.
- For our app: one left-aligned list. Each step has a small badge for its kind (model choice, information returned,
  software rule) and one sentence. The selected step is highlighted with a ring, not a full red button (audit A1,
  A2). A per-step anchor would make "show me decision 7" linkable.

**Feedback and revision comparison**
- R4: a line-level diff (unified or split) with comments anchored to lines, followed by a re-review when the content
  changes.
- For our app: show the Judge's finding anchored to the exact phrase, the word-level change (deleted and inserted),
  and the recheck result in one block, and reuse that block on the Judge page (audit B1, B5).

These patterns are used in `design/mockups/jobs_page.html` and `design/mockups/preparer_page.html`.
