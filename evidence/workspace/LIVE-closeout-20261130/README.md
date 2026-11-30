# LIVE: MVP closeout (2026-11-30)

$10.00 shared authorization from ledger total $3.602082 (application-wide allowance set to $13.602082; it replaced all
earlier authorizations). Normal service path (`Workspace.find_more`, `recheck_answered_jobs`, `prepare`), model
`gpt-5.4-mini`; every phase backed up the databases first and left no open reservation. **Do not rerun.**

## Spending (ledger)

| Phase | Account / profile | What | Requests | Cost | Result |
|---|---|---|---|---|---|
| S2 | Sathya / Samwise | regeneration (résumé organization) | 5 | $0.043825 | stopped: the same "Projects"-headed draft resent 3 times; earlier package restored |
| S2b | Sathya / Samwise | retry after an actionable message | 6 | $0.060962 | stopped: an education record's lines decided in alternating subsets; restored |
| S2c | Sathya / Samwise | retry after recording undecided lines as left out | 5 | $0.039041 | stopped: the same "Projects"-headed draft again; restored |
| S2d | Sathya / Samwise | retry after organizing entries by record kind | 16 | $0.096012 | stopped at 16 steps on citation-granularity refusals; restored |
| S2e | Sathya / Samwise | retry after removing granularity-only refusals | 12 | $0.111262 | **queued**, Judge CLEAR; comparison preferred AI Apply for both documents |
| J1 | demo-test / Jordan | first Find more jobs | 31 | $0.186714 | 3 matches, 2 questions, 4 skips |
| J2 | demo-test / Jordan | test answer saved; recheck | 3 | $0.033602 | stopped: the open session had $0.03 left (fixed: a new session opens) |
| J2b | demo-test / Jordan | recheck again | 6 | $0.057647 | recommended (reasonable); the answer is cited for two requirements |
| J3 | demo-test / Jordan | second Find more jobs | 29 | $0.200037 | 4 → 10 active, no duplicates |
| J4 | demo-test / Jordan | prepare Fictiv Inventory Planning Manager | 13 | $0.072180 | **queued**, Judge CLEAR; comparison: rule-based résumé, AI Apply letter |
| J5 | demo-test / Jordan | dismiss 2, Find more jobs, restore 1 | 7 | $0.054848 | 7 → 10 (target reached); dismissed excluded; restore → 11 |

Total **133 requests, $0.956130 known, $0 uncertain**. Failed Samwise attempts cost $0.239840 and the failed recheck $0.033602;
each was followed by a fix verified offline before one bounded retry.

## Samwise, corrected again (`samwise_v3/`)

Run `prep-20261130T140021Z-349c2d` (regenerates `prep-20261130T121409Z-4a3492`, which regenerated
`prep-20261130T052711Z-dc3a4e`; both earlier packages and reviews are kept as earlier versions). Experience, Projects
(real titles), Education (M.S. in Business Analytics and AI "expected 2026", M.S. Systems Engineering, B.S. Mechanical
Engineering) and Skills; "Created a six-month event dataset" and "testable recommendations" keep the generated-data
and proposal qualifications. Résumé 2 pages, letter 1. Remaining style points (not facts): a "Skills" group line under
the SKILLS heading; the first degree repeats its title in its bullet.

```
201214a6a4c8c47414c65c2c8ddf61165fb3c2184060710213724b251ea8bc8e  samwise_v3/resume.pdf
b2b3e98b39513ac4511cc545e7f69cc5a2139e819e27e4fbd2daa52a01be6a8d  samwise_v3/cover_letter.pdf
```

## Jordan Ellery (fictional PDF upload, `jordan/`)

Uploaded through the UI into the `demo-test` account: roles, dates, education and certifications read; contact
details not evidence; the identical PDF recognised; a copy of Dana's built-in profile file was recognised as identical
to "Dana Whitcombe" (not duplicated). Searches `search-20261130T134137Z-68a313`, `search-20261130T140521Z-a1006c`,
`search-20261130T141002Z-7f8cf6`; recheck `search-20261130T140407Z-e63fc8`; preparation
`prep-20261130T140827Z-05a01d` (Fictiv, Inventory Planning Manager, reasonable, one disclosed gap).

Memory path (fictional TEST INPUT, written down before use in the account's notes): question "Do you have a valid
driver's license and reliable transportation?" (Zipline Field Operations Supervisor), answer "Yes. I have a valid U.S.
driver's license and reliable personal transportation." The recheck cited the answer (`ae:mem-1597effb2d@v1`) as
candidate_confirmed for that requirement and, more loosely, for "travel between sites"; the job became a reasonable
match. The U.S. Person question was left unanswered on purpose and stays pending.

```
8cc03ef3f7acf7e1551d6cbbf2a9b21c5c84e5800153b53ba1ccc7b029947eb3  jordan/package/resume.pdf
b98901caedcd7cca640cf5630d244630a7d1ae0e448ed606241a19fa9612eb43  jordan/package/cover_letter.pdf
9847c8f25eaba1376b9d13edd8b33b643434ee28e820f29bb5fc4ccb88dbce8d  jordan/rule_based/resume.pdf
b940d8134a59792fe381b865744c4b8e933e02a6adae54b6d61ce3ae65811b7e  jordan/rule_based/cover_letter.pdf
```

Inspection: résumé with Experience, Projects (the pilot keeps "Proposed and ran"), Education and Skills; letter specific
to the role. The résumé's second page holds only the Skills section (layout, not facts).
