# Job-board source evidence (M3)

Each file here is a **LIVE read-only** HTTP check against a real employer board's documented public endpoint. **No model was called, no account was used, and nothing was submitted.** Each file is a byte-identical copy of the original in the gitignored `runs/sources/`. The files contain only public posting metadata (IDs, titles, locations, URLs), the request summaries, and the check results.

A real HTTP response proves **source connectivity** and the availability check's behaviour. It is not evidence of an agent's decision.

| File | Run at (UTC) | Result |
|---|---|---|
| `LIVE-smoke-20261116T032342Z.json` | 2026-11-16 03:23:40 | Flexport (Greenhouse) 204 postings; `7961631` "Accounting Analyst" **OPEN**. **Samsara failed** with a truncated body over the 3 MB cap, reported as malformed JSON (INC-006). Loadsmart (Lever) 14 postings; `21d68289-…` **OPEN**. |
| `LIVE-smoke-20261116T032514Z.json` | 2026-11-16 03:25:11 | After the INC-006 fix: Flexport 204 postings, `7961631` **OPEN** at 03:25:11. **Samsara 317 postings**, `8337673` "Business Technology Operations Support Specialist" **OPEN** at 03:25:12, with an employer-hosted application link that delegates to the same Greenhouse ID. Loadsmart 14 postings, `21d68289-4991-4a2b-b6f6-462b175c389f` **OPEN** at 03:25:14. |
| `LIVE-generic-page-vs-endpoint-20261116T034124Z.json` | 2026-11-16 03:41:22 and 03:41:24 | A saved side-by-side capture for nonexistent `greenhouse:samsara:1`. The employer page `samsara.com/company/careers/roles/1?gh_jid=1` returned 302 → generic `/company/careers/roles` → **HTTP 200**, while the official posting endpoint returned **HTTP 404**. This was captured because the ~03:25 naive GET in the row below was printed to the terminal but not saved. |
| `LIVE-negative-control.json` | 2026-11-16 ~03:25 | Deliberately nonexistent IDs: `greenhouse:samsara:1` and `lever:loadsmart:00000000-…` both **CLOSED**, from HTTP 404 on the official posting endpoints. For comparison, a plain GET of the employer page for ID 1 returned **HTTP 200** after a 302 redirect to the generic `https://www.samsara.com/company/careers/roles`. That 200 is exactly what the check refuses to treat as "open". |

The keyword choice is a literal title match, which is why an "Accounting Analyst" posting was picked for Flexport. Postings change daily, so these runs are not reproducible; the fixture tests are.

**Board ownership** is in `data/sources/employers.json`:
- **Flexport:** the official careers page links to `job-boards.greenhouse.io/flexport/jobs/<id>`, and the board API name is "Flexport".
- **Loadsmart:** the official careers page links to `jobs.lever.co/loadsmart/`.
- **Samsara:** the board API name is "Samsara", and every `absolute_url` is an employer-hosted `samsara.com/...?gh_jid=<id>` page.
