# LIVE: one Samwise preparation (final MVP integration, 2026-11-30)

Run once, under the user's $1.00 total authorization for this milestone. **Do not rerun.**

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
