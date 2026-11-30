# Deployment

## Next action (Sathya)
1. Create a Fly.io account at https://fly.io/app/sign-up, add a payment card (required for organizations), and
   install `flyctl` (on Windows: `iwr https://fly.io/install.ps1 -useb | iex` in PowerShell).
2. Run `fly auth login`. Then, from the repository root, follow "Shortest path to a hosted URL" below. Steps 1–5
   create the app, the 1 GB volume and the `OPENAI_API_KEY` secret, and deploy. Steps 6–7 create the accounts and run
   the hosted smoke test with paid execution off.

Nothing has been purchased or published.

Status (2026-11-29): **deployment package ready and verified locally in Linux containers; nothing purchased, nothing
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
3. `fly launch --no-deploy --copy-config`, then `fly volumes create aiapply_data --size 1`.
4. `fly secrets set OPENAI_API_KEY=...` (typed by Sathya; never committed).
5. `fly deploy`.
6. Create accounts: `fly ssh console -C "python -m aiapply.admin add-user USER --name 'Name' --password-stdin"`
   (repeat for the professor and the TA; set allowances with `admin allowance`).
7. Hosted smoke test with synthetic profiles and paid OFF; then `admin paid on` only for a bounded test window,
   `admin paid off` afterwards.
8. Backups: `fly ssh console -C "python deploy/backup.py /data/backups"` then `fly sftp get` the archive.
9. After presenting: `admin paid off`; `fly scale count 0` or `fly apps destroy`.

## Local container run
```
docker build -t ai-apply .
docker volume create aiapply-data
docker run -d -p 8501:8501 -v aiapply-data:/data -e OPENAI_API_KEY ai-apply
docker exec -i <container> python -m aiapply.admin add-user USER --name "Name" --password-stdin
```
