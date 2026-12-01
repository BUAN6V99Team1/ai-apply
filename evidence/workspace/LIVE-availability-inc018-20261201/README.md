# LIVE: posting availability held a reviewed package (INC-018, 2026-12-01)

Samwise Gamgee (built-in fictional profile), `sathya` account, preparation `prep-20261201T062538Z-20ac82` of Waymo
"Data Scientist" (`greenhouse:waymo:7455592`). `summary.json` holds only public job-board HTTP facts and the
recovery's verification record. The run files themselves stay in the gitignored `runs/`.

- **What happened.** The Judge passed `resume-v1` and `cover_letter-v1`. The release-time check found the posting
  listed on Greenhouse's official endpoint (HTTP 200, same ID), but the employer-hosted application page
  `careers.withwaymo.com/jobs?gh_jid=7455592` answered HTTP 202. The old checker called that UNVERIFIED and the save
  was refused. The Preparer then returned the job to the Scout ("unverified/202").
- **What 202 was.** Read-only GETs in the investigation (2026-12-01 ~06:35 UTC) captured the response. It came from
  CloudFront with `x-amzn-waf-action: challenge`, and the body was the AWS WAF JavaScript challenge, with cookie
  domains `clinchtalent.com` and `career-pages.com`, the careers-site host used by the employer. It is a bot
  challenge from an intermediary, not an answer about the job. The same URL alternated between the real posting page
  (200, a URL still carrying `gh_jid=7455592`) and the challenge.
- **Evidence of closure: none.** Greenhouse listed the posting at the time and since.
- **Recovery** (`finalization-1.json` beside the run): no model call and no spending. The recorded deterministic steps
  were replayed and reproduced the recorded content hashes. Each original PDF matched a fresh render of the reviewed
  draft. The recorded CLEAR review covered exactly those versions. The normal `queue_for_review` release checks then
  ran, including a new live availability check, which met the challenge again, so the package carries the "not
  confirmed" warning. A repeat returned "already saved". The original trace and the run's `held` status are unchanged.

Details: `docs/review/availability_inc018_2026-12-01.md`.
