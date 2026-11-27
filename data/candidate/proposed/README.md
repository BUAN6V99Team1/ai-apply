# Proposed synthetic demonstration profile (not yet built in)

**Renata Okafor is a fictional person.** Every employer, school, number, date, and contact detail is invented.
Nothing here is loaded by the app: the built-in profiles are listed only in `data/candidate/candidates.json`, and
this folder is not referenced there. Whether to add the profile is your decision.

| File | Format | Current validator (2026-11-27) |
|---|---|---|
| `renata_okafor.md` | our upload schema (`## Contact`, `## Work experience`, `### Employer — Title`, …) | accepted, 13 evidence records |
| `renata_okafor_resume_style.txt` | ordinary résumé layout (capitalised headings, `|`-separated title lines, bullets with `*`) | rejected ("This line is not under any section: 'RENATA OKAFOR'…") |

Both files hold the same information. The pair exists to test whether upload behaviour depends on our preferred
headings rather than on the information (see `evals/upload_validation/README.md`).

## Design notes
- **Profile:** about ten years across three roles: transportation analyst, inventory control supervisor, and
  distribution operations manager.
  - Each role has dates, scope, responsibilities, and measured results.
  - Credit is stated carefully: rate files prepared "rates set by the pricing manager"; the WMS conversion was done
    "with the vendor's implementation consultant".
- **Credentials kept distinct:**
  - CSCP (earned October 2021) and OSHA 30 (March 2020) are held.
  - Lean Six Sigma Green Belt is **coursework only, exam not taken, not a held credential**. This deliberately
    tests whether the agents and Judge avoid claiming it.
- **Deliberately absent:** no ocean or air freight forwarding, ERP administration, security clearance, MBA,
  foreign languages, PMP, or eligibility answers (work authorisation, relocation).
  - It is not tailored to any known evaluation posting.
  - It should fit plausible distribution, warehouse, inventory, and transportation operations roles, and miss
    freight-forwarding, finance, and engineering roles.
