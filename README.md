# AI Apply

A university final project with two agents. The **Opportunity Scout** investigates job postings and decides which deserve preparation. The **Application Preparer** drafts a tailored résumé and cover letter, has an independent LLM judge check each claim against the candidate's evidence, and queues the package for human review. The candidate decides whether to apply. The app never submits an application and never creates an employer account.

The public demo uses a synthetic candidate and saved runs. Live model calls are limited to authorized users. Budget: about $10 total, with a hard ceiling of **$0.50 per live run** covering both agents, the judge, and retries.

## Status: milestone M0 (no agents yet)

What actually works at M0:

- **Synthetic candidate**: `data/candidate/synthetic_candidate.md`. A fictional operations analyst with separate Contact, Education, Work experience, Projects, and Skills sections.
- **Evidence loader**: `aiapply/evidence.py`. Produces 12 evidence records with unique IDs, a reproducible profile version, and contact fields kept out of model input.
- **Saved postings**: `data/jobs/*.md` (3 fictional postings) and a loader, `aiapply/postings.py`.
- **Expected outcomes**: `evals/expected_outcomes.json`. Written by hand before any model run and stored separately from runtime inputs.
- **33 offline tests**. They need no API key and make no network calls.

Not yet built: either agent, the judge, rendering and page measurement, the UI, and any model call. M0 has no run traces.

## Setup and tests (Linux)

Requires Python 3.10 or newer. M0 uses only the standard library, so `requirements.txt` is intentionally empty.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt          # no-op at M0
python -m unittest discover -s tests -t . -v
python -m aiapply.evidence               # prints evidence IDs + profile version (no contact values)
```

On Windows, use `.venv\Scripts\python -m unittest discover -s tests -t . -v`.

## How the evidence loader works

`load_profile()` splits the Markdown on `##` section headings. Each `###` heading under Education, Work experience, or Projects becomes one record, as does each `- **Label:** …` bullet under Skills. IDs are positional within each section: `edu-01`, `job-01`, `proj-01`, `skill-01`.

- **Contact separation.** `## Contact` is parsed into `profile.contact` only. `evidence_for_model()` returns just `evidence_id/section/title/text`. Loading fails if a contact name, phone, or email appears inside an evidence record.
- **Profile version.** `pv-` plus 16 hex characters of SHA-256 over the canonical `[id, section, title, text]` list. CRLF vs LF, a BOM, and trailing spaces are normalized, so repeated loads on any OS give the same version. Any change to wording, numbers, record order, or headings changes it. Contact edits do not, because contact is not evidence.
- **Saved references.** An `EvidenceRef` is written as `pv-5f521747eb3980cd:job-01`. A positional ID alone could point to a different record after an edit. The version hashes every ID together with its text, so the pair names exactly one record. `profile.resolve(ref)` refuses a reference from another version.
- **Strict format.** Unknown, duplicate, or stray sections raise `ProfileFormatError` instead of silently losing content.
- **Exists vs. supports.** `resolve()` proves only that a cited record *exists* in that version. Whether the record's text *supports* a claim (for example, "led" vs. "contributed") is a separate semantic check, planned for the independent judge.

## Fixtures and expected outcomes

| Posting | Role | Where the answer lives |
|---|---|---|
| `data/jobs/jp-2026-0317.md` | Continuous Improvement Analyst | `evals/expected_outcomes.json` |
| `data/jobs/jp-2026-0342.md` | Senior Statistical Programmer, Clinical Data | `evals/expected_outcomes.json` |
| `data/jobs/jp-2026-0388.md` | Operations Analyst II | `evals/expected_outcomes.json` |

IDs and file names carry no label. Posting frontmatter is a closed set of runtime fields, so a label key fails to load. `aiapply/postings.py` never reads `evals/`, and a test spies on file reads to enforce this. Expected outcomes are read only through `aiapply/expectations.py`. They use the actions `prepare`, `skip`, and `clarify` and the requirement statuses `met`, `not_established`, and `contradicted`. The distinction between `not_established` ("the evidence is silent") and `contradicted` is what the unresolved-credential case tests. The expectations pin the profile version, so editing the profile fails a test until a person re-reviews them.

## Incident log

`docs/incident_log.md`. It contains one genuine discovered M0 incident (INC-001). The four induced entries the course requires come in later milestones.

## Reuse from the mini-project

Source: [kzarkamanaya/resume-agent-demo](https://github.com/kzarkamanaya/resume-agent-demo) at commit `d74eb84322effd8c71e3ae69a18f2b6a6a456f3d`. That project and its author's work are credited here. Code was adapted rather than copied wholesale. No career history, UI, or other files were copied.

| Mini-project | What AI Apply M0 did with it |
|---|---|
| `retrieval.py`: `split_frontmatter`, `split_top_level_sections`, `parse_contact_header`, `split_record_chunks`, `split_skill_chunks` | **Adapted** into `aiapply/evidence.py`. Kept: heading-based splitting, a separate contact section, and per-section positional ID prefixes. Changed: unknown, duplicate, or stray sections now raise (the old `dict` silently overwrote a repeated section and dropped unknown ones). Added a content-hash profile version, version-scoped references, and a contact-leak guard. Dropped TF-IDF (scikit-learn) for M0. |
| `resume_profile.md` | Used **as a format reference only**. Its frontmatter repeated contact data (`candidate_name`, `address`); the new profile keeps contact only under `## Contact`. All content is new and fictional. |
| `decision.py`: `validate_decision` | **Not reused yet.** Its useful idea, that every cited ID must be one actually offered and selected, is an *existence* check. Its docstring states that it cannot confirm that a record's text supports a claim. That gap is why the judge exists. |
| `document.py`: LibreOffice → PDF → `pypdf` page count | **Planned reuse in the Preparer milestone** as a render-and-measure *tool*. Not installed at M0. |
| `pipeline.py`: Python loops over `FORMATTING_PRESETS` until the page count fits | **Deliberately not reused.** This is the behavior the professor flagged. In AI Apply the model sees the measured page count and chooses how to revise and when to measure again. |

## Agent decision points (required for the final defense)

To be filled in only once real code and real saved traces exist: for each agent, the file and function where the model chooses its next tool after an observation, plus a link to a real run trace. Nothing is claimed here at M0.
