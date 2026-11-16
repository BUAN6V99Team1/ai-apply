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
