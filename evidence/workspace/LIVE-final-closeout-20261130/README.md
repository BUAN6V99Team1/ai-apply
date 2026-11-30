# LIVE: final closeout check (2026-11-30)

One normal fresh preparation on the final code, in the isolated `demo-test` account (fictional Jordan Ellery), of an
existing match (no discovery): Relativity Space, *Manager, Materials Management* (reasonable). Normal service path
(`Workspace.prepare`): evidence plan, drafting, rendering, Judge review, rule-based version, blinded comparison,
release. Model `gpt-5.4-mini`. Databases backed up first; no open reservation afterwards. **Do not rerun.**

| Run | Requests | Cost | Result |
|---|---|---|---|
| `prep-20261130T185117Z-1fd7fd` | 11 (9 Preparer, 1 Judge, 1 comparison) | $0.061819 known, $0 uncertain | **queued**; Judge CLEAR on the first review; comparison preferred AI Apply for the résumé and for the letter |

Résumé (2 pages): Experience (three roles), Projects (real titles), Education (degree as the heading, university and
date as the subheading, no repeated title), Certifications, Skills (no repeated "Skills" heading). Page 2 holds
Education, Certifications and Skills (about 31% as much text as page 1), so the new sparse-page fact was not
triggered. The heading tidy and the sparse-page fact were not exercised by this run; they are verified offline only.

The comparison evaluated exactly the queued versions (`resume-v1` a600f69efa017182, `cover_letter-v1`
33918ce4311599d2), the same hashes the Judge reviewed.

```
a62e374ccde217741b99f0cec91e70b6b83ae51a1bef3a41d93290b80d3c8cd1  package/resume.pdf
effb26b75cae94839e3490188e012954b1d6153f6751be57a5f63989c05ee6cf  package/cover_letter.pdf
52186a6498e034af32894d9946564ea33baded429c35ae25f00082f4c57aacd6  rule_based/resume.pdf
ebab69adb30a42932208e9b410b7c78be7a5a1c3ed3957031019bb1f3f9ac1ac  rule_based/cover_letter.pdf
```

Ledger: $4.558212 before, $4.620031 after (770 requests). This pass's limit was $1.00.
