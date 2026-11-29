# Rechecking answered jobs reliably (2026-11-29, offline; no model calls)

The live phase of 2026-11-29 recorded no decision in any of its three runs (23 requests, $0.075423). This report
covers what was wrong, what now completes offline, and what a real model has not yet shown. No paid call was made.
Paid execution is OFF, and Samwise's answers, profile, jobs, history and the $0.044286 remainder are unchanged.

## What happened in each live run (from the saved traces)

| Run | What stopped it | Kind |
|---|---|---|
| Oscar recheck | `check_history` refused the job's ID ("no saved posting"); 4 of 8 steps were spent finding it. The one recommendation quoted a 335-character passage (the whole `skill-03` line), over the 300-character rule. The step limit then ended the run. | **Software defect** (job not available by ID); **model formatting error** (quote length); **step-limit stop** |
| Anduril recheck | Same ID problem. The Scout searched, **read a different posting** (`…4672961007`, "Industrial Engineer, Supply Chain Material Flow") and tried to **skip that posting**, using the original job's requirement wording and the candidate's answer. The skip was refused only because the answer reference was not accepted. Step limit. | **Software defect** (no targeted-decision guard; answer references refused); **step-limit stop** |
| Continuation | It started because the operator script ran its stages unconditionally. It then tried to skip the Anduril job three times: citing the answer reference, then the memory ID, then no reference. All three were refused by the same answer-reference defect. | **Software defect**, repeated; **operator procedure** (no halt after failed stages) |

**The wrong posting.** The attempted decision targeted the newly read posting, not the original job. It was saved
nowhere, but only by accident: the answer-reference fix made after the run would, on its own, have let that skip be
saved against the wrong job.

**Why the continuation paid three times.** The loop stops after 3 consecutive invalid actions. Each attempt was a
paid request, and none could succeed, because the refusal came from a software defect that no argument change could
fix. The arguments did change each time (the reference form, then no reference), so this was not an identical
repeat. That is why both a repeated-action check and a halt between stages are needed.

## Fixes

1. **The job is available by ID.**
   - A targeted recheck receives the job's saved posting text. `check_history`, `read_posting` and the decision
     tools open it by ID, and it counts as read.
   - The recheck's opening message supplies the full saved question(s) and answer(s) and the saved posting (a
     workflow event, as with the Preparer's handoff).
   - When the posting itself changed, it is not supplied and must be read again.
2. **Decisions only for the rechecked job.** A targeted recheck refuses a decision for any other posting, with a
   message naming both. Ordinary discovery is unaffected: it still inspects and decides many jobs.
3. **The recheck ends when its decision is recorded.**
   - No separate paid "finish" request. The stop reads "The Scout rechecked the job with your answer and recorded its
     decision".
   - A recommendation in a recheck no longer ends as "target reached".
4. **Answers as evidence against a requirement.**
   - An answer supplied in the session can be cited for a contradicted or not-established requirement.
   - Conflicting answers are refused.
   - A requirement an answer establishes stays `candidate_confirmed`.
5. **A clearer quote-length refusal.** It now names the record and the length: "the support passage from …:skill-03
   is 335 characters; quote a shorter exact excerpt of that record (at most 300 characters) that still shows the
   requirement". Nothing is truncated, and the support checks are unchanged.
6. **Fail fast on an identical repeat.** The same tool with the same arguments and the same refusal, twice in a row,
   stops the run (`repeated_invalid_action`). A changed attempt is still allowed, up to the existing limit of 3.
7. **Multi-stage rechecks halt.** `Workspace.recheck_answered_jobs` stops later stages when a stage records no
   decision because of invalid actions, a technical failure, or a step or output limit. A skip or a new question is a
   decision and does not halt anything. The step limit (8) is unchanged: the shortest path now needs 2 requests.
8. **"Ready to recheck" in Jobs.**
   - Answered jobs have their own tab, with the question and answer on demand and no answer box.
   - The button reads "Recheck this job", with "A paid step from this search's remaining budget ($X left)".
   - These jobs never count as matches before the recheck.

## What now completes offline (`tests/test_recheck_answered.py`, scripted model outputs)
All runs go through the real account path (`Workspace.find_jobs` → `answer` → `resume_job` or
`recheck_answered_jobs`). They use a fictional board shaped like the live jobs, with two similar titles that have
different IDs and requirements, and synthetic answers.

- **Shortest path, a supported "No" saved.** 2 requests: `get_candidate_evidence`, then `skip_posting` citing the
  answer.
  - The opening contains the full question, the answer with its "No", and the saved posting.
  - The skip is saved to the intended job and is the same in Jobs (rows), the Scout's run results and History.
  - The unrelated job and the other answered job are unchanged; the similar posting has no record; there is one
    journey and no open reservations.
- **Anduril replay.** A skip for the similar posting is refused ("targeted recheck … not …4672961007"), then the right
  job's skip is saved, in 6 requests.
- **Oscar replay.** The 335-character quote is refused with the clear message. A corrected recommendation (short
  exact quote; the answer as `candidate_confirmed`) is accepted in 3 requests in total. The job becomes 1 active match.
- **Identical repeat.** It stops after the second identical refusal (3 requests in total); nothing is saved.
- **Multi-stage.** A failed first stage halts the second (no provider is built for it). A rejection does not halt it.
- **Browser** (Chrome, desktop and phone, on an isolated fixture account):
  - the answered job is under "Ready to recheck";
  - its question and answer are shown on demand, with no answer box;
  - the recheck button carries its cost note;
  - after clicking: Matches (1), Ready to recheck (0), the Scout shows the recheck and its decision, and History
    lists both rechecks;
  - the earlier skip was saved to the intended job only.

**Limits of these tests.** The model outputs are written by a test author. They show what the software opens,
refuses, saves and displays. They show nothing about whether a real model reads the answers correctly.

## Budget: actual cost, reservation, and the remainder
- **Actual cost.** The live recheck requests cost $0.0008–0.0106 each, typically about $0.001–0.004.
- **Reservation.** Before each request the ledger reserves its worst case: an input ceiling (the full byte bound for
  a session's first request, then the anchored bound) plus the full 4,000-token output allowance ($0.018). The
  unused part is released at once, so reservations are one at a time, never simultaneous, and the ledger then keeps
  only the actual cost.
- **Remaining allowance.** A request is sent only if its reservation fits what is left ($0.044286 now), and the
  remainder shrinks only by actual costs.

The new path's request shapes were captured on a disposable copy of the real data (exact requests, real estimator;
no model call):

| Job | Request 1 (evidence) reserves | Request 2 (decision) reserves |
|---|---|---|
| Oscar | $0.0369 (byte bound, 21,920 bytes) | $0.0467 (anchored, 53,089 bytes) |
| Anduril | $0.0406 (byte bound, 26,480 bytes) | $0.0473 (anchored, 57,649 bytes) |

- **The first request fits.** About $0.044286 is available, and request 1 actually costs about $0.003.
- **The decision request does not.** It needs about $0.047 reserved, against about $0.041 left. The ledger would
  refuse it before sending (no charge), and the run would stop at the budget limit.
- **What would change that.** A recheck could finish only if the model requested a smaller set of evidence (a
  smaller second request). That is possible but not something to count on.
- **Both jobs.** They cannot both be rechecked within the remainder.

**When "budget really is low".** `finish_search` with reason `budget_low` is accepted only when the reported
*estimate* (what is left divided by the largest recent reservation) is under two requests. That is a heuristic, not
proof that the next request will be refused: reservations are made one at a time and the unused part is released, so
more requests may fit.

- **The ledger decides.** Its reservation decision on each request is the only budget refusal; it stops the search on
  its own.
- **Display.** A `budget_low` finish is shown as the Scout's own choice ("No request was refused"), with the note that
  budget was still available.
- **No forced spending.** Ending for any real reason (`no_relevant_candidates_remain`, `other`) is always accepted.

(Corrected 2026-11-29; the earlier wording said the ledger was "about to refuse".)

## Shortest expected live path
For one job: the evidence request, then the decision (saved, and the recheck ends). That is 2 requests, or 3 when
one correction is needed. About $0.004–0.015 actual, but about $0.047 must be available to reserve the decision.

## Unverified by a real model
- whether it reads the "Yes" and "No" answers as written, together with the dated records;
- whether it keeps its decision on the rechecked posting without testing the guard;
- whether it quotes within the length rule on the first try;
- whether it completes in 2–3 requests.

## Recommendation
A single targeted live recheck within the existing $0.044286 is **not worth attempting**. Its decision request is
expected to be refused for reservation size before it is sent, which would add cost (about $0.003) without a
decision. Rechecking needs a larger remaining allowance (about $0.05 per job), which needs your decision.
