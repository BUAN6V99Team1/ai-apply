# Incident log

Course requirement: the final project needs at least four genuine **induced** entries. Record discovered incidents too. Never back-fill or invent an entry.

## Template

```
### INC-NNN: <short title>
- Date:
- Milestone:
- Discovered or induced:
- Action taken:            (what was run or changed that triggered it)
- Expected result:
- Actual result:
- What the system showed:  (exact message, trace line, or output at the time)
- What changed:            (fix or decision, with file/function)
- How the change was verified:
```

## Entries

### INC-001: Contact-leak guard rejected the synthetic profile because of a shared city
- Date: 2026-11-15
- Milestone: M0
- Discovered or induced: Discovered. This was the first run of the new loader, not a deliberate fault.
- Action taken: Ran `python -m aiapply.evidence` on `data/candidate/synthetic_candidate.md`. The first version of `parse_profile` raised if *any* contact value appeared inside an evidence record.
- Expected result: Profile loads, prints 12 evidence IDs and a profile version.
- Actual result: Load failed. The contact `Location` value "Columbus, Ohio" also appears as the employer location in the Northgate work record.
- What the system showed: `ProfileFormatError: contact field 'Location' appears inside evidence job-01; keep contact details only in '## Contact'`
- What changed: The guard in `aiapply/evidence.py::parse_profile` now checks only identifying fields (`IDENTIFYING_CONTACT_KEYS` = name, phone, email). A work city is legitimate evidence. Location is still parsed into `contact` and never appears in `evidence_for_model()`.
- How the change was verified: Re-ran the loader, which now succeeds with version `pv-5f521747eb3980cd`. `tests/test_evidence.py::test_contact_value_leaking_into_evidence_is_rejected` injects the contact email into a work record and confirms the guard still raises (`contact field 'Email' appears inside evidence job-02`). A mutation that disabled the guard made that test fail.

### INC-002: Mismatch label relied on an unstated "complete history" assumption
- Date: 2026-11-15
- Milestone: M1a, before any model run
- Discovered or induced: Discovered while reviewing the M0 expectations before relying on them, as the M1a instructions require.
- Action taken: Re-read the `jp-2026-0342` case in `evals/expected_outcomes.json` against the evidence-status definitions.
- Expected result: Each `contradicted` status cites evidence that directly states something incompatible with the requirement.
- Actual result: "6+ years SAS programming in pharma/biotech clinical trials" was marked `contradicted` only because the rationale "treats [the work history] as complete". The profile never says it is complete, so this was an inference from absence.
- What the system showed: The M0 rationale text: "The profile's dated work history, which this project treats as complete, begins in June 2021 … so that requirement is contradicted rather than merely unestablished."
- What changed: The status became `not_established`. The rationale and the `skip` and `contradicted` definitions were rewritten, and a `revisions` entry records the change. The expected action stays `skip`. The M0 test that required a `contradicted` status in the skip case now requires no `met` status and at least two `not_established` statuses.
- How the change was verified: `python -m unittest discover -s tests -t .` passes, including `test_label_revisions_were_made_before_any_model_run`. No live model call had been made when the label changed. `OPENAI_API_KEY` was absent from the process, user, and machine environments.
