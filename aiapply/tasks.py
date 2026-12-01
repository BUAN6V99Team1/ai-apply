"""Background preparation that does not depend on the browser (INC-019, 2026-12-01).

Before: preparation ran inside the Streamlit script run. Switching an app tab makes Streamlit stop that script run by
raising ``StopException`` (a ``BaseException``) at the next Streamlit call, which here was the progress update after
the Preparer's second step. The run stopped between two model requests, wrote no trace and no run record, and left
the job's preparation reservation in place, so the job looked "in progress" with nothing to show.

Now a preparation runs in a worker thread of the server process with its own server-side session for the same
account, so neither navigation, a page refresh, closing the browser nor signing out stops it. Its state is a row of
``prep_tasks`` in the account workspace, not a UI object:

* ``running``: started, worker believed alive; ``heartbeat_at`` is refreshed every few seconds and at every event.
* ``finished``: the preparation returned; ``result`` holds its outcome (queued, needs attention, stopped, ...).
* ``failed``: the worker raised; the error is recorded and the reservation released.
* ``interrupted``: established after the fact. The worker is not alive (its thread ended in this process without
  finishing, or its process stopped: no heartbeat for ``STALE_S``) **and** the ledger has no request of that run whose
  outcome is still open. Only then is the job's reservation released and a fresh attempt allowed.

Liveness uses what this architecture has: the thread object (same process) and the heartbeat (any process). A run
whose ledger still holds an open request is never declared interrupted; it is reported as "outcome uncertain".
"""
from __future__ import annotations

import json
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

PROCESS_TOKEN = uuid.uuid4().hex  # this server process
HEARTBEAT_S = 5.0
STALE_S = 90.0  # no heartbeat for this long from another process: that worker is gone
_THREADS: dict[str, threading.Thread] = {}
_START_LOCK = threading.Lock()

SCHEMA = """CREATE TABLE IF NOT EXISTS prep_tasks (
  run_id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, posting_id TEXT NOT NULL, title TEXT, employer TEXT,
  search_dir TEXT, status TEXT NOT NULL, started_at TEXT NOT NULL, heartbeat_at REAL NOT NULL, finished_at TEXT,
  process_token TEXT NOT NULL, pid INTEGER, last_event TEXT, events INTEGER NOT NULL DEFAULT 0, detail TEXT,
  result TEXT)"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class _conn:
    """The account workspace database with the ``prep_tasks`` table present (a context manager, like ``space.conn``)."""

    def __init__(self, space) -> None:
        self._w = space.conn()

    def __enter__(self):
        c = self._w.__enter__()
        c.execute(SCHEMA)
        return c

    def __exit__(self, *exc):
        return self._w.__exit__(*exc)


def _row(r) -> dict[str, Any]:
    d = dict(r)
    d["result"] = json.loads(d["result"]) if d.get("result") else None
    return d


def tasks(space, profile_id: str | None = None, posting_id: str | None = None) -> list[dict[str, Any]]:
    q, args = "SELECT * FROM prep_tasks WHERE 1=1", []
    if profile_id:
        q, args = q + " AND profile_id=?", args + [profile_id]
    if posting_id:
        q, args = q + " AND posting_id=?", args + [posting_id]
    with _conn(space) as c:
        return [_row(r) for r in c.execute(q + " ORDER BY started_at DESC", args)]


def task(space, run_id: str) -> dict[str, Any] | None:
    with _conn(space) as c:
        r = c.execute("SELECT * FROM prep_tasks WHERE run_id=?", (run_id,)).fetchone()
    return _row(r) if r else None


def alive(t: dict[str, Any]) -> bool | None:
    """True: the worker is running. False: it is not. None: another process owns it and its heartbeat is recent."""
    if t["status"] != "running":
        return False
    if t["process_token"] == PROCESS_TOKEN:
        th = _THREADS.get(t["run_id"])
        return bool(th and th.is_alive())
    return None if time.time() - (t["heartbeat_at"] or 0) < STALE_S else False


def open_requests(ledger, run_id: str) -> int:
    """Ledger requests of this run still reserved (sent or about to be sent, outcome not settled)."""
    return sum(1 for r in ledger.stale_reservations() if r.get("run_id") == run_id)


def state(space, ledger, t: dict[str, Any]) -> str:
    """running | uncertain | interrupted | finished | failed | recovered (a display state; nothing is changed)."""
    if t["status"] != "running":
        return t["status"]
    a = alive(t)
    if a or a is None:
        return "running"
    return "uncertain" if open_requests(ledger, t["run_id"]) else "interrupted"


def active(space, ledger, profile_id: str, posting_id: str) -> dict[str, Any] | None:
    """The running (or uncertain) preparation of this job, if any."""
    for t in tasks(space, profile_id, posting_id):
        if state(space, ledger, t) in ("running", "uncertain"):
            return t
    return None


def _update(space, run_id: str, **fields: Any) -> None:
    sets = ", ".join(f"{k}=?" for k in fields)
    with _conn(space) as c:
        c.execute(f"UPDATE prep_tasks SET {sets} WHERE run_id=?", (*fields.values(), run_id))


def start(space, ledger, *, run_id: str, profile_id: str, posting_id: str, title: str | None, employer: str | None,
          search_dir: str, work: Callable[[str, Callable[[dict], None]], dict[str, Any]],
          on_done: Callable[[dict[str, Any] | None, BaseException | None], None] | None = None) -> dict[str, Any]:
    """Start ``work(run_id, on_event)`` in a worker thread unless this job already has a live preparation.
    ``work`` must not use any UI or browser-session object."""
    with _START_LOCK:
        cur = active(space, ledger, profile_id, posting_id)
        if cur is not None:
            return {"status": "already_running", "run_id": cur["run_id"], "task": cur}
        with _conn(space) as c:
            c.execute("INSERT INTO prep_tasks(run_id, profile_id, posting_id, title, employer, search_dir, status, "
                      "started_at, heartbeat_at, process_token, pid) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (run_id, profile_id, posting_id, title, employer, search_dir, "running", _now(), time.time(),
                       PROCESS_TOKEN, os.getpid()))
        stop = threading.Event()

        def beat() -> None:
            while not stop.wait(HEARTBEAT_S):
                try:
                    _update(space, run_id, heartbeat_at=time.time())
                except Exception:  # noqa: BLE001 - a missed heartbeat only delays detection
                    pass

        def on_event(e: dict[str, Any]) -> None:
            from aiapply import story as sy
            try:
                if e.get("kind") in ("observation", "review", "availability_check", "handoff", "return", "baseline",
                                     "comparison") and not (e.get("kind") == "observation"
                                                            and e.get("tool") == "request_review"):
                    with _conn(space) as c:
                        c.execute("UPDATE prep_tasks SET last_event=?, events=events+1, heartbeat_at=? WHERE run_id=?",
                                  (sy.event_text(e, {}), time.time(), run_id))
            except Exception:  # noqa: BLE001 - progress display only
                pass

        def body() -> None:
            hb = threading.Thread(target=beat, daemon=True, name=f"heartbeat-{run_id}")
            hb.start()
            result, error = None, None
            try:
                result = work(run_id, on_event)
                _update(space, run_id, status="finished", finished_at=_now(), heartbeat_at=time.time(),
                        detail=(result or {}).get("detail"), result=json.dumps(_compact(result), ensure_ascii=False))
            except BaseException as exc:  # noqa: BLE001 - recorded; the reservation is released by the work itself
                error = exc
                _update(space, run_id, status="failed", finished_at=_now(), heartbeat_at=time.time(),
                        detail=f"{type(exc).__name__}: {str(exc)[:300]}")
            finally:
                stop.set()
                if on_done is not None:
                    try:
                        on_done(result, error)
                    except Exception:  # noqa: BLE001
                        pass
        th = threading.Thread(target=body, daemon=True, name=f"prepare-{run_id}")
        _THREADS[run_id] = th
        th.start()
        return {"status": "started", "run_id": run_id}


def _compact(r: dict[str, Any] | None) -> dict[str, Any] | None:
    if r is None:
        return None
    keep = ("status", "detail", "run_id", "outcome", "existing", "requests", "mode")
    return json.loads(json.dumps({k: r.get(k) for k in keep}, default=str))


def mark_interrupted(space, run_id: str, detail: str) -> None:
    _update(space, run_id, status="interrupted", finished_at=_now(), detail=detail)


def wait(run_id: str, timeout: float = 60.0) -> bool:
    """For tests and operator scripts: wait for this process's worker to end."""
    th = _THREADS.get(run_id)
    if th is None:
        return True
    th.join(timeout)
    return not th.is_alive()
