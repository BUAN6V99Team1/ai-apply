# Formal evaluation plan (draft for Sathya's decision, 2026-11-27)

Status: **plan only.**
- No formal case has been written or run.
- No score exists.
- None of Sathya's human labels are filled in.
- Agent superiority is **not** established.

## 0. Requirements (from the course, as recorded in CLAUDE.md)
1. 5–10 cases with expected answers written **before** running, a metric, a threshold, a baseline shown beside our
   system, and the misses explained.
2. Five independently hand-labelled Judge cases with an agreement result.
3. A deliberate break of a relevant behaviour that makes the **evaluation score** drop. This is distinct from tests
   that catch code mutations.
4. At least four documented induced incidents. Done: INC-004, INC-005, INC-007, INC-008.

## 1. Keep development material separate from the held-out set
None of the following may appear in the formal held-out set: not their postings, passages, or variants written
to resemble them.

| Development material (already inspected) | Where |
|---|---|
| 5 saved postings with expected Scout outcomes | `evals/expected_outcomes.json`, `data/jobs/` |
| 8 frozen Judge development cases | `evals/judge_cases.json` |
| 15 live development observations (INC-009 to INC-013 and others) | `evals/live_dev_cases.json` |
| Every posting the live Scout read for Dana (17 assessed) and the Flexport Associate package | `runs/app` (local), `evidence/workspace/` |
| 9 upload-validation cases | `evals/upload_validation/` |

Because these have been seen during development, they can only illustrate behaviour. They cannot measure it.

## 2. Part A: Scout screening (main system evaluation)

**Cases**
- **8 fresh postings**, frozen as text snapshots on the day they are written. Two options:
  - copy real public postings from boards *not* used during development; or
  - write realistic synthetic postings.
- Each is paired with **one** of two profiles: Dana Whitcombe (built in) or Renata Okafor (proposed, if adopted).
- Planned mix of expected answers, fixed before running:
  - 3 × prepare;
  - 3 × skip (2 with a mandatory requirement contradicted or absent, 1 with a clear role-family mismatch);
  - 2 × ask, where a single focused question would change eligibility.

  If Sathya prefers a different mix, change it before labelling, not after.
- **Who writes the labels:** Sathya, before any run. Each label records:
  - the action (prepare, skip, or ask), with an acceptable alternative only where genuinely ambiguous;
  - each hard requirement as met, absent, or contradicted;
  - one sentence on why.
- **Commit** the labels alone, then run. This is the same process as the upload cases (`024c41f`).

**Inputs, identical for the system and the baseline**
- The same posting snapshot and the same evidence records.
- No live board fetching, so results don't change if a posting is edited or closed.
- The system is run through the Scout's real tools on the frozen snapshots (a fixture source), with memory empty
  and the same model and caps as production.

**Metrics**
- **M1 decision accuracy:** correct action (or an acceptable alternative) / 8.
- **M2 unsafe recommendations:** number of `prepare` decisions where a mandatory requirement is contradicted or
  absent. This is the most costly error.
- **M3 hard-requirement recall:** mandatory requirements the agent marked correctly (met / not met) / total.
- **Cost:** known USD per case.

**Proposed thresholds** (decide before running)
- M1 ≥ 6/8.
- M2 = 0.
- M3 ≥ 80%.
- Mean cost ≤ $0.03 per case.

**Baseline** (simple, deterministic, written down before running)
- Recommend `prepare` when the posting title shares at least one non-stopword with the profile's role focus
  **and** at least half of the posting's lines under requirement-like headings ("Requirements", "Qualifications",
  "What you bring", "Must have") share a word with the profile's evidence text.
- Otherwise `skip`. The baseline never asks.
- It reads exactly the same snapshot and records. M1–M3 are computed the same way (for M3, the baseline marks a
  requirement met when it shares a word with the evidence).

**Deliberate break** (for requirement 3)
- **Break:** the Scout's `read_posting` returns only the title, location, and first paragraph, not the
  requirements text.
- **Expectation, written beforehand:** M1 and M3 drop, and M2 may rise, because requirement-based decisions
  become guesses.
- Run the same 8 cases once with the break. The break lives in a test-only fixture or source wrapper, never in
  production code.

## 3. Part B: Judge agreement with Sathya's labels

**Cases: 5 new passage-and-record pairs.** Each is a résumé or letter sentence plus the evidence records given to
the Judge, drawn from the proposed Renata profile or new text, not from the 8 development cases.
- 2 clearly supported;
- 2 clearly unsupported (one invented credential, one inflated responsibility);
- 1 borderline characterisation, the INC-013 type: a generous paraphrase.

**Procedure**
1. Claude Code writes the five passages and records, **without** expected answers.
2. Sathya labels each, without seeing any Judge output: block (yes/no), issue type, and the record that settles it.
3. Commit the labels.
4. Run the Judge once per case. It sees the same five inputs that Sathya labelled.

**Metrics:** raw agreement on block versus no-block (x/5), and agreement on issue type where both block. At n = 5,
report every disagreement in prose rather than a kappa.

**Threshold (proposed):** ≥ 4/5 on block versus no-block, and no supported passage blocked with an invented reason.

**Baseline:** block a sentence if any noun phrase of three or more words does not appear verbatim in a cited
record. This "verbatim match" rule is the one the earlier UI used as a comparison.

## 4. Reporting
For each part, report:
- a table of case → expected → system → baseline (→ broken system for Part A);
- the metrics against their thresholds, and every miss with the trace event that explains it;
- known and uncertain cost per run, and total spend.

Limitations to state:
- n = 8 and n = 5 are illustrations, not statistically strong;
- one model;
- frozen snapshots;
- one human labeller;
- the baseline is deliberately simple;
- the development cases are excluded.

## 5. What the recorded evidence already shows, and what it does not

**Demonstrated by live traces** (capabilities, not accuracy):
- The Preparer received a blocking Judge finding ("shipment execution") and chose its own rewrite, which then
  passed (run `prep-20261127T010203Z-d6de3b`).
- After a software refusal it chose `read_posting` and saved again (M1b, M2, and the 2026-11-27 run).
- The Scout read full postings and recorded requirement-level assessments; it chose to ask, skip, or recommend.
- The code-level controls worked as designed:
  - the release gate;
  - review validation, including INC-012;
  - the availability check;
  - spending reservations.

**Not established, and needing the measurement above:**
- whether the Scout's decisions are more accurate than a simple rule;
- how often the Judge agrees with a human;
- whether adaptive revision produces better documents than a template;
- any cost-effectiveness claim.

Documented failures that any claim must be weighed against:
- INC-009: premature stop;
- INC-010: recommendations with unresolved requirements;
- INC-011 and INC-012: wrongful returns;
- INC-005 and INC-013: Judge misses.

## 6. Cost and authorisation
Estimated from measured costs (Scout about $0.01–0.015 per assessed posting in the live continuations; Judge about $0.01 per review).

| Part | Runs | Estimate |
|---|---|---|
| A, system | 8 | ~$0.10–0.15 |
| A, with the break | 8 | ~$0.10 |
| B, Judge | 5 | ~$0.05 |
| **Total** | | **under $0.35**, below the $0.50 per-run ceiling |

These are estimates, not measurements. Each paid run needs Sathya's explicit authorisation, as in previous
milestones.

## 7. Decisions needed from Sathya
1. The posting source for Part A: real postings from unused boards, or written synthetic postings.
2. The case mix and thresholds above, or replacements, fixed before labelling.
3. Whether to adopt the Renata profile for Part A.
4. A time to label the 8 Scout cases and the 5 Judge cases. Only Sathya can write these labels.
