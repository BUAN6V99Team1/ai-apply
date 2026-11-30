# Deployment

## Next action (Sathya)
1. Create a Fly.io account at https://fly.io/app/sign-up, add a payment card (required for organizations), and
   install `flyctl` (on Windows: `iwr https://fly.io/install.ps1 -useb | iex` in PowerShell).
2. Run `fly auth login`. Then, from the repository root, follow "Shortest path to a hosted URL" below. Steps 1–5
   create the app, the 1 GB volume and the `OPENAI_API_KEY` secret, and deploy. Steps 6–7 create the accounts and run
   the hosted smoke test with paid execution off.

Nothing has been purchased or published.

Status (2026-11-30, closeout): the final code was checked in a Linux container built from this Dockerfile: full offline suite inside the image, health check, uid 10001, paid OFF in a fresh data root, two accounts kept apart (the second cannot read the first's profile), the fictional PDF imported, documents rendered with é/– glyphs, and a backup restored into an empty volume with accounts and profiles intact (`deploy/backup.py` now also handles an empty data root and uses the safe extraction filter). Nothing is hosted yet. Status (2026-11-30): the final MVP workflow (one search action, clearing controls, PDF upload) is in the image;
the Linux container checks from 2026-11-29 still apply (no Dockerfile or dependency change). Status (2026-11-29): **deployment package ready and verified locally in Linux containers; nothing purchased, nothing
published.** Paid model execution is OFF by default in every new data root.

## What is in the package
| File | Purpose |
|---|---|
| `Dockerfile` | `python:3.13-slim`, pinned `requirements.txt`, non-root user (uid 10001), state only in `/data` (`AIAPPLY_DATA_ROOT`), `.env` never read (`AIAPPLY_NO_DOTENV=1`), container health check on `/_stcore/health`. |
| `.dockerignore` | Keeps `.env`, `runs/`, private profiles, tests, docs and Git history out of the image. |
| `deploy/start.sh` | Starts Streamlit on `0.0.0.0:$PORT`, headless, XSRF protection on, no usage statistics. |
| `deploy/backup.py` | Consistent backup of the data root (SQLite online-backup API, safe while running) to a `.tar.gz`; `--restore` only into an empty data root, rejects unsafe archive paths. |
| `deploy/fly.toml.example` | Example Fly.io config: one machine, one volume at `/data`, HTTPS forced, idle stop, health check. |

## Verified (2026-11-29, local Docker Desktop, Linux engine)
- Full offline suite in a Linux container from the committed tree: **557 tests OK** (1 skipped: the `.gitignore`
  check needs a Git checkout).
- Image build; container healthy within ~6 s; runs as uid 10001; `/data` owned by the app user.
- Fresh data root: `admin add-user` works; `admin paid status` → **OFF**.
- Linux PDF rendering: baseline résumé 2 pages, letter 1 page; text extractable, `é`/`–` glyphs present
  (ReportLab built-in fonts; no system packages needed).
- Backup inside the running container, restore into a new empty volume, account list intact.
- Not verified: a real hosted URL, HTTPS in front of the app, a paid call from a container.

## Secrets and configuration
| Variable | Meaning |
|---|---|
| `OPENAI_API_KEY` | Set as a host secret (e.g. `fly secrets set OPENAI_API_KEY=...`). Never in the image or Git. |
| `AIAPPLY_DATA_ROOT` | `/data` (the persistent volume). |
| `PORT` | 8501. |
| Must NOT be set in production | `AIAPPLY_PROVIDER_FACTORY`, `AIAPPLY_SOURCES_FACTORY` (test doubles), `AIAPPLY_REVIEW_WORKSPACE`. |

Authentication and isolation are the app's own: assigned accounts (Argon2id passwords, server-side sessions,
throttling), one workspace per account. Spending is enforced server-side by the ledger (per-journey $0.50, discovery
share $0.25, per-account and application allowances, paid switch).

## Recommended host: Fly.io (prices read 2026-11-29 from docs.fly.io/about/pricing)
- `shared-cpu-1x`, 1 GB RAM: **$6.70/month** if always running; with `auto_stop_machines = "stop"` an idle machine
  is not billed for CPU/RAM.
- 1 GB volume: **$0.15/GB-month** (billed even when stopped).
- HTTPS: first 10 single-hostname certificates free on `*.fly.dev`.
- Account: $1 credit without a card; a card on file is required for organizations.
- Estimated base configuration: about **$6.85/month** (one always-on 1 GB machine plus a 1 GB volume). This is an
  estimate, not a maximum bill. Charges that can be added (docs.fly.io/about/pricing, read 2026-11-30):
  - outbound data transfer: $0.02/GB in North America and Europe; inbound is free;
  - a dedicated IPv4 address: $2/month, optional (the shared IPv4 and IPv6 addresses are free);
  - volume snapshots: $0.08/GB-month above the first 10 GB each month;
  - certificates beyond the first 10 single-hostname ones: $0.10/month each ($1/month for a wildcard);
  - while a machine is stopped, its root file system: $0.15/GB-month; the volume is billed either way;
  - optional support plans: from $29/month;
  - applicable taxes.
- Idle stop lowers the machine part. There is no platform fee. Model (OpenAI) spending is separate and capped by the
  ledger.

Why Fly: Docker-native (the verified image runs unchanged), cheap persistent volume for SQLite, HTTPS included, idle
stop. Alternatives checked the same day: Render (cheapest paid instance $7/month with 512 MB, disk $0.25/GB-month;
the free plan lists no persistent disk) and Hetzner Cloud (from €5.49/month excl. VAT; you run TLS, updates and
backups yourself).

Limits of this design: exactly one machine (SQLite on one volume); a browser refresh signs the user out (sessions
are not stored in cookies by design); a cold start after idle stop takes a few seconds.

## Shortest path to a hosted URL (needs Sathya's approval: account, card, publishing)
1. `fly auth signup` / `fly auth login` (card on file).
2. `cp deploy/fly.toml.example fly.toml`; set a unique `app` name.
3. `fly launch --no-deploy --copy-config`, then `fly volumes create aiapply_data --size 1 --region ord` (the same region as `primary_region`).
4. `fly secrets set OPENAI_API_KEY=...` (typed by Sathya; never committed).
5. `fly deploy`.
6. Create accounts: `fly ssh console -C "python -m aiapply.admin add-user USER --name 'Name' --password-stdin"`
   (repeat for the professor and the TA; set allowances with `admin allowance`).
7. Hosted smoke test with synthetic profiles and paid OFF; then `admin paid on` only for a bounded test window,
   `admin paid off` afterwards.
8. Backups: `fly ssh console -C "python deploy/backup.py /data/backups"` then `fly sftp get` the archive.
9. After presenting: `admin paid off`; `fly scale count 0` or `fly apps destroy`.

## Hosted data: start fresh (recommended)
- The hosted data root starts **empty**: no local account database, runs, saved answers or uploads are copied.
  The built-in fictional profiles (Dana, Priya, Marcus, Renata, Samwise) ship in the image; each account starts with
  no history. Uploading `runs/app` from this computer needs Sathya's explicit approval and is **not** part of the plan.
- Optional demonstration dataset: the tracked, sanitized evidence (`evidence/`) and the fictional PDF
  `data/demo/jordan_ellery_fictional_resume.pdf` can be shown without importing any account data. If a pre-populated
  demonstration account is wanted later, build it on the host from the built-in profiles (a normal search) rather than
  copying local databases.
- Persistent data lives on the volume at `/data` (account databases, runs, documents, ledger). Secrets: only
  `OPENAI_API_KEY`, as a host secret. Paid execution is OFF in every new data root.

## What the image contains (and what it never contains)
- Contains: the code, the built-in fictional profiles, the tracked fictional evidence (`evidence/`) and the fictional
  demo PDF (`data/demo/`).
- Never contains (`.dockerignore`): `.env` and any key, `runs/` (local account databases, documents, saved answers,
  uploads, backups, the `demo-test` account), private profiles, tests, docs, Git history. A hosted installation starts
  with an empty `/data` volume and paid execution OFF.

## Hosted smoke test (after `fly deploy`, paid OFF first)
1. Open the URL over HTTPS; sign in with an assigned account; a wrong password is refused.
2. Select Samwise; Jobs shows "Searching and preparing are switched off right now"; no paid button is enabled.
3. Upload `data/demo/jordan_ellery_fictional_resume.pdf`; the profile is created as "Jordan Ellery"; View profile
   shows the three roles, education and certifications; contact details are not evidence.
4. Open every page (Scout, Preparer, Judge, History & Memory, Evaluation, Deployment): no errors, `admin spend`
   unchanged.
5. Bounded paid window: `admin global-allowance 1.00` (or lower), `admin paid on`; one "Find more jobs — up to $0.25"
   for Samwise; prepare one match; check both downloads; then `admin paid off` and `admin spend`.
6. Clearing: "Clear all jobs", "Delete all history", "Delete all memory" for that profile; the profile starts fresh.
7. `python deploy/backup.py /data/backups`; confirm the archive downloads.

## Local container run
```
docker build -t ai-apply .
docker volume create aiapply-data
docker run -d -p 8501:8501 -v aiapply-data:/data -e OPENAI_API_KEY ai-apply
docker exec -i <container> python -m aiapply.admin add-user USER --name "Name" --password-stdin
```
