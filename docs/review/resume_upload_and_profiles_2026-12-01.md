# Ordinary résumé upload, candidate deletion, demo-profile restore (INC-020, 2026-12-01)

The private résumé that triggered this was examined only locally. It is not in Git, and neither is its text, its
contact details or any screenshot of it. The committed tests use a fictional résumé with the same structure
(`tests/test_profile_lifecycle.py`).

## Why the résumé was rejected

The old rule was "3 or more posting words and 0 date ranges → job posting". The résumé used the word
"requirements" three times in ordinary bullets ("regulatory requirements", "user requirements" and similar). Its
dates were written as "Month 2nd YYYY – …" and "| YYYY |", which the date pattern did not recognise. So the rule fired,
although the file had four recognised résumé headings, six degree and school mentions and several years. A fifth
heading, "STATISTICAL & ANALYTICAL PROJECT EXPERIENCE", was not recognised either.

## What changed in classification and parsing (`aiapply/ingest.py`, `aiapply/candidates.py`; `ingest-2026-12-01`)

- **Dates:** "Month 2nd YYYY", "MM/YYYY" and "Expected <Month> YYYY" are recognised.
- **Headings:** headings that look like headings (ALL CAPS or `#`, at most six words, no sentence punctuation) are
  recognised by keyword. A heading mentioning projects goes to Projects, even if it also says "experience".
- **Posting detection:**
  - "requirements", "responsibilities", "qualifications", "preferred" and "required" are weak signals;
  - a job posting needs phrases addressed to an applicant ("about the role", "you will", "apply now", "equal
    opportunity"…, with "benefits" and "compensation" counted only as headings) **and** almost no résumé structure
    (its own headings, education, dates);
  - a document with both shows its extracted entries and saves after "This is my candidate résumé".
  - Extraction failures (scanned or protected PDFs) and unsupported formats keep their own messages.
- **Parsing:**
  - a second degree line starts a new education entry, so each degree keeps its own school line, and an expected
    degree keeps "Expected 2026";
  - "Technologies: …" under a project stays with that project;
  - skills written as a category line followed by an items line are read as labelled groups;
  - a "City, State" line under the name is contact, not evidence;
  - PDF page numbers, a name repeated as a page header and blank lines at page edges are dropped, and a bullet that
    continues at the top of the next page is joined.
- **Unchanged:** both fictional built-in profiles convert exactly as before; only the converter version line differs.
  Duplicate detection also matches the same original file, or the same evidence converted by an older converter
  version, so re-uploading a file still finds the existing profile.

## Delete candidate and restore the demo profile

- **Where:**
  - **Delete candidate** is next to View profile and Upload profile (Jobs page). It opens one confirmation that names
    the candidate, lists what is removed and kept, and requires typing the name.
  - **Restore Samwise Gamgee demo profile** is in the same row, and on the empty-account screen.
- **Removed:**
  - the profile, all its versions and uploaded source files;
  - jobs, assessments and exclusions;
  - searches, rechecks and preparations, with their files;
  - questions and saved answers;
  - applications, drafts, documents, reviews and comparisons;
  - candidate-specific caches (rule-based documents), progress, request IDs and background-preparation records.
- **Kept:** other candidates, other accounts, settings, the app spending ledger and limits, the `spend` records, the
  spending-counter baseline, and the reset audit (counts only).
- **Guards:**
  - deletion is refused in the service while a search, recheck, preparation or comparison of that candidate is
    running, or while a request is unsettled (the message points to recovery for an interrupted preparation);
  - it holds the candidate's lock, so nothing new starts meanwhile, and preparation refuses to start while a clearing
    action holds the lock;
  - repeated clicks do nothing more.
- **Built-in profiles:** a deleted built-in is recorded (`removed_builtins`) and is no longer re-provisioned when the
  account loads. **Restore** identifies Samwise by its bundled ID, never by name, and adds the profile only. An
  uploaded profile named "Samwise Gamgee" is untouched; the restored one gets a "(synthetic)" suffix. Restoring when
  it is already there selects it.
- **Empty account:** an account with no candidates shows an "Add a candidate" screen with upload and restore.

## Verification

- **Tests:** `tests/test_profile_lifecycle.py` (10), covering:
  - the false classification, similar layouts, a real posting and a mixed document;
  - page-break bullets in a generated PDF, degrees and dates;
  - deletion with re-upload, the active-work guard;
  - Samwise deletion, restoration and the namesake case, and the empty account.

  The pin tests compare conversions apart from the version line. Full suite: 750 OK.
- **Browser** (Chrome, isolated fixture data, scripted model, no paid calls): desktop 20/20 and phone 20/20 for
  steps A–N. Covered:
  - uploading the real PDF into the isolated copy and checking its extracted entries;
  - selection after upload, an identical re-upload, deletion, reload, a clean re-upload;
  - Samwise deletion, reload, restore and restore again;
  - the other account, the ledger and the counter unchanged;
  - refusal during preparation, and the empty account.

## Remaining limitation

Classification is still a deterministic heuristic, without OCR or a model. A scanned PDF is refused with its own
message. An unusual mix of posting phrases and résumé structure asks for confirmation rather than guessing.
