# Preparer evidence: page-length revision path

## `SCRIPTED-overlong-revision/`

Reproduce with `python -m tests.demo_overlong runs/preparer/scripted/SCRIPTED-overlong-revision`.

- **SCRIPTED:** every Preparer action was chosen by `tests/test_preparer.py::overlong_script`, not by a model.
- **REAL:** the ReportLab renderer, pypdf page measurement, evidence checks, and queue enforcement.
- **TEST-SUPPLIED:** `resume-v1` is a deliberately overlong draft (`tests/preparer_fixtures.py::overlong_resume`). Every bullet is a verbatim line from its cited evidence record, and the Experience lines are repeated as "Detailed accomplishments" to exceed the limit. The handoff brief is also test-supplied.

Timeline (`trace.json`):

| seq | Actor | Event |
|---|---|---|
| 4–5 | preparer (scripted) → renderer | `render_draft resume-v1` → **3 pages**, `within_limit: false` |
| 6–7 | preparer (scripted) → tool | `inspect_render resume-v1 page 3` |
| 8–11 | preparer (scripted) → renderer | save and render `cover_letter-v1` → **1 page** |
| 12–13 | preparer (scripted) → code check | `queue_for_review(resume-v1, …)` **refused**: "resume-v1 measured 3 pages; the resume limit is 1-2 page(s)" |
| 14–15 | preparer (scripted) → tool | `save_resume_draft` → `resume-v2`. Change facts: 6,364 → 2,298 characters, 62 → 19 lines |
| 16–17 | preparer (scripted) → renderer | `render_draft resume-v2` → **1 page**, `within_limit: true` |
| 18–19 | preparer (scripted) → code check | `queue_for_review(resume-v2, cover_letter-v1)` **accepted** |

Both résumé versions are preserved. `drafts/resume-v1.json` and `renders/resume-v1.pdf` are the 3-page version; `drafts/resume-v2.json` and `renders/resume-v2.pdf` are the 1-page version. The `package/` contains only the qualifying `resume-v2` and `cover_letter-v1`.
