# Final closeout pass (2026-11-30)

Limit for this pass: $1.00 of the remaining authorization. Spent **$0.061819 over 11 requests, $0 uncertain** (one
preparation). Handoff: `START_HERE.md`. Live evidence: `evidence/workspace/LIVE-final-closeout-20261130/`.

## What changed in the normal process

1. **What a saved answer establishes (memory scope).** Live, Jordan's driver's-license answer ("Yes. I have a valid
   U.S. driver's license and reliable personal transportation.") was cited as confirming "Ability to work
   independently in the field and travel between sites." Now a required item marked "confirmed by your answer" goes
   through the same qualifier check as profile evidence, reading the question and the answer (or the quoted part of
   it): no new keyword list. If the answer does not show the requirement's qualifier (travel, years, a credential,
   a named system ...), the Scout is reminded once; if it insists, the item is recorded as unknown, not confirmed:
   travel becomes "to confirm" (the job stays visible), an unknown legal prerequisite holds the job, anything else
   is a disclosed gap. A "Yes." to a travel question counts with its question. The Scout's instructions say an
   answer establishes what its question and answer state and that an unanswered question is never a no. The
   requirements table says "From your answer" for answer quotes. (`aiapply/scout/support.py::_answer_signals`,
   `ScoutWorld._answer_record`, `requirements.reject_unsupported_claims`; tests `tests/test_answer_scope.py`.)
   - Existing record: correction 1 in the `demo-test` account (backup first; the original assessment and trace are
     unchanged) records the travel item as not established. Zipline stays a reasonable match with travel to confirm;
     the license item stays confirmed. Memory's "Cited for a requirement in a recorded job decision" remains true
     (the license). No package used this answer, so no package notice is needed.
2. **Software defaults are labelled.** Lines left undecided in a line-by-line plan are still recorded as left out,
   now marked `decided_by: software`; the plan's counts give the Preparer's own decisions only; the timeline and the
   plan table say the software recorded them, not the Preparer. "Included in your documents" is built only from the
   references in the exact saved documents (unchanged), and reasons are shown only where the Preparer wrote one.
3. **Résumé layout, general corrections (future preparations only; saved documents untouched).**
   - An entry headed with its own section's name ("Skills" under SKILLS) is not printed twice (renderer).
   - A bullet that begins by repeating its entry's heading ("M.S. in X, University …; expected 2026") keeps
     everything after the repeat; the change is reported to the Preparer in the save result (save tool only).
   - Each render reports when the last page holds little (under a quarter of page 1's text) and how it begins; the
     Preparer decides whether to tighten or add relevant content. Nothing is forced to one page or shrunk.
   - Preparer guidance: the heading names an entry once; organization, place and dates (including "expected") go
     in the subheading.
4. **Comparison bound to the offered documents.** The comparison panel states that it evaluated exactly the AI Apply
   documents offered (matching hashes) or warns that it did not.

Verified and unchanged: section organization by record kind moves whole entries (wording and references kept) and is
reported; release still requires a clear Judge review bound to the exact versions and hashes that are downloaded.

## Verification

- Offline: focused suites, then the full suite: the first run had 1 failure (a raw version ID shown in the new comparison note; fixed), and the rerun on the final code passed: **647 tests, 0 failures, 0 errors, 0 skipped** (Windows, Git checkout).
- Live (one normal fresh preparation, isolated test account): Relativity Space, Manager, Materials Management:
  queued, Judge clear on the first review, comparison preferred AI Apply for both documents; résumé sections
  Experience, Projects, Education (no repeated title), Certifications, Skills (no repeated heading); 2 pages with
  three sections on page 2. The answer-scope fix was not run live (no new discovery spending).
- Browser (Chrome, Playwright) on an isolated copy of the data (paid off, no key, passwords changed on the copy only): desktop **28/28** including the destructive steps (delete one application, answer and run; clear all jobs with a double-click; delete all history and memory; fresh start; spending kept; Samwise untouched) and phone width **19/19**. Both journeys, the four downloads, the per-document comparison with its exact versions, Memory attribution, the Dana revision with its later-review notice, and the Scout example. The live databases were byte-identical before and after.
- Not repeated: the Linux container checks (no change to the image setup).

## Spending and limits

| | |
|---|---|
| This pass | $0.061819, 11 requests, $0 uncertain (limit $1.00) |
| Ledger total | $4.620031, 770 requests, $0 uncertain |
| Remaining authorization (from the $10 closeout authorization) | $8.982051 |
| Application allowance left (binds all accounts together) | $8.982051 |
| `sathya` / `demo-test` allowance left | $6.046815 / $9.333154 |
| Provider credit | not visible here |
| Open reservations | 0 |

## Remaining

- The answer-scope check and the layout tidy are verified offline only.
- Saved packages keep their original layout (Samwise v3's "Skills" line and repeated degree title, Jordan's Fictiv
  second page); they are historical and were not edited.
- No hosted address; see `START_HERE.md`.
