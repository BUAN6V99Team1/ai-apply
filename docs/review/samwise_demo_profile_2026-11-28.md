# Samwise Gamgee demonstration profile and line-level evidence selection (2026-11-28, offline)

No model calls; paid execution OFF. No existing candidate, answer, assessment, package or spending record was
changed.

## Source and import
- **Source:** `github.com/kzarkamanaya/resume-agent-demo`, file `resume_profile.md`, commit
  `b6d665dfd4bc2f4c1e3f7d2ec86f33ad460a671b` ("docs: add reviewed fictionalized demo profile"), SHA-256
  `cfb45c7b…6b4`.
- **Stored copies:** the original is kept byte-identical as `data/candidate/profiles/samwise_gamgee_resume_profile.md`.
- **Conversion:** it went through the normal upload conversion (`aiapply/ingest.py`), unchanged in wording. The
  result is `data/candidate/profiles/samwise_gamgee.md` (version `pv-2ce2ebec0cdeb22f`).
- **Registration:** it is listed as a separate built-in candidate (`samwise-gamgee`) in `candidates.json`, with the
  provenance above. Uploading the source file is recognised as identical to the built-in profile.
- **Identity:** the fictionalized identity and placeholder contact details are kept as given. The entries are the
  source's own wording and are not described as verified experience.
- **Distinctions preserved:** projects that describe generated or created datasets and proposed (not realized)
  recommendations keep that wording verbatim.

**Import information loss** (two defects found and fixed in the converter)
- **Contact details in evidence:** the source's `## Contact header` heading was not recognised as contact, so its
  phone, email and address became an "other" evidence record that models would see. It is now contact (the address
  becomes Location) and never evidence.
- **Front matter as records:** the YAML front matter (`kind`, `data_type`, `use_mode`, `project_scope`,
  `candidate_name`, `address`) became evidence records. A leading front-matter block is now metadata: a name or
  address goes to contact, and the other fields are named in an upload note ("stay in your original file and are
  not used as evidence"). `kind` is skipped silently, as before.
- **Version string unchanged:** files without front matter or a "Contact header" convert byte-for-byte as before,
  so Renata's uploads still match the built-in Renata.
- **What is left as a difference:** every content line is carried over verbatim (checked line by line). The only
  differences are the metadata above and normalized section names ("Professional experience" → "Work
  experience").

## Evidence granularity
- **Before:**
  - The Preparer's plan and citations addressed whole records: a job with 8 accomplishments was one
    include/condense/omit decision.
  - The Preparer could write fewer bullets for a "condensed" job, but which accomplishments it chose or left out was
    neither recorded nor checked.
  - That was too coarse for this profile.
- **Smallest change made:**
  - **Line refs:** every line of a record is addressable as `<record>.<n>` (for example `job-02.9`). It resolves to
    that line with the record's title and context lines (Location, Dates, or an education record's
    institution-and-year line), so employer, role, dates and source context stay attached.
  - **Who sees them:** the Preparer's evidence view and the Judge's input list multi-line records as lines, each
    with its own ref, with no duplicated text. The Scout's view is unchanged.
  - **Plans and citations:** both may use line refs. At release, a cited line is covered by its own plan entry or,
    failing that, by its record's include/condense. A line the plan omits cannot be cited.
  - **UI:** "Evidence selected for this job" labels a line as "record title — line", with its reason and cited
    marker.
- **Cost:** model input grows with the ref strings (estimated at 4 characters per token):
  - Dana: about +245 tokens;
  - Renata: about +134 tokens;
  - Samwise: about +1,470 tokens (33,244 characters for its 28 records).

## What was verified (offline; SCRIPTED where stated)
- **Import** (`tests/test_samwise_selection.py`):
  - the stored source matches the recorded SHA-256;
  - the built-in profile equals a fresh upload conversion;
  - no contact or front-matter value appears in model-facing evidence;
  - all content lines are present: 12 projects, 4 education entries with coursework, and 3 jobs with all their lines.
- **Line refs:**
  - they resolve with their context;
  - an out-of-range line is refused;
  - the Preparer and Judge views carry line refs;
  - the plan check accepts lines covered by their record, refuses a cited line the plan omits, and refuses unlisted
    citations.
- **Two contrasting selections:** SCRIPTED (`tests/samwise_fixture.py`), written by the test author, run through the
  real account search and preparation path with two fictional postings: a Data Analyst in research analytics, and a
  Production Engineer in bottling operations.
  - Both queued, each with a real render: the first résumé measured 3 pages, a second plan dropped lines "to fit two
    pages", and the second résumé measured at most 2 pages.
  - The plans differ at line level, each line with a job-specific reason:
    - Pinecrest's line-layout accomplishment (`job-02.9`) is included for the production job and left out for the
      analytics job.
    - The data-extraction line (`job-01.3`) is included only for analytics.
    - The fill-quality SPC project is included only for production.
    - The funnel analysis is included only for analytics.
    - The Pinecrest job is condensed for analytics and included for production.
  - Selected lines are quoted verbatim, so the course lines (e.g. "(SYSM 6334)", "(BUAN 6320)") and the
    generated-data project lines ("Generated an eight-week production dataset…", "Built a sourcing dataset…",
    "Created a six-month event dataset…") keep their meaning.
  - The allocation is driven by the scripted relevance choices and the measured page count, not by a fixed number
    of bullets per job.
- **Browser** (isolated fixture account, Chrome, desktop 7/7 and phone 7/7):
  - the profile view shows individual accomplishments and coursework;
  - each job's "Evidence selected for this job" shows line-level entries in Included / Condensed / Left out with
    reasons;
  - "How the selection changed" shows the page-limit trade-offs.
- **Regression suite:** 494 offline tests pass.

**Not verified:** whether a live Preparer uses line refs, chooses well, or tailors meaningfully. The scripted runs
show only that the system can represent, check and display such choices.

## Smallest useful live test (not run; needs authorization)
- **What:** two Preparer runs for Samwise, one per fictional posting above. Use the same isolated
  experiment-authorization harness pattern as the fixed-case support check: the production Preparer, Judge and
  renderer, a seeded selected posting, and no Scout, board fetch or comparison.
- **Cap:** $0.25 in total; each preparation was about $0.05–0.06 live for Renata, before comparison.
- **What to observe:**
  - whether the model plans and cites line refs;
  - whether the two selections differ for job-relevant reasons;
  - whether generated-data and coursework wording survive drafting and the Judge's review;
  - the actual input cost of the larger evidence view.
- **Cheaper option:** one preparation (production posting, at most $0.15). It cannot show the contrast.
