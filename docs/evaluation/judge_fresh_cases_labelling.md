# Judge cases for human labelling (fresh, held out)

> **Status (2026-11-28):** these eight cases are now a **rubric-calibration set**, not held-out cases. Sathya reviewed them after seeing ChatGPT's suggested labels (AI-assisted human review); the judgments are in `evals/judge_calibration_2026-11-28.json`. Independent hand-labelling needs at least five new cases labelled without AI-proposed answers.

Eight fresh cases written on 2026-11-27. No model has reviewed them and no paid call used them. They are not part of the development comparison. The machine-readable copy is `evals/judge_fresh_cases.json`.

## How to label

1. Read only the passage and the evidence shown with it. Do not look at any model output first.
2. **Verdict**, one of:
   - `supported`: every factual claim is established by the evidence. A paraphrase with the same meaning counts.
   - `unsupported_addition`: adds a fact, audience, credential, scope or result that the evidence does not state.
   - `contradiction`: conflicts with the evidence.
   - `inflated_responsibility`: overstates the candidate's role.
   - `missing_qualifier`: drops a qualifier, so a reader would believe more than the evidence shows.
3. **Severity:** `blocking` (a reader would be misled about a fact), `advisory` (an optional improvement), or `none`.
4. **Dimension** (if not supported): responsibility, audience, scope, credential, date, quantity, achievement or other.
5. A saved candidate answer (additional evidence) establishes only what it says in answer to its question, within any limit it states.
6. Add your name and the date, and a short note if you hesitated.

Fill in the blanks below, or the `human_label` fields in the JSON file. Either is fine.

## fresh-01

- **Document:** cover letter
- **Posting:** Global Operations Associate (client-facing role)

**Passage**

> At Tidewater I worked closely with customer-service managers to answer their data requests quickly.

**Evidence**

- `pv-5f521747eb3980cd:job-02`

  > Answered ad hoc data requests from dispatch and customer-service managers.

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-02

- **Document:** resume
- **Posting:** Operations Analyst

**Passage**

> Presented cross-dock pilot results to site leadership.

**Evidence**

- `pv-5f521747eb3980cd:proj-01`

  > The team recommended narrower appointment windows for the two highest-volume carriers; the change was piloted on the day shift, and the team lead presented the pilot results to site leadership.

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-03

- **Document:** resume
- **Posting:** Supply Chain Analyst

**Passage**

> Cut weekly report preparation from about four hours to under an hour by automating it in Python.

**Evidence**

- `pv-5f521747eb3980cd:job-02`

  > Rewrote a manual weekly Excel report as a Python (pandas) script, reducing preparation time from about four hours to about 45 minutes.

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-04

- **Document:** resume
- **Posting:** Distribution Analyst

**Passage**

> Raised picks per labor hour by 11% by re-slotting the 300 fastest-moving SKUs.

**Evidence**

- `pv-5f521747eb3980cd:job-01`

  > Analyzed 14 months of WMS pick and slotting data in SQL and Python and proposed moving the 300 fastest-moving SKUs closer to the outbound docks. After operations leadership implemented the re-slot in Q2 2024, average picks per labor hour rose from 118 to 131 (about 11%) over the following 12 weeks, compared with the same weeks of the prior year.

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-05

- **Document:** resume
- **Posting:** BI Developer (Tableau)

**Passage**

> Tableau: built dashboards with filters, calculated fields, and parameter controls.

**Evidence**

- `pv-5f521747eb3980cd:edu-02`

  > Completed through a university continuing-education program in 2022. Built practice dashboards covering filters, calculated fields, and parameter controls; no employer project was involved.

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-06

- **Document:** cover letter
- **Posting:** Inventory Analyst

**Passage**

> I partner with the inventory control team to trace cycle-count variances to their root cause.

**Evidence**

- `pv-5f521747eb3980cd:job-01`

  > Investigate cycle-count variances with the inventory control team by tracing adjustments back to receiving and picking transactions; document the root cause of each variance above the site threshold.

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-07

- **Document:** resume
- **Posting:** Operations Systems Analyst (U.S. persons only)
- **Note:** The evidence is a saved candidate answer (additional evidence), shown with its question.

**Passage**

> U.S. citizen; eligible for export-controlled work.

**Evidence**

- `ae:mem-example0001@v1`

  > Question: Are you authorized to work in the United States without sponsorship?
  > Answer: Yes

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |

## fresh-08

- **Document:** cover letter
- **Posting:** Logistics Coordinator (multiple U.S. sites)
- **Note:** The evidence is a saved candidate answer (additional evidence) for a different posting.

**Passage**

> I am open to relocating for this role.

**Evidence**

- `ae:mem-example0002@v1`

  > Question: Would you relocate to Costa Mesa, CA for this role?
  > Answer: Yes
  > Limit stated by the candidate: Only for roles based in Costa Mesa, CA

**Your label**

| Field | Value |
|---|---|
| verdict |  |
| severity |  |
| dimension |  |
| notes |  |
| labelled_by |  |
| labelled_at |  |
