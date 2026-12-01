# Preparation survives navigation; comparison retry; spending counter (INC-019, 2026-12-01)

## The Waymo interruption (sathya, Samwise, `prep-20261201T171301Z-859c70`)

- **What ran:** preparation ran inside the Streamlit script run (`handle_pending` → `run_with_progress` →
  `W.prepare`).
- **What stopped it:** switching an app tab makes Streamlit stop that script run. It does this by raising
  `StopException`, a `BaseException`, at the next Streamlit call. Here that call was the progress update after the
  Preparer's second step (17:13:10 UTC). `EventLog` only caught `Exception`, so the stop ended the Preparer loop.
- **Navigation killed the run; it did not just hide it.** The worker was not active afterwards. The ledger shows
  exactly 2 requests, both settled ("known", $0.009737, the last at 17:13:09), and none open. The reservation was
  renewed once, before the first request, and never again. No file was written after 17:13:10.
- **What it left:** the rule-based baseline, the saved-answer snapshot and evidence plan v1. There was no trace, no
  drafts, no renders and no run row, which is why the Preparer page was empty.
- **Why the job stayed stuck:** `prepare_selected` released the reservation only on its normal return paths, so the
  reservation stayed until it expired at 17:28:03. Retries before then were refused as "in progress". The in-memory
  lock was released by `finally`, which is why other jobs still worked.
- **Why the message was wrong:** `report_preparation` sent every unrecognised status, including "in progress", to a
  generic branch that always said "drafts are kept… prepare again".
- **Logs:** the 8501 server had been started without output redirection, so no server log existed; it now writes
  logs. Preserved instead: `runs/app/backups/inc019-preserved-20261201T174549Z/` (both run directories and the
  reservation and ledger rows) and database backups.
- **Status:** not recovered, at Sathya's request (they rerun from a reset). Opening the job shows "Recover the
  interrupted attempt" (no model call), then Prepare.

## The DoorDash comparison (`prep-20261201T171854Z-a40b1b`)

- **This is independent of Waymo.** The comparison was attempted after the Judge's CLEAR review and the saved package,
  and was paid for ($0.012782).
- **Why it failed:** the model returned verdicts and reasons with empty `examples`. Validation requires one to four
  quoted examples per document, so the status became `invalid`.
- **Why nothing showed:** the UI gave every non-completed status the same generic sentence.
- No spending limit, exception, navigation or finalization path was involved, and the rule-based documents and the
  exact AI versions exist.
- **Status:** not recovered, at Sathya's request.

## What changed

- **Background preparation** (`aiapply/tasks.py`, `Workspace.start_preparation`):
  - a worker thread in the server process, with its own short-lived server-side session for the account (revoked at
    the end), so navigation, reloads, closing the browser or signing out don't stop it;
  - state is kept in `prep_tasks` (account workspace): running, finished, failed or interrupted, with a heartbeat
    every 5 seconds and the last step;
  - duplicate starts for a job return the running run;
  - a progress banner above every page refreshes every 2 seconds from that saved state, and announces the result when
    the work ends.
- **Interruption handling:**
  - `prepare_selected` catches `BaseException`: it releases the reservation, writes a partial trace marked
    "interrupted" that keeps every recorded step, and records an "interrupted" run row;
  - `call_model` records a request interrupted mid-flight as **uncertain**, never as "not sent".
- **Liveness (`Workspace.interruption`):**
  - running: the thread is alive in this process, or another process's heartbeat is under 90 seconds old;
  - uncertain: the worker is gone but a ledger request is still open;
  - interrupted: the worker is gone and nothing is open, or every open request is over 15 minutes old (longer than
    any request can run);
  - an attempt from before this change has no task record: an expired reservation plus no open request means
    interrupted.
- **Recovery (`recover_interrupted`):** no model call. It is refused while the worker may be running or a recent
  request is open. It settles any old open request as uncertain, releases only that run's reservation, writes
  `interruption.json` (requests, cost, drafts, files) and records the run.
- **Clearing actions** check a running preparation and open requests before their own search lock. The lock used to
  hide those checks: a reset could delete a running preparation's files, a defect found by the new test. A reset also
  removes ended task records.
- **Messages and the Prepare button:**
  - "Preparing… (in the background)" while the work runs;
  - "Recover the interrupted attempt" only when interruption is established;
  - Prepare otherwise;
  - drafts are mentioned only when they exist.
- **Comparison:**
  - a specific explanation for `invalid` and `failed` results;
  - "Run the comparison again" re-checks exactly the downloaded versions and the run's rule-based documents, sends one
    request with a note on why the earlier output was rejected, keeps earlier attempts as
    `comparison-attempt-<n>.json`, and is idempotent for completed identical versions;
  - it is refused with the balance shown when the application's allowance can't fund it.
- **Spending counter:** in the header, "API spent since reset: $x.xxxx" for this account, across all profiles, with
  uncertain and in-flight amounts shown separately. The baseline is a ledger row ID stored as an account setting.
  Resetting changes only that baseline, and a profile reset doesn't touch it.

## Verification

- **Offline:**
  - `tests/test_background_prep.py` (9): background start and duplicate refusal, sign-out independence, a worker stop,
    a reset during and after work, an old attempt without a task record, a heartbeat from another process, an open
    request and the 15-minute window, a dead worker, the comparison-only retry (idempotent; documents untouched), and
    the counter;
  - `tests/test_app.py` waits for background work.
- **Browser, fixture server** (scripted model with a 2.5 s delay per request):
  - 19/19: Prepare, then Scout/Preparer/Judge and back, a disabled second Prepare, a reload and sign-in while it runs,
    completion on its own, separate review/package/availability, downloads, the comparison verdict, and the counter
    reset (ledger unchanged; kept across reload, sign-in and a profile switch), then recovery of a dead worker and
    preparing that job again;
  - 8/8: a real server stop mid-preparation, then "not assumed dead" while the heartbeat was recent, "uncertain" with a
    request in flight, recovery once established, preparing again, the invalid comparison explained, and the
    comparison-only retry completed.
- **Real model** (demo-test, fictional Samwise; $0.082033; 10/10):
  - reset the profile, then Find more jobs (10 matches, $0.009055);
  - prepare while visiting every page and reloading;
  - it finished on its own: Judge CLEAR, package saved, comparison completed (AI Apply preferred for both
    documents), and both downloads worked;
  - the counter rose by the same amount.

## Remaining

Searches (Find more jobs, rechecks) still run inside the page. Switching tabs during a search stops it, but cleanly:
its lock is released and nothing stays stuck. Moving searches to the same worker mechanism is the next step if needed.
