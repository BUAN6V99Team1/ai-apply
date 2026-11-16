# M3 evidence: discovery, job history, and release-time verification

Everything here is **offline**:
- **SIMULATED:** provider responses from fictional fixture boards (`data/sources/fixtures/responses.json`).
- **SCRIPTED:** Scout, Preparer, and judge choices, from `tests/workflow_scripts/m3_*.json`.
- **REAL code:** adapters, Scout tools, renderer, judge validation, the availability check, the queue gate, and the SQLite history.

Generated at commit `991b818` (`input_snapshot.code_commit` in each trace). Each run directory holds `trace.json`, `tool_sets.json`, and `preparer-1/{drafts,renders,package}`. `db_export.json` is a readable dump of that run's database (the `.sqlite3` file itself is gitignored). Paths stored in the database (`queue.package_dir`) point at the original `runs/m3/...` location; the same files are here under `evidence/m3/...`.

## `walkthrough/`: find a job, follow its link, run again

Reproduce with `python -m tests.demo_m3 walkthrough runs/m3/walkthrough`. Both runs share one database file, and a new `HistoryStore` object stands in for a new process.

**Run 1** (`run-1/trace.json`, outcome **queued**):
- **5** (provider response): the Greenhouse listing for `northwind-logistics` returned 3 postings.
- **6** (database lookup): all 3 are `discovered`. Discovery is not a disposition.
- **8–9:** the Scout reads `greenhouse:northwind-logistics:4100001`, and its description is fetched from the posting endpoint.
- **13–15:** handoff; the brief's `source` carries the application link `https://job-boards.greenhouse.io/northwind-logistics/jobs/4100001?gh_src=newsletter`. The provider's own link is kept as given, including the tracking parameter.
- **35** (deterministic check): **OPEN (SIMULATED)** at 2026-11-16T03:27:11Z.
- **36** (database write): `queued`.
- The package's `manifest.json` → `posting.job_board.application_url`, `availability.checked_at`, and `availability.result`.

**Run 2** (`run-2/trace.json`):
- **4** (database lookup): `4100001` → `awaiting_review`.
- **6–8** `check_history`: `state: awaiting_review`, with the queue entry `package_dir` `runs/m3/walkthrough/run-1/preparer-1/package` and `package_usable: true`.
- **12–14:** the same-title opening `4100002` (Indianapolis) is a distinct job, still only `discovered`.
- **15–16:** a scripted rejection records `rejected` with its reason.
- No second package was created.

## `closed-during-prep/` (INC-007, induced)

The posting is open when it is read; at queue time the board answers 404, and the application link redirects to the generic `?error=true` page with HTTP 200. The availability check returned **CLOSED** from the board endpoint, the package was held, the drafts were kept, and the database recorded `held_unavailable` with the reason. No `package/` directory exists.

## `concurrent-reserved/` (INC-008 follow-up, after the reservation fix)

Reproduce with `python -m tests.demo_m3 contend runs/m3/concurrent-reserved`. Two OS processes share one database and are synchronized at `reserve()` by a file barrier (test instrumentation); every request attempt is counted per agent. The traces record `code_commit` as `347a1cb…+uncommitted-changes`, because they were generated before the fix was committed.

| Process | Reservation | Scout | Preparer | Judge | Outcome |
|---|---|---|---|---|---|
| proc-a (`wf-20261116T034054Z-82b038`) | acquired | 5 | 8 | 1 | queued (`proc-a/preparer-1/package`) |
| proc-b | `in_progress` | 6 | **0** | **0** | no preparation; the scripted Scout had no next step (`provider_error`, nothing billed) |

What proc-b saw is in `proc-b.summary.json` → `handoff_observation`, and the reservation events are in both traces and in `db_export.json`. The earlier run below is preserved as the "before".

## `concurrent-queue/` (INC-008, induced; before the reservation fix)

Two OS processes ran the same workflow against one database. The result is **1 queue row** (proc-a) and 1 released package (`proc-a/preparer-1/package`). Proc-b's complete package was refused by the unique key and set aside as `proc-b/preparer-1/package-NOT-QUEUED-1794799633927/` with `NOT_QUEUED.txt`. Proc-b's `provider_error` stop is the end of its test script after the refusal ("script exhausted"), not an API call. Both processes ran a full preparation; see the limitation in INC-008.
