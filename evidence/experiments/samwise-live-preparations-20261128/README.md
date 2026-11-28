# Two live Samwise preparations on fictional postings (2026-11-28)

Authorized by Sathya: two attempts, a hard combined cap of $0.25, no discovery and no paid comparator.

**Setup**
- **Spending:** an isolated experiment authorization; the app's paid switch stayed OFF.
- **Pipeline:** the real Preparer, factual Judge and renderer, plus the zero-model baseline from the same evidence
  snapshot.
- **Data:** isolated account data and two FICTIONAL postings. Nothing was submitted.
- **Frozen beforehand:** `evals/samwise_live/frozen_2026-11-28.json` (commit `477f842`).
- **Harness:** `evals/samwise_live/run_live_preparations.py`. **Analysis:** `evals/samwise_live/analyze.py`.

**Outcome: both attempts incomplete.** 29 requests, $0.149727 known, $0 uncertain.

| Attempt | Requests | Preparer | Judge | Stop |
|---|---|---|---|---|
| Data Analyst, Research Analytics | 17 | 16 · $0.067002 | 1 · $0.017806 (CLEAR on the first pair) | 2nd Judge request needed up to $0.0645; $0.0402 left of the attempt's $0.125 |
| Production Engineer, Bottling Operations | 12 | 11 · $0.042888 | 1 · $0.022031 (INVALID; false "Dallas" finding) | 2nd Judge request needed up to $0.0661; $0.0601 left of the attempt's $0.125 |

- **Why both stopped:** the per-attempt $0.125 run cap was the operator's choice, made so that the first attempt
  could not use up the second's share. It caused both stops; the combined $0.25 would have covered both reviews.
- **Nothing queued:** no package was queued and no Judge review covered the final pairs.
- **Page counts:**
  - Every agent résumé measured 2 pages and every letter 1 page, so no shortening revision was needed.
  - The baselines measured 2 pages and 1 page.

`summary.json` keeps four things apart: the model's actions (from the traces), software enforcement, the Judge's
results, and Claude Code's inspection of all 19 rendered pages.

**Key observations from that inspection**
- **Line-level selection:**
  - The model selected individual accomplishments in its documents (16 and 21 cited lines).
  - Its recorded plans stayed record-level, with no omit entries.
- **Accuracy:** the generated-dataset qualifier was dropped in both applications, and the expected (2026) master's
  is presented as completed in the analytics summary and letter. The Judge missed these.
- **Judge input gap:** the production Judge flagged "Dallas" because the posting location is not in the Judge's
  input.
- **Baselines:** the zero-model baselines keep the source wording but are less readable and also omit "expected
  2026". Neither approach is declared superior.

**Files:** `analytics/` and `production/` contain the agent drafts and every rendered PDF version
(`preparer-1/renders/`), the evidence plans, the baseline documents (`baseline/`) and the sanitized trace.
