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
