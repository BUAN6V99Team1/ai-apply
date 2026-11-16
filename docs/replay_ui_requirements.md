# Replay UI requirement (grading)

The public demo must include a **zero-paid-call replay** of saved runs. A grader clicks any decision and sees:

1. which agent decided (Scout or Preparer);
2. the observation that came before it, meaning exactly what the model had just seen;
3. the tools available at that turn;
4. the tool the model selected and its arguments, including the recorded one-line `why`;
5. the actual tool result;
6. the next action, or the stop reason.

The replay must visibly distinguish five kinds of event: **model decisions**, **seeded inputs** (scenario or test setup), **SCRIPTED choices** (test doubles), **renderer measurements**, and **workflow events** (handoff, return, stop). When a decision involves a document, the replay links the exact version: the draft JSON and the rendered PDF for that `version` and `content_hash`.

Replays read saved traces only, never the API. Original traces are shown as recorded and are never edited. Any fields the UI derives must be labelled as derived.

## What `aiapply-workflow-trace-v1` already supports

Checked against `evidence/workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c/trace.json`.

| Requirement | Supported? | Where / gap |
|---|---|---|
| Agent | Yes | `timeline[].actor` is `scout model` or `preparer model`. Observations carry `agent`. |
| Preceding observation | **Partial** | For later turns, it is the previous `observation` event of the same agent. The **opening input** of each agent session is not stored verbatim: the Scout's session message, and the Preparer's `HANDOFF FROM SCOUT …` message, of which only the `brief` is stored in the `handoff` event. The exact text of an incoming Preparer return is stored in the Scout's own trace steps but not in the workflow timeline, which holds only the `return` payload. |
| Tools available at the turn | **No** | Each agent's tool list is static (`TOOL_DEFINITIONS`), but the trace does not record tool names, a schema hash, or the code commit. |
| Selected tool and arguments | Yes | `tool_call` events: `tool`, `arguments`, `why`, `agent_step`. |
| Actual result | Yes | `observation` events: `ok`, `result`. |
| Next action or stop reason | Yes | The next `seq`, plus `terminal` and `stop` events with `stop_reason`, plus `outcome`. |
| Model decision vs workflow vs tool | Yes | Actors `* model`, `deterministic tool`, and `workflow`. |
| Seeded inputs | Partial | Seeded Preparer drafts appear in the timeline as `test setup (seeded)`. Scout seeded observations appear in `scout_seeded_observations`, not in the timeline. |
| SCRIPTED vs LIVE | Run level only | `mode` covers the whole run. Events have no per-event flag, though every event in a run shares the run's mode. |
| Renderer measurements | Partial | Inside `render_draft` observations (`renderer`, `measured_pages`, `within_limit`), which are not a separate actor. |
| Exact document version link | Partial | Save and render events carry `version` and `content_hash`. File paths follow a convention (`preparer-N/drafts/<version>.json`, `preparer-N/renders/<version>.pdf`) and are not stored per event. Events don't record which `preparer-N` session they belong to. `package_dir` records the original `runs/…` path. |
| Cost per decision | Yes | `tool_call.cost`: requested model, API-reported model, token counts, cached input, and USD. |

## Fields to add to future traces

Add these in a new trace format version, and leave existing traces unchanged:
- Per request:
  - the exact input items appended since the previous turn, including opening and incoming messages;
  - the offered tool names and a tool-schema hash;
  - the instructions hash;
  - the code commit.
- Per event:
  - `mode` (LIVE, SCRIPTED, or seeded);
  - `session` (for example `preparer-1`);
  - an ISO timestamp;
  - the API response ID.
- `artifact` paths, relative to the run directory, on `save_*`, `render_draft`, and `queue_for_review` events.
- A distinct `renderer` actor, or a `measurement` sub-record, for page counts.
- Scout seeded observations as timeline events.

## `aiapply-workflow-trace-v2` (M2): what new traces support

Example: `evidence/workflow/SCRIPTED-m2-planted-claim-0388-wf-20261116T022123Z-061467/`. Historical v1 traces are unchanged. A replay must show the fields below as **"not recorded (v1)"** for them, not invent values.

| Requirement | v2 support |
|---|---|
| Preceding observation | Every `tool_call` has `preceding_event`: the `seq` of the latest `model_input` or `observation` that the same agent `session` had seen. `model_input` events store the exact opening text and any incoming workflow message, such as a Preparer return. |
| Tools offered | `tool_call.tool_set` is an ID into `tool_sets.json`, stored once per run. It holds the instructions, the full tool definitions, and the judge's output schema; `trace.tool_sets` holds the summary. |
| Selected tool and arguments | `tool_call.tool`, `arguments`, `why`, `response_id`, `at`. |
| Result | `observation.result` and `ok`, with `artifacts` (paths relative to the run directory). |
| Next action or stop | The next `tool_call` in the same session, or `terminal` and `stop` events. Stop events list `drafts_kept`. |
| Who decided | `selected_by`: `LIVE model` or `SCRIPTED` on `tool_call`, and `LIVE model` or `SCRIPTED judge output` on `review`. Seeded inputs have actor `scenario (seeded)` or `test setup (seeded)`. Deterministic results have actor `deterministic tool`. Code checks on judge output are in `review.code_validation`. |
| Renderer measurements | Inside `render_draft` observations (`renderer`, `measured_pages`, `within_limit`, `artifacts` → PDF). |
| Judge cycle | `judge_cycles`, derived by code and labelled as such. Each entry links the reviewed versions, the findings (excerpt, `evidence_ref`, `source_quote`), the Preparer's next action, the saved revisions with removed and added text and artifact paths, the recheck review, and the queued versions. |
| Reconstruct inputs | `input_snapshot`: profile path and version, posting paths with text hashes, scenario path and hash, and code commit (with `+uncommitted-changes` if the tree was dirty). No prompts or documents are duplicated per step. |

M3 adds event kinds the replay should show by origin:
- `source_fetch` and `source_fetch_posting` (actor `provider response`): the request URL, status, redirects, and posting count.
- `history_lookup` and `queue_lookup` (actor `database lookup`).
- `history_write`, `queue_write`, and `reservation` (actor `database write`). A `reservation` result is `acquired`, `in_progress`, `queued`, `lost`, or `released`, and never shows the token.
- `availability_check` (actor `deterministic check`): `result`, `reason`, `checked_at`, `checks[]`, `corroboration`, and `mode` (LIVE or SIMULATED).

Remaining gaps: `review` events do not store the judge's full input, which is reconstructible from `input_snapshot` plus the reviewed draft artifacts. `cost.cached_input_tokens` depends on what the API supplies.
