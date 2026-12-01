# START HERE: AI Apply MVP (status 2026-12-01)

Implementation is frozen for deployment. Nothing is hosted yet. The fresh-start search blocker of 2026-12-01 (a
response cut off at the output limit) is fixed: `docs/review/output_limit_fix_2026-12-01.md`. Discovery, fit policy and
answered-job rechecks were reworked the same day: `docs/review/fit_retrieval_recheck_2026-12-01.md`. Discovery now finds first
and verifies at preparation (light discovery, Scout on gpt-5.6-luna; one fresh click reached 10 matches):
`docs/review/light_discovery_2026-12-01.md` (what one click finds,
where every job's decision is shown: Jobs → All checked → Why this result?). Details: `docs/deployment.md`; test results and the
acceptance table: `docs/review/final_closeout_2026-11-30.md`.

## Local addresses

| App | URL | Data | Paid execution |
|---|---|---|---|
| Normal app | http://127.0.0.1:8501 | `runs/app` (your accounts) | ON, within the limits below |
| Experiment review workspace | http://localhost:8502 | `runs/review/samwise-experiments-20261128/data` | OFF |

Start the normal app: `.venv\Scripts\python -m streamlit run streamlit_app.py --server.port 8501 --server.address 127.0.0.1`.

## Accounts and the two candidate journeys

- **Samwise Gamgee** (built-in fictional profile): sign in as `sathya` with your own password, select Samwise, then
  Jobs → Your jobs → Prepared → DoorDash *Associate Manager, Marketplace – Restaurant Growth*. The current package and
  two earlier versions (each with its own review) can be opened and downloaded there.
- **Jordan Ellery** (fictional PDF upload, `data/demo/jordan_ellery_fictional_resume.pdf`): sign in as `demo-test`.
  The username and password are stored only locally in `runs/app/DEMO_TEST_ACCOUNT.txt` (gitignored; never committed).
  Select Jordan Ellery, then Jobs → Your jobs → Prepared: *Manager, Materials Management* at Relativity Space (made
  on the final code) and *Inventory Planning Manager* at Fictiv.
- On each Prepared card: the AI Apply résumé and cover letter. Under "See how it was made" (the Preparer
  page): the evidence used and why, the Judge's review, the rule-based résumé and cover letter, and the recorded
  comparison (hidden until you click "Show the reviewer's verdict"; separate résumé and letter preferences with
  reasons and quoted examples). The same comparison is shown on the Judge and Evaluation pages.
- Jordan's fictional test answers are written down in `runs/app/DEMO_TEST_ANSWERS.md` (gitignored).

## Where to see the agents decide (Evaluation → "Examples you can open")

| Example | Account | What it shows |
|---|---|---|
| Judge feedback and a real revision | `sathya` (Dana) | Live Judge blocked "shipment execution"; the Preparer saved résumé v2; the Judge cleared it; the package was saved. The notice "Review this claim before using the document" (a claim the Judge missed, INC-013) is on the Prepared card and the Preparer page. |
| The Preparer reacting to a tool result | `sathya` (Dana) | Queuing was refused because the posting had not been read; the Preparer read it and queued. |
| The Preparer choosing evidence | `sathya` (Samwise) | Evidence included, shortened or left out, with the Preparer's recorded reasons. |
| The Scout investigating, asking and recommending | `demo-test` (Jordan) | Read postings, asked about U.S. Person status instead of guessing, resubmitted a refused recommendation with quoted support, skipped mismatches. |
| A saved answer used in a decision | `demo-test` (Jordan) | The driver's-license answer cited for the license requirement. Travel between sites is shown as "to confirm" (a recorded correction; the answer does not state it). |

Buttons appear only in the account that owns the run. Everything shown comes from recorded actions and observations.

## Demonstration sequence (Jordan or a new upload; about 10 minutes, ≤ $0.50 per search plus one application)

1. Sign in as `demo-test`, select Jordan Ellery. To start fresh: Jobs → "Clear all jobs", History & Memory →
   "Delete all history" and "Delete all memory" (each names the profile and needs confirmation). Expected: "No search
   yet for Jordan Ellery"; spending records are kept.
2. Jobs → "Find more jobs — up to $0.25". Expected: a few strong, reasonable or stretch matches with disclosed gaps,
   and possibly a question under "Needs your answer". Search again to fill toward 10 without duplicates; at 10 the
   button is replaced by "Your list is full".
3. Answer a question (fictional answers only for Jordan). Expected: Memory shows the full question and answer; a
   recheck cites it only for what it states.
4. Select a match → Prepare application. Expected: a queued package after a Judge review (a first-review pass is
   normal; a revision appears only when the Judge finds a problem), both document pairs and the comparison.
5. Dismiss a match and restore it; open History, the Scout page and the Preparer page for the runs just made.

Use **Jordan (`demo-test`) or an isolated copy** for destructive steps (clear, delete, reset). Do not clear Samwise or
Dana in the `sathya` account unless you mean to.

## Spending limits now (from the ledger)

| Limit | Value |
|---|---|
| Provider (OpenAI) credit | not visible to the app or to Claude Code; check it on the provider's billing page |
| Remaining task authorization | none open: the 2026-12-01 discovery-architecture task spent $0.362661 of its $2.00 (unused part not carried over) |
| Application-wide allowance (local) | $13.602082 total, $6.878082 used, **$6.724 left**; binds all accounts together |
| `sathya` account | $10 lifetime allowance, $4.275157 used, about $5.72 left (the lower limit, intentional) |
| `demo-test` account | $10 lifetime allowance, $2.602924 used, about $7.40 left (also holds Samwise and Renata searches from the 2026-12-01 checks) |
| Per search / per application | $0.25 discovery share per search; $0.50 per search-plus-one-application journey; $0.25 per further application |

The local and a hosted installation keep **separate ledgers**. Before switching paid execution on in a hosted copy,
set its `global-allowance` to the part of the authorization you want it to use and lower the local application
allowance by the same amount (`python -m aiapply.admin global-allowance USD`), so the two together stay within it.

## Deploying (needs you: Fly.io account, card and login)

1. Create a Fly.io account and add a card; install flyctl (PowerShell: `iwr https://fly.io/install.ps1 -useb | iex`);
   run `fly auth login`.
2. From the repository root: copy `deploy/fly.toml.example` to `fly.toml` and set a unique `app` name.
3. `fly launch --no-deploy --copy-config`, then `fly volumes create aiapply_data --size 1 --region ord`.
4. Type the key yourself: `fly secrets set OPENAI_API_KEY=...` (never in Git, chat or logs).
5. `fly deploy`. The hosted data starts empty with paid execution OFF; no local database, answer or upload is sent.
6. Create accounts: `fly ssh console -C "python -m aiapply.admin add-user USER --name 'Name' --password-stdin"`
   (you, the professor, the TA); set `admin allowance USER USD` and `admin global-allowance USD`.

### Hosted smoke test (paid OFF first)
1. The HTTPS URL opens; sign-in works; a wrong password is refused.
2. Samwise selected: Jobs says searching and preparing are switched off; no paid button is enabled.
3. Upload Jordan's PDF: profile created with three roles, education and certifications; contact details not evidence.
4. Every page opens without errors; `fly ssh console -C "python -m aiapply.admin spend"` is unchanged.
5. Bounded paid window: `admin global-allowance 1.00` (or lower), `admin paid on`; one search and one preparation;
   both document pairs download; then `admin paid off` and `admin spend`.
6. Clear that profile's jobs, history and memory: it starts fresh.
7. Backup: `fly ssh console -C "python deploy/backup.py /data/backups"`, then `fly sftp get` the archive.

### After presenting
`fly ssh console -C "python -m aiapply.admin paid off"` (locally: `.venv\Scripts\python -m aiapply.admin paid off`),
then `fly scale count 0` or `fly apps destroy`.
