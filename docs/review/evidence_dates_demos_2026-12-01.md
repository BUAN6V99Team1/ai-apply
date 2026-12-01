# Evidence reaching the documents, dates and invalid reviews, resetting demo candidates (INC-021, 2026-12-01)

The uploaded résumé in this incident is personal data. It was examined only locally; its text, extracted records and
screenshots are not in Git. The committed tests use fictional profiles. Historical packages, reviews and verdicts
are unchanged.

## 1. The underfilled résumé (uploaded profile, Zipline Supplier Quality Engineer, `prep-20261201T215147Z-04faea`)

Traced from the PDF to the package:

| Omitted from the résumé | Where it was lost |
|---|---|
| Both master's degrees, the projects, and three of the five skill groups | **Never supplied.** The handoff gave the Preparer only the lightweight Scout's four references (`job-01`, `edu-03`, `skill-01`, `skill-05`) and no list of the other records, so it requested only those four. After the first draft, software noted "education records not cited: edu-01, edu-02", but only as a passing remark, which the model ignored. |
| A Skills section | **Planned but not drafted for the résumé.** `skill-01` and `skill-05` were planned ("condense") with no target document; `skill-05` reached only the summary, and both went into the cover letter. |
| One role line, and most role details | Six role lines were left out because no decision was given for them (recorded as a software default); the résumé kept five bullets. |
| The degree entry's real content | **Validation:** the first draft was refused because "Bachelor of Science … needs at least one bullet", so filler was written ("Completed a mechanical engineering degree relevant to…"). |

- **Cover letter only:** `job-01.5`, `.6` and `.9` and `skill-01` were cited only by the letter.
- **Rendering and packaging:** the draft and the PDF were compared passage by passage, and nothing was dropped.
- **Why the page-space feedback didn't help:** it only looked at the last page of multi-page documents. The released
  page measured 52% full.

## 2. Priya Raman (Sila Nanotechnologies, `prep-20261201T214159Z-23bdf0`)

- **No run date:** the Judge and the comparison received no as-of date, so "June 2020 – Present" couldn't be turned
  into a duration. The arithmetic itself was not at fault: Process Engineer June 2020 – February 2022, then
  Continuous Improvement Engineer March 2022 – Present, is 6 years 6 months as of 1 December 2026 (6 complete
  years). The occupational scope (process and continuous-improvement engineering) was not what the reviewers
  questioned; the duration was.
- **Review 1 was invalid:** its finding quoted "six years", but the résumé said "6 years".
- **The rejected findings still reached the Preparer:** the Preparer's next action was "remove the unsupported
  duration claim", so résumé v2 dropped a supported claim. The letter still said "six years", review 2 passed it,
  and the comparison then questioned it without a date.
- **The UI:** it showed the review as "not used", but did not say that the following edit was the Preparer's own
  rather than a Judge correction.

## What changed

- **Profile index** (`aiapply/preparer/agent.py::_opening_message`): the handoff lists every profile record (ID,
  section, title, and degree status), stating that the Scout's references are a starting point, not a limit. A
  content rule asks the Preparer to consider relevant work, completed and expected degrees, skills and projects, and
  not to drop relevant qualifications to save space.
- **Document-specific plans:** each include or condense item records `use_in` (résumé, cover letter, or both).
  Software reconciles the plan with the résumé (`PreparerWorld._planned_but_absent`): anything planned for the
  résumé but not cited there is reported. This is a release check that runs before any paid review. The Preparer
  adds the item or revises the plan with a reason. Plans recorded before this change have no `use_in` and are not
  checked.
- **Education and certification entries** may consist of degree, institution and date or status alone, with no
  filler bullet. Work and project entries still need content.
- **Page use** (`render.page_use`): a one-page résumé under about 65% full gets a note listing the profile records it
  doesn't use, with degree status, and telling the Preparer to include the relevant ones and leave out the rest.
  It never asks for filler, larger fonts, page counts or minimum length.
- **Dates** (`aiapply/dates.py`): "Present" means the run's as-of date. Month and year precision are kept, and
  year-only ranges are marked approximate. Overlapping roles are counted once, only work counts as professional
  time, and degrees are labelled completed or expected. The Preparer (DATE FACTS), the Judge and the comparison
  (`date_context`) receive the same facts. The Judge instructions (`dates-2026-12-01`) treat these as established
  elapsed time, report a scope concern as scope rather than a date problem, and require excerpts quoted exactly.
- **Invalid reviews:** the Preparer no longer receives the findings of a rejected review, and is told not to change
  the documents because of it. The rejected output stays in the trace and on the Judge page as diagnostics.
- **The Judge page:**
  - a later clear review reads "This review requested no further changes to these versions";
  - an edit after an invalid review is labelled the Preparer's own, not a Judge correction.
- **The comparison:** rubric `compare-2026-12-01` treats leaving out relevant evidence as a weakness ("a shorter
  document is not better merely because it omits more"), uses the same date context, and asks whether a claim is
  contradicted or only not established.
- **The Preparer page:** "Plan and documents, record by record" shows the plan (for the résumé, the letter or both,
  left out with the Preparer's reason, "software default", or not considered) next to whether each document cites
  the record. The passages below it show exactly what is said.
- **Parsing** (found by the real verification): a role line wrapped after "June 1st 2015 –" lost its end date. The
  continuation line ("August 1st 2022 | 40 Hours/Week") looked like a new role line, so the title was cut and every
  review then failed on quotes of the full range. Lines ending in a dash or "to" now continue onto the next line,
  and entry titles may be up to 180 characters. Re-uploading the same file is treated as identical only if it still
  converts to the same evidence.
- **Reset all demo candidates** (Jobs page, beside View profile, Upload profile and Delete candidate, and on the
  empty-account screen):
  - one confirmation listing each demo and what is cleared or restored;
  - all bundled demos come back with their original content and no activity, and deleted demos are restored;
  - demos are identified by their bundled ID and kind, so an uploaded "Samwise Gamgee" is untouched;
  - uploaded candidates, other accounts, spending records, limits and the counter baseline are kept;
  - it is refused as a whole while any demo has active work, and every demo's lock is held during the reset (the
    purge no longer releases the caller's lock);
  - it is repeat-safe.
- **The dropdown** lists the canonical Samwise first. After the reset, Samwise is selected.

## Verification

- **Offline tests:**
  - `tests/test_evidence_dates_demos.py`: dates (six years, the thresholds, precision, overlaps, coursework,
    degrees), the reviewer date context, invalid reviews, the profile index, education entries, plan reconciliation
    and `use_in`, page-use feedback, render preservation, and the demo reset (namesake, financial records, repeats,
    active work, original content);
  - `tests/test_profile_lifecycle.py::TestWrappedRoleLine` (fictional).
- **Browser, fixture data:** demo reset 8/8 on desktop. On a phone, the one check that read the dropdown immediately
  after the reset failed on timing; the same ordering check passed after a reload.
- **Browser, isolated copy of the data:** the plan table, the Systems Engineering master's planned and in the
  résumé, the projects left out with the Preparer's reason (no software-default label), and both Judge-page
  wordings.
- **Real model** (isolated copy; $0.202051 of the $0.75 cap; $0 uncertain):
  - **Before the parsing fix:** the uploaded-profile preparation ended "needs attention" after three invalid reviews,
    each quoting the truncated role title.
  - **Priya, Sila:** queued. Review 1 blocked a claim, the Preparer revised, and review 2 was clear. Résumé 2 pages
    (89% of its last page), letter 1 page.
  - **After the parsing fix** (profile updated, job rechecked, `prep-20261201T230537Z-00b61f`): queued; first review
    clear. Résumé 1 page, 71% used:
    - Experience: the role, 3 bullets;
    - Education: the completed Systems Engineering master's, the expected Analytics/AI master's (labelled
      expected, 2 supported details) and the bachelor's, with no filler bullets;
    - Skills: one section.

    The projects were left out with the reason that they are not relevant to supplier quality. The comparison
    preferred AI Apply for both documents, with the same as-of date.

## Remaining

- Role lines the Preparer leaves undecided are still recorded as left out by software default (6 of 10 in the
  verified run). They are labelled as such in the UI, but nothing yet prompts the Preparer about them unless the page
  is under about 65% full.
- The existing uploaded profile in the live account keeps its old conversion until it is uploaded again (or
  deleted and uploaded).
