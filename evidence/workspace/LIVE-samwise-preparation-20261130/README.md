# LIVE: one Samwise preparation (final MVP integration, 2026-11-30)

Run once, under the user's $1.00 total authorization for this milestone, then **intentionally regenerated once** after
the heading fix (see "Corrected version" below). **Do not rerun either.**

- Candidate: Samwise Gamgee (built-in fictional demonstration profile, `pv-2ce2ebec0cdeb22f`).
- Job: DoorDash, *Associate Manager, Marketplace - Restaurant Growth Strategy & Operations*
  (`greenhouse:doordashusa:8368010`), a **reasonable** match with one disclosed gap (4-6+ years in a problem-solving
  role), assessed in `search-20261130T035003Z-ff52aa`.
- Run: `prep-20261130T052711Z-dc3a4e`, normal service path (`Workspace.prepare`), model `gpt-5.4-mini`
  (API-reported `gpt-5.4-mini-2026-03-17`).

## Outcome (from the run's records)

| | |
|---|---|
| Status | **queued** (awaiting the candidate's review; nothing submitted) |
| Requests | 14: Preparer 12, Judge 1, blinded comparison 1 |
| Cost | **$0.121316 known**, $0 uncertain (comparison $0.014216) |
| Judge | CLEAR on the first review (no corrective cycle in this run) |
| Drafts | resume-v1 -> v2 -> v3 (citation/plan repairs refused by the tools, then fixed by the Preparer), cover_letter-v1 |
| Pages | résumé 2, letter 1 (package files equal the reviewed renders byte for byte) |
| Rule-based version | `baseline-rules-2026-11-30b`, résumé 2 pages, letter 1 |
| Blinded comparison | preferred the AI Apply version for **both** the résumé and the letter (one reviewer call; not an evaluation) |

The PDFs: `package/` (AI Apply) and `rule_based/` (no model). SHA-256:

```
925cca08ce62183652e9676acff0b351f7c14b1478fb3b2506550e203f8e54a6  package/resume.pdf
0ba73acfa73f6b837374a73fa0f4aa0da59be0a4fa2971f2338ab9b42f95d24a  package/cover_letter.pdf
ec9ac8a23980fe943ceac347873a3fd57983c43f2e4c8de4d5f871d2b1580089  rule_based/resume.pdf
3f4d5b06359a2b5220a57f403abbb9c82730f0b0eff8ffdb65e088a0a0f52897  rule_based/cover_letter.pdf
```

## Inspection (Claude Code, every page)

- The letter is specific to the role and cites real experience. It doesn't mention the years gap (acceptable; it claims
  nothing about it).
- **Defect:** in the résumé, the project entries are headed only "Projects" (three times) with no project names, and they
  sit inside the Experience section. The Preparer gave each entry the section word as its heading, although the tool
  schema asks for the role/project line. **Fixed offline:** `PreparerWorld._heading_problem`
  (`aiapply/preparer/tools.py`) now refuses such a draft and names the cited record's title; the model chooses the
  wording (`tests/test_preparer.py::TestEntryHeadings`).
- **One additional attempt (allowed after the fix) sent no request:** identical inputs (candidate, profile version,
  posting and posting text, saved answers) reopen the saved package by design (`reuse_decision`); an explicit new
  version applies only when an input changed. The safeguard was not overridden. $0 spent.

Ledger: $3.341851 at the start of the milestone, $3.463167 after; milestone spend **$0.121316**; remaining under the
$1.00 authorization **$0.878684**. The account allowance was set once, $4.769394 -> $4.341851 (start + $1.00), so paid
work is refused at that cap.

## Corrected version (follow-up, 2026-11-30): the current download

The user asked for the demonstrated package itself to be corrected. A small explicit option was added for this:
`Workspace.prepare(..., regenerate_reason=...)` (`python -m aiapply.admin prepare --regenerate REASON`). Without a
reason, identical inputs still reopen the saved package. With one, the current package is kept as an earlier version
(`superseded_packages`, with that reason) and the job is prepared again through the normal path. If the new attempt
does not queue a package, the earlier one becomes current again (`HistoryStore.restore_superseded`).

| | |
|---|---|
| Run | `prep-20261130T121409Z-4a3492` (regenerates `prep-20261130T052711Z-dc3a4e`; same profile version, posting and saved answers) |
| Status | **queued**: the current download in Jobs → Prepared |
| Requests | 16: Preparer 14, Judge 1, blinded comparison 1 |
| Cost | **$0.138915 known**, $0 uncertain (comparison $0.013949); cap for this attempt $0.25 |
| Judge | CLEAR on the first review of the exact final pair (`resume-v2`, `cover_letter-v3`); the earlier verdict was not reused |
| Pages | résumé 2, letter 1 |
| Heading check, live | the Preparer again headed the three projects "Projects"; `save_resume_draft` was refused twice (events 62 and 64), naming each record's title; the model then saved the entries under their real titles |
| Rule-based version | the same files as before (same inputs, `baseline-rules-2026-11-30b`; hashes identical to `rule_based/`) |
| Blinded comparison | preferred the AI Apply version for both documents (one reviewer call; not an evaluation) |

Corrected PDFs in `corrected/`, SHA-256:

```
c32ed193bba77d23488957dbd50d0f8bb57a55fa8b786f1238a343adb6703478  corrected/resume.pdf
ae534f1aceb6f7066ff70985ea8093fcd89810f9b90cce855942788e1147ac4f  corrected/cover_letter.pdf
```

Inspection (Claude Code, every page): the three projects are titled *E-Commerce Checkout Funnel Analysis*, *Inventory
Demand and Reorder Dashboard* and *Supplier Sourcing Scenario Model*, each marked "Project", and their generated-data
wording is kept ("Created a six-month event dataset", "Generated 24 months of ... records"). Remaining observations,
not defects in the facts: the projects and a one-line "Skills" entry are placed inside the Experience section, and
this version has no education section (a selection choice; nothing is claimed about a degree). No further attempt.

The original package (`package/`) and its CLEAR review are unchanged and still open from History (its Preparer page
says it is an earlier version). Ledger after: $3.602082; milestone spend $0.260231; remaining under the $1.00
authorization **$0.739769**. Paid execution was left as the user set it (on for the normal local app).
