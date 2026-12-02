# Deployment

Status (2026-12-02): **deployed on Railway (Hobby)** at https://web-production-2f9d267c.up.railway.app from commit
`a8f0e54` (project `ai-apply`, service `web`, volume at `/data`). Workspace hard usage limit $10, with an email alert
at $6. Accounts: the owner (admin) and `grader`, $5.00 each; hosted application allowance $10.00; hosted paid
execution ON after the acceptance test. Local paid execution OFF, with the local allowance lowered to what's already
spent ($7.786631).

Hosted checks:
- HTTPS (HTTP redirects to it) and health;
- paid execution OFF during setup;
- the volume is owned by the app user, and the app runs as uid 10001;
- a restart keeps accounts, allowances and settings;
- a backup was downloaded and restored into an empty volume (locally);
- Samwise is the first and default candidate in both accounts.

Live acceptance test, owner account, Samwise; the account allowance was temporarily $0.25:
- one search found 10 matches for $0.008817;
- one preparation (Waymo Data Scientist) was queued after a clear Judge review;
- the comparison preferred AI Apply for both documents;
- the total was $0.149521, $0 uncertain, 0 open reservations;
- separation held: 9 owner PDFs are valid, and the grader can open none of them and sees none of the owner's runs.

Previously:  The recommended host is **Railway
(Hobby plan)**, for about one month. The rest of this file covers the comparison, the configuration, the exact steps,
and the checks.

## What was verified locally (Linux image, isolated volume, scripted model responses, $0)

- **Image:** the build passes. The container is healthy on `/_stcore/health`, port `$PORT` (default 8501).
- **Volume ownership:** the app runs as uid 10001, even with a root-owned volume, which is how hosts mount volumes.
  `deploy/start.sh` hands `/data` to the app user, then drops privileges with `setpriv`.
- **Secrets:** no key or `.env` is in the image. `OPENAI_API_KEY` arrives only from the environment.
- **Paid execution:** a fresh data root starts with paid execution OFF.
- **Two accounts:**
  - an owner (admin) and a grader (user);
  - the grader starts with clean activity, cannot open the owner's runs, and cannot resolve the owner's files;
  - the grader sees no administrator controls;
  - two simultaneous grader sessions, as for a teacher and a TA, stay signed in.
- **Preparation:**
  - a scripted search, then a preparation that keeps running while every page is visited and the browser is
    reloaded;
  - it finishes on its own, and both PDF downloads work;
  - PDF text extraction works in the image.
- **Restart in the middle of a preparation:**
  - the saved application survives;
  - the interrupted attempt is reported, and recovery releases the job, so no reservation is left permanently.
- **Backup:** taken while running. It restores into an empty volume, and a non-empty volume is refused.
- **Memory:** peak container memory was about 195 MiB, with three browser sessions and a preparation running.
- **Browser error details:** the browser shows the exception type only (`--client.showErrorDetails type`). Tracebacks
  go to the host's private logs.

## Host comparison (official sources, read 2026-12-02; one always-on service, about 1 GB of storage)

| | Railway Hobby | Fly.io | Render |
|---|---|---|---|
| Compute | Usage: RAM $10/GB-month, CPU $20/vCPU-month | shared-cpu-1x, 1 GB: $6.70/month while running | 512 MB instance: $7/month; 2 GB: $25/month |
| Platform fee | $5/month, which includes $5 of usage | none | Hobby workspace: $0 + compute |
| Storage | Volume: $0.15/GB-month | Volume: $0.15/GB-month (provisioned) | Disk: $0.25/GB-month |
| Expected month for this app | **about $5** (estimated usage of about $3–4 sits inside the included $5) | about $6.85 (1 GB machine plus a 1 GB volume) | about $7.25 at 512 MB (tight), $25+ at 2 GB |
| Sleep | Off by default on Hobby | Must turn auto-stop off (it would interrupt background work) | Paid instances don't sleep |
| Spending protection | Hard usage limit (minimum $10) that takes the service offline | No hard cap | No hard cap |
| Deploy, secrets and shell | CLI or GitHub; Variables tab; `railway ssh` | CLI; secrets; `fly ssh console` | GitHub; Environment tab; shell on paid plans |
| Downtime on redeploy | A few seconds (volume attached) | A few seconds | A few seconds (disk attached) |

Sources:

- https://docs.railway.com/pricing/plans
- https://docs.railway.com/volumes/reference
- https://docs.railway.com/deployments/serverless
- https://docs.railway.com/reference/usage-limits
- https://docs.railway.com/cli/ssh
- https://docs.fly.io/about/pricing
- https://render.com/pricing
- https://render.com/docs/disks

**Choice: Railway Hobby.**

- **Cheapest:** at this app's measured size it is the cheapest of the three, at about $5 for the month.
- **Easiest to operate:** it is run from a dashboard, with a Variables tab for the key, logs and volume backups.
- **Billing cap:** it is the only one of the three with a hard billing cap.
- **Tradeoff:**
  - Railway bills by usage, so the $5 is an estimate, not a fixed price.
  - Set the hard limit at its $10 minimum so the bill cannot exceed that.
  - Fly.io's price is more predictable at about $6.85, but it has no cap and is driven mostly from the CLI.
- **Not included:** OpenAI API spending is separate and is limited by the app's own ledger (below).

## Repository access

None is needed. The service is deployed with the Railway CLI (`railway up`) from a clean checkout of the recorded
commit, so Railway never needs access to the private organization repository. Connecting GitHub instead would mean
installing the Railway GitHub App on BUAN6V99Team1 with access to `ai-apply` only. That is optional and not
recommended for a one-month demo.

## Configuration in the repository

- **`railway.json`:** Dockerfile build, one replica, health check `/_stcore/health` (120 s), restart on failure.
- **`Dockerfile`:** `python:3.13-slim` and the pinned requirements. Data lives only in `/data`
  (`AIAPPLY_DATA_ROOT=/data`), and `.env` is never read (`AIAPPLY_NO_DOTENV=1`).
- **`.dockerignore`:** keeps `.env`, `runs/`, private profiles, tests, docs and Git history out of the image.
- **`deploy/start.sh`:** gives `/data` to uid 10001, then starts Streamlit on `$PORT`, headless, with XSRF protection,
  no usage statistics and type-only error details.
- **`deploy/as-app.sh`:** runs maintenance commands as the app user. Host shells open as root.
- **`deploy/backup.py`:** consistent backups and restore into an empty data root.
- **`deploy/fly.toml.example`:** the earlier Fly.io alternative, not used.

Railway variables:

| Variable | Value |
|---|---|
| `OPENAI_API_KEY` | Typed by the owner in the Railway dashboard → service → Variables. Never in Git, the image or chat. |
| `AIAPPLY_DATA_ROOT` | `/data` (already set in the image) |
| `PORT` | Set by Railway |
| Must NOT be set | `AIAPPLY_PROVIDER_FACTORY`, `AIAPPLY_SOURCES_FACTORY`, `AIAPPLY_REVIEW_WORKSPACE` |

## Accounts (exactly two)

1. **The owner:** Sathya, role `admin`.
2. **`grader`:** role `user`, shared by the teacher and the TA.

Passwords are typed by the owner into a hidden prompt over `railway ssh`. Only an Argon2id hash is stored. No public
sign-up exists. Signing in never ends the account's other sessions, so the teacher and TA can both be signed in at
once.

```
railway ssh -- deploy/as-app.sh python -m aiapply.admin add-user OWNER_USERNAME --name "Owner Name" --admin --allowance 2.00
railway ssh -- deploy/as-app.sh python -m aiapply.admin add-user grader --name "Grader (teacher and TA)" --allowance 1.00
```

Each command asks for the password twice, without echo. Each account gets its own copies of the built-in fictional
profiles and empty activity.

## API spending: allocation, not new authorization

- **Shared authorization:** the local application allowance is $13.602082, of which $7.786631 is spent (1,372
  requests, $0 uncertain). That leaves **$5.815451**.
- **Hosted ledger:** it starts empty with paid OFF and a default application allowance of $8.00. That default must be
  lowered explicitly.
- **Proposal, subject to confirmation:**
  - hosted application allowance **$3.00**, split as owner $2.00 and grader $1.00;
  - local paid execution **OFF**, with the local application allowance lowered to what's already spent, so the same
    money can't be spent twice;
  - the $2.815451 left stays unallocated.
- **What these allowances buy:** one light search costs about $0.01 and one preparation about $0.06–0.14. Ordinary
  limits stay in force: $0.25 per search, $0.50 for a search plus one application, $0.25 for each further
  application.

## Procedure once the owner has logged in and approved

1. Run `railway init` (new project `ai-apply`), then `railway up` from a clean `git worktree` of the recorded commit.
2. Add a volume at `/data` (dashboard → service → Volumes, or `railway volume add`), and generate the public domain
   (`railway domain`).
3. The owner pastes `OPENAI_API_KEY` in the Variables tab. Set the hard usage limit at $10 (Workspace → Usage).
4. Check HTTPS and health, and confirm `deploy/as-app.sh python -m aiapply.admin paid status` reports OFF. Then set
   the global allowance to the confirmed amount.
5. Create the two accounts (above). Sign in to both, and check separation and two simultaneous grader sessions.
6. Hosted checks with paid OFF: every page, downloads, a restart (data persists), and a backup.
7. A short capped live check, only once its amount is authorized: paid ON, one search and one preparation in the
   owner's account. Then leave paid ON or OFF as decided.

## Backup, rollback and shutdown

- **Backup:**
  - run `railway ssh -- deploy/as-app.sh python deploy/backup.py /data/backups`;
  - copy the archive out with `railway ssh -- cat /data/backups/<file> > <file>`;
  - Railway volume backups can also be taken in the dashboard.
- **Rollback:** use the dashboard's Deployments list ("Redeploy" an earlier deployment), or run `railway up` from an
  earlier commit. Data stays on the volume.
- **Shut down after grading:**
  - switch paid execution off;
  - take a final backup;
  - delete the service and its volume (project → Settings → Delete);
  - cancel or downgrade the Hobby plan to stop the $5 subscription.
