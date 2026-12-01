# Posting availability vs. reviewed documents (INC-018, 2026-12-01)

## The failure

- **Job and run:**
  - account `sathya`, profile Samwise Gamgee;
  - job Waymo "Data Scientist" (`greenhouse:waymo:7455592`);
  - preparation `prep-20261201T062538Z-20ac82`, from search `search-20261201T061951Z-d92516`.
- **Documents:** `resume-v1` (1 page) and `cover_letter-v1` (1 page), each rendered, with the Judge review
  `preparer-1-review-1` CLEAR.
- **Ending:** run status `held`, with the run's events ending at 06:26:15 UTC. The reservation was released and no
  worker remained active.
- **What blocked the save:** `queue_for_review` ran the release-time availability check.
  1. Step 1, Greenhouse's official posting endpoint, returned 200 with the same ID: listed.
  2. Step 2, the application link `https://careers.withwaymo.com/jobs?gh_jid=7455592`, returned **HTTP 202** with
     2,464 bytes.
  3. The old checker treated anything other than 200 at a posting-specific URL as an error, giving UNVERIFIED.
- **Why the job went back to the Scout:** the release rule refused to save any package whose check wasn't "open",
  and the refusal kept only the drafts. With no other way to finish, the Preparer chose `return_to_scout`
  ("unverified/202"). The Scout could do nothing about a network answer and finished its session.

## What "202" was

The checker did not save response headers, so the response was captured again in the investigation with read-only
GETs to the same URL:

| Response | Headers | Body | Final URL |
|---|---|---|---|
| challenge (4 of 5 tries) | `Server: CloudFront`, `x-amzn-waf-action: challenge` | 2,464 bytes: the AWS WAF JavaScript challenge, with cookie domains `clinchtalent.com` and `career-pages.com` | unchanged |
| real page (1 of 5 tries) | normal | 129 KB posting page | `/jobs/data-scientist-…?gh_jid=7455592` |

- **Who answered:** an automated-traffic challenge from the WAF in front of the careers-site host the employer uses.
  It is not a statement about the job.
- **Greenhouse's own hosted page:** `job-boards.greenhouse.io/waymo/jobs/7455592` redirects to the same challenged
  host, so it gives no independent evidence.
- **Evidence the job was closed: none.** The official endpoint listed the posting at 06:26 and still did during the
  investigation and the recovery (07:07 UTC). The result meant only that there wasn't enough evidence the posting was
  open.

## What changed

Two facts are now separate: document completion with factual review, and posting availability.

**Availability check** (`aiapply/sources/availability.py`, `aiapply/sources/http.py`):
- Responses keep a diagnostic header allowlist (content-type, server, `x-amzn-waf-action`, `cf-mitigated`,
  retry-after), never cookies.
- AWS WAF and Cloudflare challenges are recognised from headers or the challenge page, and named in the reason.
- Transient answers are retried at most twice more per request with a short backoff. These are timeouts,
  connection errors, 429, 5xx, 202 and challenges. No model is ever involved.
- Every result records:
  - `summary` ("Posting confirmed open" / "Availability not confirmed" / "Posting closed");
  - `closed_evidence` (true only for 404/410 from the official endpoint);
  - `listed_on_board`;
  - every attempt.
- "Open" still requires both checks, and a challenge is never "open".

**Saving** (`PreparerWorld._tool_queue_for_review`, `write_package`, `HistoryStore.try_queue`):
- Every document check is unchanged: exact rendered versions, page limits, evidence plan and citations, a CLEAR
  review bound to the exact versions and inputs, one package per job and the reservation.
- After them, availability no longer refuses the save:
  - **Open:** saved normally.
  - **Not confirmed:** saved with `availability_notice` ("AVAILABILITY NOT CONFIRMED when checked at …"), a warning
    in the evidence brief and the job state `awaiting_review` ("posting availability not confirmed").
  - **Closed:** saved with manifest status `saved_posting_closed` and job state `held_unavailable` ("posting closed;
    reviewed documents kept"). It is never shown as an open opportunity.
- The Preparer's observation says availability is not a reason to change documents or return the job, and its
  instructions say so too. The Judge's instructions are unchanged.

**Check posting again** (`Workspace.check_posting_again`):
- Read-only HTTP only: no model, no document change and no Judge review.
- Each result is recorded as a `job_events` row (`HistoryStore.record_availability`, `availability_history`,
  `latest_availability`).
- A closed result turns a saved job into "Posting closed · documents kept"; a later non-closed result returns it to
  awaiting review.
- A click within 20 s of the last check returns that check instead of a new request.

**Saving reviewed documents left by an ended attempt** (`workspace.finalize_from_saved`,
`Workspace.finalize_reviewed`, `Workspace.finalizable`):
- The recorded deterministic steps (posting read, evidence plans, draft saves) are replayed and must reproduce the
  recorded content hashes.
- The saved draft files must equal the reviewed versions.
- Each original PDF must equal a fresh render of its draft (same pages and text).
- The recorded CLEAR review must match the current review key: versions, hashes, posting text, profile version,
  Judge-instructions hash and saved-answer snapshot.
- The normal `queue_for_review` then runs, with a new availability check.
- It writes `finalize-<n>/` and `finalization-<n>.json` beside the run, and never edits the trace or the run's status.
- It is repeat-safe: a per-job lock, the reservation and the one-package rule mean a double click gives one package.

**UI:**
- Prepared cards show "Judge review: Passed" and "Posting: …" as separate lines, with when it was checked,
  **Open posting** (the original link), **Check posting again**, and a specific warning or closed notice.
- The Preparer page headline reads "Reviewed documents saved" (or "Reviewed, not saved yet" with **Save the reviewed
  documents**) and shows the same availability block.
- The Needs-attention row says "Reviewed, not saved" and offers the same save.
- Refusals now have specific names: "Posting availability couldn't be confirmed, so saving was stopped (earlier
  rule)", "This job already has a saved application" and "The document must be rendered first". The availability line
  names a challenge or a generic redirect.

## Recovery of this application (real account, 2026-12-01 07:07 UTC)

- **Inputs:** no model call; the env file was not loaded, so no key was present.
- **Verification:** 4 replayed steps reproduced their hashes; drafts match the review; PDFs match fresh renders
  (résumé `3737495112eef8ab…`, letter `4459488b3d3b93bf…`, each 1 page).
- **Availability:** the check during recovery met the WAF challenge 3 times, so the package is saved with the "not
  confirmed" warning.
- **Repeat:** "already saved".
- **Unchanged:** the original trace (SHA-256 identical) and run status `held`, plus the ledger (1,172 requests,
  $6.948773, before and after).
- **Backups:** `runs/app/backups/*-before-inc018-recovery-20261201T070731Z.sqlite3`.

## Verification

- Tests: `tests/test_availability_finalize.py` (10). They cover:
  - confirmed open;
  - closed from the official endpoint only;
  - the incident's WAF 202, named and not treated as closure;
  - transient failures retried and recovered;
  - a persistent timeout, bounded;
  - an unverified posting saved with its warning and no return;
  - checking again (open, then closed) with no provider call or ledger request, and identical package files;
  - a double click;
  - recovery of an attempt held under the old rule (exact PDFs, untouched trace, no model call, no duplicate);
  - simultaneous recovery giving one package;
  - a changed draft refused.

  `tests/test_availability.py` was updated for the new rule; the closed and unverified cases no longer refuse.
  Full suite: 721 tests OK.
- Browser (Chrome, a copy of the real data, paid off):
  - **Desktop:** the specific Needs-attention row, then a double-click on Save giving exactly one package, then
    Prepared with the separate Judge and posting lines. Both downloads were byte-identical to the reviewed renders.
    The posting link and Check posting again worked. The Preparer headline was specific, with no generic refusal text
    and no spinner. The Judge and History pages agreed (16/16 checks over two runs).
  - **Phone:** 13/13.
  - The live careers page alternated between the real page and the challenge between runs, and the UI showed each
    recorded result correctly.
- Not verified: the real 8501 app was not driven in a browser, because Claude Code doesn't have that account's
  password. The same code and a copy of the same data were.
