"""Persistent job history (SQLite), used by the Scout's history checks and the Preparer's queue.

Lifecycle states (``jobs.state``):

* ``discovered``: seen in a board listing. **Suppresses nothing**; a run that stops
  before assessing the job must not hide it next time.
* ``handed_off``: the Scout recommended preparation. Not suppressing on its own; the
  queue entry decides whether a package exists.
* ``clarification_requested`` / ``returned_by_preparer``: reasons are kept and shown to the
  Scout. They do not suppress; the model decides what to do with them.
* ``held_unavailable`` / ``held_unverified``: the release-time availability check failed.
  Drafts are kept; the reason is recorded.
* ``rejected``: suppresses future handoffs.
* ``awaiting_review``: a package is queued (exactly one queue row per job). Suppresses.
* ``approved``: the candidate approved the package. This is a human action, never set by an agent.
* ``applied_confirmed``: the candidate confirmed applying outside AI Apply. Also a human
  action. Opening a link or downloading a document never sets it.

``queue`` has ``identity`` as its PRIMARY KEY, so duplicate prevention holds across process
restarts, retries, and overlapping attempts (``BEGIN IMMEDIATE`` + the unique key). A queue
row is inserted only *after* its package directory has been written and moved into place,
and it records the manifest's SHA-256, so the database never claims a package that does not
exist. ``queue_entry`` re-checks that the package is still usable.

The database path is configurable (``--db``, ``AIAPPLY_DB``, or a path argument). The default
``runs/history.sqlite3`` is gitignored.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.evidence import REPO_ROOT

DEFAULT_DB_PATH = REPO_ROOT / "runs" / "history.sqlite3"
SUPPRESSING = ("rejected", "awaiting_review", "approved", "applied_confirmed")
HUMAN_ONLY = ("approved", "applied_confirmed")
LOCKED = ("awaiting_review", "approved", "applied_confirmed")  # agents cannot move a job out of these

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  identity TEXT PRIMARY KEY, provider TEXT, board TEXT, source_posting_id TEXT, employer TEXT,
  title TEXT, location TEXT, posting_url TEXT, application_url TEXT,
  first_seen_at TEXT, last_seen_at TEXT,
  state TEXT NOT NULL DEFAULT 'discovered', state_reason TEXT, state_at TEXT, state_run_id TEXT
);
CREATE TABLE IF NOT EXISTS job_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, identity TEXT NOT NULL, at TEXT NOT NULL, run_id TEXT,
  kind TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS queue (
  identity TEXT PRIMARY KEY, run_id TEXT NOT NULL, package_dir TEXT NOT NULL, manifest_sha256 TEXT NOT NULL,
  resume_version TEXT, cover_letter_version TEXT, queued_at TEXT NOT NULL, availability TEXT
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_db_path() -> str:
    return os.environ.get("AIAPPLY_DB") or str(DEFAULT_DB_PATH)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def portable(path: Path) -> str:
    path = Path(path).resolve()
    return path.relative_to(REPO_ROOT).as_posix() if path.is_relative_to(REPO_ROOT) else path.as_posix()


class HistoryStore:
    def __init__(self, path: str | Path | None = None) -> None:
        self.path = str(path or default_db_path())
        self._memory = self.path == ":memory:"
        self._lock = threading.Lock()
        if not self._memory:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._shared = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None) if self._memory else None
        with self._conn() as c:
            c.executescript(SCHEMA)

    # One short-lived connection per operation (file DB), so separate processes and threads
    # coordinate through SQLite's own locking.
    def _conn(self):
        store = self

        class _Ctx:
            def __enter__(self_inner):
                if store._memory:
                    store._lock.acquire()
                    self_inner.c = store._shared
                else:
                    self_inner.c = sqlite3.connect(store.path, timeout=30, isolation_level=None)
                self_inner.c.row_factory = sqlite3.Row
                return self_inner.c

            def __exit__(self_inner, *exc):
                if store._memory:
                    store._lock.release()
                else:
                    self_inner.c.close()
                return False

        return _Ctx()

    @staticmethod
    def _event(c, identity: str, run_id: str | None, kind: str, detail: dict[str, Any] | None = None) -> None:
        c.execute("INSERT INTO job_events(identity, at, run_id, kind, detail) VALUES (?,?,?,?,?)",
                  (identity, now(), run_id, kind, json.dumps(detail or {}, ensure_ascii=False)))

    # --- discovery ------------------------------------------------------------------------

    def upsert_seen(self, identity: str, meta: dict[str, Any], run_id: str | None) -> dict[str, Any]:
        """Record that a listing showed this job. Never changes its disposition."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT title FROM jobs WHERE identity=?", (identity,)).fetchone()
            at = now()
            if row is None:
                c.execute("""INSERT INTO jobs(identity, provider, board, source_posting_id, employer, title, location,
                             posting_url, application_url, first_seen_at, last_seen_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                          (identity, meta.get("provider"), meta.get("board"), meta.get("source_posting_id"),
                           meta.get("employer"), meta.get("title"), meta.get("location"), meta.get("posting_url"),
                           meta.get("application_url"), at, at))
                self._event(c, identity, run_id, "discovered", {"title": meta.get("title")})
                out = {"new": True, "renamed_from": None}
            else:
                renamed = row["title"] if row["title"] != meta.get("title") else None
                c.execute("""UPDATE jobs SET title=?, location=?, posting_url=?, application_url=?, last_seen_at=?
                             WHERE identity=?""", (meta.get("title"), meta.get("location"), meta.get("posting_url"),
                                                   meta.get("application_url"), at, identity))
                if renamed:
                    self._event(c, identity, run_id, "renamed", {"from": renamed, "to": meta.get("title")})
                out = {"new": False, "renamed_from": renamed}
            c.execute("COMMIT")
            return out

    # --- dispositions -----------------------------------------------------------------------

    def set_state(self, identity: str, state: str, reason: str, run_id: str | None,
                  detail: dict[str, Any] | None = None, *, human: bool = False) -> bool:
        if state in HUMAN_ONLY and not human:
            raise PermissionError(f"{state!r} can only be recorded by an explicit human action")
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT state FROM jobs WHERE identity=?", (identity,)).fetchone()
            if row is None:
                c.execute("INSERT INTO jobs(identity, first_seen_at, last_seen_at) VALUES (?,?,?)", (identity, now(), now()))
                current = "discovered"
            else:
                current = row["state"]
            allowed = not (current in LOCKED and not human and state != current)
            if allowed:
                c.execute("UPDATE jobs SET state=?, state_reason=?, state_at=?, state_run_id=? WHERE identity=?",
                          (state, reason, now(), run_id, identity))
                self._event(c, identity, run_id, state, {"reason": reason, **(detail or {})})
            else:
                self._event(c, identity, run_id, "state_change_refused",
                            {"current": current, "requested": state, "reason": reason})
            c.execute("COMMIT")
            return allowed

    def mark_approved(self, identity: str, approved_by: str) -> bool:
        """Explicit human approval of the queued package (UI milestone). Never called by agents."""
        return self.set_state(identity, "approved", f"approved by {approved_by}", None, human=True)

    def mark_applied_confirmed(self, identity: str, confirmed_by: str, note: str = "") -> bool:
        """Explicit human confirmation that an application was submitted outside AI Apply."""
        return self.set_state(identity, "applied_confirmed", f"confirmed by {confirmed_by}. {note}".strip(), None, human=True)

    # --- queue -----------------------------------------------------------------------------

    def queue_entry(self, identity: str) -> dict[str, Any] | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM queue WHERE identity=?", (identity,)).fetchone()
        if row is None:
            return None
        entry = dict(row)
        entry["availability"] = json.loads(entry["availability"]) if entry["availability"] else None
        pkg = Path(entry["package_dir"])
        pkg = pkg if pkg.is_absolute() else REPO_ROOT / pkg
        manifest = pkg / "manifest.json"
        entry["package_usable"] = manifest.exists() and file_sha256(manifest) == entry["manifest_sha256"]
        return entry

    def try_queue(self, identity: str, *, run_id: str, package_dir: Path, resume_version: str,
                  cover_letter_version: str, availability: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:
        """Atomically register a written package. Returns ("queued", entry) or ("duplicate", existing entry)."""
        manifest = Path(package_dir) / "manifest.json"
        sha = file_sha256(manifest)  # raises if the package is missing: never register a package that is not there
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM queue WHERE identity=?", (identity,)).fetchone():
                self._event(c, identity, run_id, "duplicate_queue_refused", {"package_dir": portable(package_dir)})
                c.execute("COMMIT")
                return "duplicate", self.queue_entry(identity)
            if c.execute("SELECT 1 FROM jobs WHERE identity=?", (identity,)).fetchone() is None:
                c.execute("INSERT INTO jobs(identity, first_seen_at, last_seen_at) VALUES (?,?,?)", (identity, now(), now()))
            c.execute("""INSERT INTO queue(identity, run_id, package_dir, manifest_sha256, resume_version,
                         cover_letter_version, queued_at, availability) VALUES (?,?,?,?,?,?,?,?)""",
                      (identity, run_id, portable(package_dir), sha, resume_version, cover_letter_version, now(),
                       json.dumps(availability) if availability else None))
            c.execute("UPDATE jobs SET state='awaiting_review', state_reason=?, state_at=?, state_run_id=? WHERE identity=?",
                      (f"package queued for human review ({resume_version}, {cover_letter_version})", now(), run_id, identity))
            self._event(c, identity, run_id, "awaiting_review", {"package_dir": portable(package_dir), "manifest_sha256": sha})
            c.execute("COMMIT")
        return "queued", self.queue_entry(identity)

    # --- lookups ---------------------------------------------------------------------------

    def job(self, identity: str) -> dict[str, Any] | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM jobs WHERE identity=?", (identity,)).fetchone()
        return dict(row) if row else None

    def history(self, identity: str, limit: int = 20) -> dict[str, Any]:
        job = self.job(identity)
        with self._conn() as c:
            events = [{"at": r["at"], "run_id": r["run_id"], "kind": r["kind"], **json.loads(r["detail"] or "{}")}
                      for r in c.execute("SELECT * FROM job_events WHERE identity=? ORDER BY id DESC LIMIT ?",
                                         (identity, limit))]
        return {"identity": identity, "known": job is not None,
                "state": job["state"] if job else None, "state_reason": job["state_reason"] if job else None,
                "suppresses_new_package": bool(job and job["state"] in SUPPRESSING),
                "first_seen_at": job["first_seen_at"] if job else None,
                "events_newest_first": events, "queue_entry": self.queue_entry(identity)}
