# UI redesign plan (M4 presentation milestone, 2026-11-27)

Focused on presentation. No agent, ledger, or storage behaviour changes. Every sentence is built from
recorded facts (`aiapply/story.py`); there are no model calls for explanations. Unknown facts are shown as
"not recorded for this run".

## Frame (every page)
- Header row: **AI Apply** · profile selector (the name appears once) · signed-in name · Sign out.
- Navigation: stateful `st.tabs` (Jobs | Scout | Preparer | Judge | History & Memory | Evaluation | Deployment).
  Opening something from History sets the tab and the shared selected run.
- Run-related pages (Scout, Preparer, Judge) begin with a run card in ordinary language
  ("Prepared application · Global Operations Associate at Flexport · Nov 27, 2026, 01:02 UTC · Ready for your
  review") and a **Run** selector listing the profile's older runs. All three pages read the same selection.
- Raw IDs, hashes, file paths, tool names, and JSON go only under **Technical details** expanders.

## Wording
| Internal | Shown |
|---|---|
| queued / awaiting_review | Ready for your review |
| returned_to_scout | Needs another look (with the recorded reason) |
| needs_attention (claims) | Needs another look: claims still unsupported |
| review invalid / review_validation_failed | Review could not be validated (not a finding about the candidate) |
| blocked / clear | Changes needed / Passed review |
| search_finished, stopped | Search finished / Search stopped early (+ reason) |
| technical_failure | Stopped by a technical problem |
| Previous / Next | Earlier decision / Next decision |
| deterministic tool / check | software check (spending protection, posting availability, document length) |
| tool names | human action labels ("Read a posting"), tool name in Technical details |

## Jobs (fixed order)
1. **Your profile**: profile selector lives in the header; View profile · Upload profile.
2. **Find jobs**: one-line summary of the latest search, one primary button (Find jobs / Continue search),
   "Search cost limit $0.25"; balances and administrator configuration collapsed.
3. **Your jobs**: one count line ("1 available match · 5 waiting for your answer · 1 prepared application"),
   then subtabs with the same counts: Matches | Needs your answer | Prepared | Dismissed.
   - Matches: 10 per page, compact card (title, employer · location, one-line fit), Open posting ↗ (new tab),
     View details, Dismiss. The open card shows **Prepare résumé & cover letter**, the current requirement
     table, and the full description (expander). Only recommended, current, unprepared jobs are listed.
   - Needs your answer: job list → one job's current question, why it matters (the requirement it decides),
     answer kept in session while navigating, Save / Skip, then Resume (paid, explicit). Jobs needing another
     look (returned, held, unresolved claims) appear here with their reason. Superseded questions and
     correction notes are not shown here.
   - Prepared: title, employer, date, status; Open shows "Ready for your review. Nothing has been submitted.",
     both downloads and text previews, Mark applied, Delete (confirmation), Open run. A successful preparation
     switches to this tab with the application open.
   - Dismissed: Restore.

## Scout
Outcome summary (assessed · matches · questions · skipped · why it stopped) → selected job (decision and
recorded reason; **Current assessment** table after corrections; **Original Scout assessment** separately,
with superseded gaps labelled; posting link; **Posting availability check** result and time, labelled as a
software check) → **Why an agent helps here** → timeline → selected decision. For a preparation run the page
shows the search run in which the Scout assessed that job (only Scout events; never Preparer events).

## Preparer
Outcome sentence from facts → milestone strip (only steps that happened) → revision card per Judge-driven
revision (concern, evidence, original sentence, revised sentence, next review) → feedback loops exercised in
this run → Why an agent helps here → timeline → selected decision → draft versions and pages (secondary).

## Decision view (Scout and Preparer)
Timeline rows distinguish **model choice** (selectable), **information returned** (tool or Judge), and
**software rule** (refusals, availability, saving). The selected decision has four parts: What it learned ·
Options available (tools offered on that turn, from `tool_sets.json`; "not recorded" otherwise) · What it
chose (action + recorded reason) · What happened next. Initial selection: the decision for the selected job
(Scout) or the first decision after Judge feedback (Preparer). Earlier decision / Next decision buttons.

## Judge
"Checks document claims against the candidate's evidence." Rounds ("Review 1 — Changes needed"), each finding
as Claim → Evidence → Feedback → Preparer's response → Recheck; invalid reviews say "Review could not be
validated" and keep the unaccepted output collapsed. Version binding and validation under Technical details.
Known limitations: documented Judge misses (INC-005, INC-013).

## History & Memory
Subtabs. History: readable rows (date, profile, what, outcome) with Open run / Open application.
Memory: Waiting for your answer · Saved answers (scope, reuse) · Skipped (not used as a fact) · collapsed
Earlier and superseded questions; provenance under Technical details.

## Evaluation and Deployment (project level)
Evaluation: formal evaluation status (pending items marked pending), development evidence including the first
real job end to end, documented misses, deliberate-failure experiments, measured costs; tests are not accuracy.
Deployment: Graphviz architecture diagram; sign-in, isolation, storage, secrets, spending protection in plain
language; implemented vs pending; operational controls and configuration for administrators only.

## Verification
Offline AppTest journeys (counts agree, current vs original assessment, event ownership, exact revision,
offered tools from the trace, profile switch and History open update every page, zero model calls while
browsing, no raw values outside Technical details) and a Playwright pass over a copy of the saved real data
with paid execution off (desktop and phone screenshots, downloads byte-identical, data and spending unchanged).
