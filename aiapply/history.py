"""Persistent job history (SQLite), used by the Scout's history checks and the Preparer's queue.

Lifecycle states (``jobs.state``):

* ``discovered``: seen in a board listing. **Suppresses nothing**; a run that stops
  before assessing the job must not hide it next time.
* ``recommended``: a discovery search recommended the job (a selectable brief was saved). Not
  suppressing; the candidate decides whether to prepare it.
* ``handed_off``: the Scout recommended preparation. Not suppressing on its own; the
  queue entry decides whether a package exists.
* ``clarification_requested`` / ``clarification_answered`` / ``returned_by_preparer``: reasons
  are kept and shown to the Scout. They do not suppress; the model decides what to do with them.
* ``held_unavailable`` / ``held_unverified``: the release-time availability check failed.
  Drafts are kept; the reason is recorded.
* ``rejected``: suppresses future handoffs.
* ``awaiting_review``: a package is queued (exactly one queue row per candidate and job). Suppresses.
* ``approved``: the candidate approved the package. This is a human action, never set by an agent.
* ``applied_confirmed``: the candidate confirmed applying outside AI Apply. Also a human
  action. Opening a link or downloading a document never sets it.

**Candidate scope** (M4 workspace). Every row belongs to one candidate (``candidate`` column;
``HistoryStore(candidate=...)`` or ``store.for_candidate(...)``). One candidate's rejection, queue
entry, clarification, or reservation never suppresses or blocks the same posting for another
candidate. Databases created before this change are migrated in place on open: their rows are
assigned to ``LEGACY_CANDIDATE_ID`` (Dana Whitcombe, the only candidate that existed then), and the
migration is recorded in the ``meta`` table. Queue rows also record the ``profile_version`` the
package was built from.

``queue`` has ``(candidate, identity)`` as its PRIMARY KEY, so duplicate prevention holds across
process restarts, retries, and overlapping attempts (``BEGIN IMMEDIATE`` + the unique key). A queue
row is inserted only *after* its package directory has been written and moved into place,
and it records the manifest's SHA-256, so the database never claims a package that does not
exist. ``queue_entry`` re-checks that the package is still usable.

**Preparation reservations** (INC-008 follow-up). Before any Preparer or judge request, ``reserve``
atomically claims the job (at the Scout's handoff in the end-to-end runner, or when the candidate
clicks Generate in the workspace). The reservation has a random per-run ``token`` and an expiry. The
owner renews it before every paid Preparer step and judge call; a crashed process therefore blocks
the job only until the reservation expires, after which another run may take over. All renew,
release, and queue operations are token-checked: a stale owner cannot extend, clear, or publish
against the new owner's reservation. ``try_queue`` verifies the token in the same transaction that
inserts the queue row and removes the reservation.

**Clarifications** (revised policy): at most one optional question per candidate and posting.
``clarification`` returns the recorded question and, once given, the candidate's answer.

The database path is configurable (``--db``, ``AIAPPLY_DB``, or a path argument). The default
``runs/history.sqlite3`` is gitignored.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.evidence import REPO_ROOT

DEFAULT_DB_PATH = REPO_ROOT / "runs" / "history.sqlite3"
DEFAULT_RESERVATION_TTL_S = 900.0  # renewed before every paid Preparer/judge call
LEGACY_CANDIDATE_ID = "dana-whitcombe"  # owner of rows written before candidate scoping existed
SUPPRESSING = ("rejected", "awaiting_review", "approved", "applied_confirmed")
HUMAN_ONLY = ("approved", "applied_confirmed", "clarification_answered")
LOCKED = ("awaiting_review", "approved", "applied_confirmed")  # agents cannot move a job out of these

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS jobs (
  candidate TEXT NOT NULL, identity TEXT NOT NULL, provider TEXT, board TEXT, source_posting_id TEXT, employer TEXT,
  title TEXT, location TEXT, posting_url TEXT, application_url TEXT,
  first_seen_at TEXT, last_seen_at TEXT,
  state TEXT NOT NULL DEFAULT 'discovered', state_reason TEXT, state_at TEXT, state_run_id TEXT,
  PRIMARY KEY (candidate, identity)
);
CREATE TABLE IF NOT EXISTS job_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, candidate TEXT NOT NULL, identity TEXT NOT NULL, at TEXT NOT NULL,
  run_id TEXT, kind TEXT NOT NULL, detail TEXT
);
CREATE TABLE IF NOT EXISTS queue (
  candidate TEXT NOT NULL, identity TEXT NOT NULL, run_id TEXT NOT NULL, package_dir TEXT NOT NULL,
  manifest_sha256 TEXT NOT NULL, resume_version TEXT, cover_letter_version TEXT, queued_at TEXT NOT NULL,
  availability TEXT, profile_version TEXT, posting_text_sha256 TEXT,
  PRIMARY KEY (candidate, identity)
);
CREATE TABLE IF NOT EXISTS superseded_packages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, candidate TEXT NOT NULL, identity TEXT NOT NULL, run_id TEXT NOT NULL,
  package_dir TEXT NOT NULL, manifest_sha256 TEXT, resume_version TEXT, cover_letter_version TEXT, queued_at TEXT,
  profile_version TEXT, posting_text_sha256 TEXT, superseded_at TEXT NOT NULL, reason TEXT
);
CREATE TABLE IF NOT EXISTS spend (
  id INTEGER PRIMARY KEY AUTOINCREMENT, candidate TEXT NOT NULL, run_id TEXT NOT NULL, phase TEXT NOT NULL,
  mode TEXT NOT NULL, known_usd REAL NOT NULL, uncertain_usd REAL NOT NULL, requests INTEGER NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS reservations (
  candidate TEXT NOT NULL, identity TEXT NOT NULL, run_id TEXT NOT NULL, token TEXT NOT NULL,
  acquired_at REAL NOT NULL, expires_at REAL NOT NULL,
  PRIMARY KEY (candidate, identity)
)
"""

# Pre-candidate (M3) tables -> candidate-scoped tables. Columns are copied by name.
_LEGACY_COLUMNS = {
    "jobs": ["identity", "provider", "board", "source_posting_id", "employer", "title", "location", "posting_url",
             "application_url", "first_seen_at", "last_seen_at", "state", "state_reason", "state_at", "state_run_id"],
    "job_events": ["id", "identity", "at", "run_id", "kind", "detail"],
    "queue": ["identity", "run_id", "package_dir", "manifest_sha256", "resume_version", "cover_letter_version",
              "queued_at", "availability"],
    "reservations": ["identity", "run_id", "token", "acquired_at", "expires_at"],
}


@dataclass(frozen=True)
class Reservation:
    identity: str
    run_id: str
    token: str
    acquired_at: float
    expires_at: float

    def public(self) -> dict[str, Any]:  # never expose the token in traces
        return {"identity": self.identity, "run_id": self.run_id,
                "acquired_at": _iso(self.acquired_at), "expires_at": _iso(self.expires_at)}


def _iso(t: float) -> str:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def default_db_path() -> str:
    return os.environ.get("AIAPPLY_DB") or str(DEFAULT_DB_PATH)


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def portable(path: Path, base: Path | None = None) -> str:
    """Relative to ``base`` (an account workspace root) or the repository, so a moved data root still resolves."""
    path, base = Path(path).resolve(), Path(base or REPO_ROOT).resolve()
    return path.relative_to(base).as_posix() if path.is_relative_to(base) else path.as_posix()


def _statements(sql: str) -> list[str]:
    return [s.strip() for s in sql.split(";") if s.strip()]


def _availability_detail(a: dict[str, Any], via: str) -> dict[str, Any]:
    """The facts of one availability check that the app shows (the full record stays in the trace or manifest)."""
    from aiapply.sources.availability import SUMMARY
    return {"result": a.get("result"), "summary": a.get("summary") or SUMMARY.get(a.get("result"), a.get("result")),
            "reason": a.get("reason"), "checked_at": a.get("checked_at"), "mode": a.get("mode"),
            "closed_evidence": a.get("closed_evidence", a.get("result") == "closed"),
            "application_url": a.get("application_url"), "via": via,
            "checks": [{k: c.get(k) for k in ("step", "url", "status", "final_url", "finding", "challenge", "headers",
                                              "attempts") if c.get(k) is not None} for c in a.get("checks") or []]}


class HistoryStore:
    def __init__(self, path: str | Path | None = None, clock: Any = None, candidate: str = LEGACY_CANDIDATE_ID,
                 base_dir: str | Path | None = None) -> None:
        self.candidate = candidate
        self.base_dir = Path(base_dir) if base_dir is not None else REPO_ROOT  # package paths are stored relative to it
        self.path = str(path or default_db_path())
        self.clock = clock or time.time  # injectable for expiry tests
        self._memory = self.path == ":memory:"
        self._lock = threading.Lock()
        if not self._memory:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._shared = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None) if self._memory else None
        with self._conn() as c:
            self._migrate(c)
            for stmt in _statements(SCHEMA):
                c.execute(stmt)
            cols = {r[1] for r in c.execute("PRAGMA table_info(queue)")}
            for col in ("profile_version", "posting_text_sha256"):
                if col not in cols:
                    c.execute(f"ALTER TABLE queue ADD COLUMN {col} TEXT")
            if "availability" not in {r[1] for r in c.execute("PRAGMA table_info(superseded_packages)")}:
                c.execute("ALTER TABLE superseded_packages ADD COLUMN availability TEXT")

    def for_candidate(self, candidate: str) -> "HistoryStore":
        """The same database scoped to another candidate (shares the connection for ':memory:')."""
        other = copy.copy(self)
        other.candidate = candidate
        return other

    @staticmethod
    def _migrate(c) -> None:
        """Move pre-candidate tables to the candidate-scoped schema in one transaction."""
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        legacy = [t for t in _LEGACY_COLUMNS if t in tables
                  and "candidate" not in {r[1] for r in c.execute(f"PRAGMA table_info({t})")}]
        if not legacy:
            return
        c.execute("BEGIN IMMEDIATE")
        try:
            for t in legacy:
                c.execute(f"ALTER TABLE {t} RENAME TO {t}_pre_candidate")
            for stmt in _statements(SCHEMA):
                c.execute(stmt)
            for t in legacy:
                have = {r[1] for r in c.execute(f"PRAGMA table_info({t}_pre_candidate)")}
                cols = ", ".join(col for col in _LEGACY_COLUMNS[t] if col in have)
                c.execute(f"INSERT INTO {t}(candidate, {cols}) SELECT ?, {cols} FROM {t}_pre_candidate",
                          (LEGACY_CANDIDATE_ID,))
                c.execute(f"DROP TABLE {t}_pre_candidate")
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('candidate_scope_migration', ?)",
                      (json.dumps({"at": now(), "tables": legacy, "assigned_to": LEGACY_CANDIDATE_ID}),))
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise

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

    def _event(self, c, identity: str, run_id: str | None, kind: str, detail: dict[str, Any] | None = None) -> None:
        c.execute("INSERT INTO job_events(candidate, identity, at, run_id, kind, detail) VALUES (?,?,?,?,?,?)",
                  (self.candidate, identity, now(), run_id, kind, json.dumps(detail or {}, ensure_ascii=False)))

    def _ensure_job(self, c, identity: str) -> None:
        if c.execute("SELECT 1 FROM jobs WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone() is None:
            c.execute("INSERT INTO jobs(candidate, identity, first_seen_at, last_seen_at) VALUES (?,?,?,?)",
                      (self.candidate, identity, now(), now()))

    # --- discovery ------------------------------------------------------------------------

    def upsert_seen(self, identity: str, meta: dict[str, Any], run_id: str | None) -> dict[str, Any]:
        """Record that a listing showed this job. Never changes its disposition."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT title FROM jobs WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
            at = now()
            if row is None:
                c.execute("""INSERT INTO jobs(candidate, identity, provider, board, source_posting_id, employer, title,
                             location, posting_url, application_url, first_seen_at, last_seen_at)
                             VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (self.candidate, identity, meta.get("provider"), meta.get("board"), meta.get("source_posting_id"),
                           meta.get("employer"), meta.get("title"), meta.get("location"), meta.get("posting_url"),
                           meta.get("application_url"), at, at))
                self._event(c, identity, run_id, "discovered", {"title": meta.get("title")})
                out = {"new": True, "renamed_from": None}
            else:
                renamed = row["title"] if row["title"] != meta.get("title") else None
                c.execute("""UPDATE jobs SET title=?, location=?, posting_url=?, application_url=?, last_seen_at=?
                             WHERE candidate=? AND identity=?""",
                          (meta.get("title"), meta.get("location"), meta.get("posting_url"),
                           meta.get("application_url"), at, self.candidate, identity))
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
            row = c.execute("SELECT state FROM jobs WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
            if row is None:
                self._ensure_job(c, identity)
                current = "discovered"
            else:
                current = row["state"]
            allowed = not (current in LOCKED and not human and state != current)
            if allowed:
                c.execute("UPDATE jobs SET state=?, state_reason=?, state_at=?, state_run_id=? WHERE candidate=? AND identity=?",
                          (state, reason, now(), run_id, self.candidate, identity))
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
            row = c.execute("SELECT * FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
        if row is None:
            return None
        entry = dict(row)
        entry["availability"] = json.loads(entry["availability"]) if entry["availability"] else None
        pkg = Path(entry["package_dir"])
        pkg = pkg if pkg.is_absolute() else self.base_dir / pkg
        entry["package_path"] = str(pkg)
        manifest = pkg / "manifest.json"
        entry["package_usable"] = manifest.exists() and file_sha256(manifest) == entry["manifest_sha256"]
        return entry

    # --- posting availability (a fact separate from the documents; INC-018) --------------------

    def record_availability(self, identity: str, run_id: str | None, availability: dict[str, Any],
                            via: str) -> dict[str, Any]:
        """Record one deterministic availability check (no model). With a saved package, a closed result marks the
        job closed (documents kept) and a later non-closed result returns it to awaiting review."""
        detail = _availability_detail(availability, via)
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            self._ensure_job(c, identity)
            self._event(c, identity, run_id, "availability_check", detail)
            if c.execute("SELECT 1 FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone():
                cur = c.execute("SELECT state FROM jobs WHERE candidate=? AND identity=?",
                                (self.candidate, identity)).fetchone()["state"]
                if detail["result"] == "closed" and cur == "awaiting_review":
                    c.execute("UPDATE jobs SET state='held_unavailable', state_reason=?, state_at=? "
                              "WHERE candidate=? AND identity=?",
                              ("posting closed when checked again; reviewed documents kept", now(),
                               self.candidate, identity))
                elif detail["result"] != "closed" and cur == "held_unavailable":
                    c.execute("UPDATE jobs SET state='awaiting_review', state_reason=?, state_at=? "
                              "WHERE candidate=? AND identity=?",
                              (f"package queued for human review; posting {detail['summary'].lower()} when checked again",
                               now(), self.candidate, identity))
            c.execute("COMMIT")
        return detail

    def availability_history(self, identity: str) -> list[dict[str, Any]]:
        """Every recorded availability check for this job, oldest first."""
        with self._conn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT at, run_id, detail FROM job_events WHERE candidate=? AND identity=? AND kind='availability_check' "
                "ORDER BY id", (self.candidate, identity))]
        return [{**json.loads(r["detail"] or "{}"), "recorded_at": r["at"], "run_id": r["run_id"]} for r in rows]

    def latest_availability(self, identity: str) -> dict[str, Any] | None:
        hist = self.availability_history(identity)
        if hist:
            return hist[-1]
        entry = self.queue_entry(identity)
        a = (entry or {}).get("availability")
        return _availability_detail(a, "at saving") if a else None

    # --- preparation reservations ------------------------------------------------------------

    def reserve(self, identity: str, run_id: str, ttl_s: float = DEFAULT_RESERVATION_TTL_S
                ) -> tuple[str, Reservation | dict[str, Any] | None]:
        """Claim a job for preparation. Returns one of:
        ("acquired", Reservation) | ("in_progress", other run's public reservation) | ("queued", queue entry)."""
        t = self.clock()
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone():
                c.execute("COMMIT")
                return "queued", self.queue_entry(identity)
            row = c.execute("SELECT * FROM reservations WHERE candidate=? AND identity=?",
                            (self.candidate, identity)).fetchone()
            if row is not None and row["expires_at"] > t:
                other = Reservation(identity, row["run_id"], row["token"], row["acquired_at"], row["expires_at"])
                c.execute("COMMIT")
                return "in_progress", other.public()
            res = Reservation(identity, run_id, uuid.uuid4().hex, t, t + ttl_s)
            c.execute("INSERT OR REPLACE INTO reservations(candidate, identity, run_id, token, acquired_at, expires_at) "
                      "VALUES (?,?,?,?,?,?)", (self.candidate, identity, run_id, res.token, res.acquired_at, res.expires_at))
            self._ensure_job(c, identity)
            detail = {"expires_at": _iso(res.expires_at)}
            if row is not None:
                detail["took_over_from_run"] = row["run_id"]
                detail["previous_expired_at"] = _iso(row["expires_at"])
            self._event(c, identity, run_id, "reservation_taken_over" if row is not None else "reserved", detail)
            c.execute("COMMIT")
            return "acquired", res

    def renew(self, res: Reservation, ttl_s: float = DEFAULT_RESERVATION_TTL_S) -> bool:
        """Extend our reservation. False if it expired or another run now owns the job."""
        t = self.clock()
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute("UPDATE reservations SET expires_at=? WHERE candidate=? AND identity=? AND token=? AND expires_at>?",
                            (t + ttl_s, self.candidate, res.identity, res.token, t))
            ok = cur.rowcount == 1
            if not ok:
                self._event(c, res.identity, res.run_id, "reservation_lost", {"at": _iso(t)})
            c.execute("COMMIT")
            return ok

    def release(self, res: Reservation, outcome: str) -> bool:
        """Remove our reservation only (token-checked). Job state and history are kept."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute("DELETE FROM reservations WHERE candidate=? AND identity=? AND token=?",
                            (self.candidate, res.identity, res.token))
            ok = cur.rowcount == 1
            self._event(c, res.identity, res.run_id, "reservation_released" if ok else "reservation_release_ignored",
                        {"outcome": outcome})
            c.execute("COMMIT")
            return ok

    def release_abandoned(self, identity: str, run_id: str, reason: str) -> bool:
        """Remove the reservation held by ``run_id`` after its worker was established as no longer running and no
        request of that run is open (INC-019). Only that run's reservation; recorded as an event."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            cur = c.execute("DELETE FROM reservations WHERE candidate=? AND identity=? AND run_id=?",
                            (self.candidate, identity, run_id))
            ok = cur.rowcount == 1
            self._event(c, identity, run_id, "reservation_released_abandoned" if ok else "reservation_release_ignored",
                        {"reason": reason})
            c.execute("COMMIT")
            return ok

    def reservation(self, identity: str) -> dict[str, Any] | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM reservations WHERE candidate=? AND identity=?",
                            (self.candidate, identity)).fetchone()
        if row is None:
            return None
        r = Reservation(identity, row["run_id"], row["token"], row["acquired_at"], row["expires_at"]).public()
        r["active"] = row["expires_at"] > self.clock()
        return r

    def try_queue(self, identity: str, *, run_id: str, package_dir: Path, resume_version: str,
                  cover_letter_version: str, availability: dict[str, Any] | None,
                  reservation: Reservation | None = None, profile_version: str | None = None,
                  posting_text_sha256: str | None = None) -> tuple[str, dict[str, Any] | None]:
        """Atomically register a written package. Returns ("queued", entry), ("duplicate", existing entry),
        or ("reservation_lost", current reservation) when a reservation is required and no longer ours."""
        manifest = Path(package_dir) / "manifest.json"
        sha = file_sha256(manifest)  # raises if the package is missing: never register a package that is not there
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone():
                self._event(c, identity, run_id, "duplicate_queue_refused", {"package_dir": portable(package_dir, self.base_dir)})
                c.execute("COMMIT")
                return "duplicate", self.queue_entry(identity)
            if reservation is not None:
                row = c.execute("SELECT run_id, token, expires_at FROM reservations WHERE candidate=? AND identity=?",
                                (self.candidate, identity)).fetchone()
                if row is None or row["token"] != reservation.token or row["expires_at"] <= self.clock():
                    self._event(c, identity, run_id, "queue_refused_reservation_lost",
                                {"current_owner_run": row["run_id"] if row else None})
                    c.execute("COMMIT")
                    return "reservation_lost", self.reservation(identity)
                c.execute("DELETE FROM reservations WHERE candidate=? AND identity=? AND token=?",
                          (self.candidate, identity, reservation.token))
            self._ensure_job(c, identity)
            c.execute("""INSERT INTO queue(candidate, identity, run_id, package_dir, manifest_sha256, resume_version,
                         cover_letter_version, queued_at, availability, profile_version, posting_text_sha256)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (self.candidate, identity, run_id, portable(package_dir, self.base_dir), sha, resume_version, cover_letter_version,
                       now(), json.dumps(availability) if availability else None, profile_version, posting_text_sha256))
            closed = (availability or {}).get("result") == "closed"
            state = "held_unavailable" if closed else "awaiting_review"
            why = (f"posting closed when checked; reviewed documents kept ({resume_version}, {cover_letter_version})"
                   if closed else f"package queued for human review ({resume_version}, {cover_letter_version})"
                   + ("; posting availability not confirmed" if (availability or {}).get("result") == "unverified"
                      else ""))
            c.execute("UPDATE jobs SET state=?, state_reason=?, state_at=?, state_run_id=? "
                      "WHERE candidate=? AND identity=?", (state, why, now(), run_id, self.candidate, identity))
            self._event(c, identity, run_id, "awaiting_review", {"package_dir": portable(package_dir, self.base_dir), "manifest_sha256": sha})
            if availability:
                self._event(c, identity, run_id, "availability_check", _availability_detail(availability, "at saving"))
            c.execute("COMMIT")
        return "queued", self.queue_entry(identity)

    # --- clarifications (at most one per candidate and posting) ---------------------------------

    def clarification(self, identity: str) -> dict[str, Any] | None:
        """The question recorded for this candidate and posting, plus the candidate's answer once given."""
        with self._conn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT * FROM job_events WHERE candidate=? AND identity=? AND kind IN "
                "('clarification_requested', 'clarification_answered') ORDER BY id", (self.candidate, identity))]
        if not rows:
            return None
        asked = next((r for r in rows if r["kind"] == "clarification_requested"), None)
        answered = next((r for r in reversed(rows) if r["kind"] == "clarification_answered"), None)
        q = json.loads(asked["detail"] or "{}") if asked else {}
        a = json.loads(answered["detail"] or "{}") if answered else {}
        return {"question": q.get("reason") or a.get("question"), "asked_at": asked["at"] if asked else None,
                "asked_in_run": asked["run_id"] if asked else None, "blocking_requirement": q.get("blocking_requirement"),
                "answer": a.get("answer"), "answered_at": answered["at"] if answered else None}

    def record_answer(self, identity: str, answer: str) -> bool:
        """The candidate's own answer (a human action). The Scout sees it on the next search; it is not evidence."""
        current = self.clarification(identity)
        if current is None or not answer.strip():
            return False
        return self.set_state(identity, "clarification_answered", "answered by the candidate", None,
                              {"question": current["question"], "answer": answer.strip()}, human=True)

    # --- lookups ---------------------------------------------------------------------------

    def job(self, identity: str) -> dict[str, Any] | None:
        with self._conn() as c:
            row = c.execute("SELECT * FROM jobs WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
        return dict(row) if row else None

    def history(self, identity: str, limit: int = 20) -> dict[str, Any]:
        job = self.job(identity)
        with self._conn() as c:
            events = [{"at": r["at"], "run_id": r["run_id"], "kind": r["kind"], **json.loads(r["detail"] or "{}")}
                      for r in c.execute("SELECT * FROM job_events WHERE candidate=? AND identity=? ORDER BY id DESC LIMIT ?",
                                         (self.candidate, identity, limit))]
        return {"identity": identity, "known": job is not None,
                "state": job["state"] if job else None, "state_reason": job["state_reason"] if job else None,
                "suppresses_new_package": bool(job and job["state"] in SUPPRESSING),
                "first_seen_at": job["first_seen_at"] if job else None,
                "events_newest_first": events, "queue_entry": self.queue_entry(identity),
                "reservation": self.reservation(identity),
                "clarification": self.clarification(identity)}

    # --- reuse, new versions, purge, and the spending record ---------------------------------------

    def queued_packages(self) -> list[dict[str, Any]]:
        """This candidate's active packages (newest first), with the job's title, employer, and state."""
        with self._conn() as c:
            ids = [r["identity"] for r in c.execute(
                "SELECT identity FROM queue WHERE candidate=? ORDER BY queued_at DESC", (self.candidate,))]
        out = []
        for identity in ids:
            entry = self.queue_entry(identity)
            job = self.job(identity) or {}
            title, employer = job.get("title"), job.get("employer")
            if not (title and employer) and entry.get("package_usable"):
                # older pool searches did not record listing metadata for the job row; the package's own verified
                # manifest names the posting it was prepared for
                posting = json.loads((Path(entry["package_path"]) / "manifest.json").read_text(encoding="utf-8")
                                     ).get("posting") or {}
                title, employer = title or posting.get("title"), employer or posting.get("employer")
            out.append({**entry, "title": title, "employer": employer, "state": job.get("state"),
                        "state_reason": job.get("state_reason"),
                        "availability_latest": self.latest_availability(identity)})
        return out

    def supersede(self, identity: str, run_id: str, reason: str) -> bool:
        """Keep an older package (files stay on disk; row moves to ``superseded_packages``) and free the slot for
        a new version. Only the named run's entry is moved."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT * FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
            if row is None or row["run_id"] != run_id:
                c.execute("COMMIT")
                return False
            c.execute("""INSERT INTO superseded_packages(candidate, identity, run_id, package_dir, manifest_sha256,
                         resume_version, cover_letter_version, queued_at, profile_version, posting_text_sha256,
                         superseded_at, reason, availability) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (self.candidate, identity, row["run_id"], row["package_dir"], row["manifest_sha256"],
                       row["resume_version"], row["cover_letter_version"], row["queued_at"], row["profile_version"],
                       row["posting_text_sha256"], now(), reason, row["availability"]))
            c.execute("DELETE FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity))
            c.execute("UPDATE jobs SET state='superseded', state_reason=?, state_at=?, state_run_id=? "
                      "WHERE candidate=? AND identity=? AND state NOT IN ('approved', 'applied_confirmed')",
                      (reason, now(), run_id, self.candidate, identity))
            self._event(c, identity, run_id, "package_superseded", {"reason": reason, "package_dir": row["package_dir"]})
            c.execute("COMMIT")
            return True

    def restore_superseded(self, identity: str, run_id: str, reason: str) -> bool:
        """Undo one ``supersede`` when its replacement did not produce a package: the earlier package becomes the
        current one again (same files, same manifest hash). Refused when another package already holds the slot."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone():
                c.execute("COMMIT")
                return False
            row = c.execute("SELECT * FROM superseded_packages WHERE candidate=? AND identity=? AND run_id=? "
                            "ORDER BY id DESC LIMIT 1", (self.candidate, identity, run_id)).fetchone()
            if row is None:
                c.execute("COMMIT")
                return False
            c.execute("""INSERT INTO queue(candidate, identity, run_id, package_dir, manifest_sha256, resume_version,
                         cover_letter_version, queued_at, availability, profile_version, posting_text_sha256)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                      (self.candidate, identity, row["run_id"], row["package_dir"], row["manifest_sha256"],
                       row["resume_version"], row["cover_letter_version"], row["queued_at"], row["availability"],
                       row["profile_version"], row["posting_text_sha256"]))
            c.execute("DELETE FROM superseded_packages WHERE id=?", (row["id"],))
            c.execute("UPDATE jobs SET state='awaiting_review', state_reason=?, state_at=?, state_run_id=? "
                      "WHERE candidate=? AND identity=? AND state NOT IN ('approved', 'applied_confirmed')",
                      (reason, now(), run_id, self.candidate, identity))
            self._event(c, identity, run_id, "package_restored", {"reason": reason})
            c.execute("COMMIT")
            return True

    def superseded(self, identity: str) -> list[dict[str, Any]]:
        with self._conn() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM superseded_packages WHERE candidate=? AND identity=? "
                                               "ORDER BY id DESC", (self.candidate, identity))]
        for r in rows:
            pkg = Path(r["package_dir"])
            r["package_path"] = str(pkg if pkg.is_absolute() else self.base_dir / pkg)
        return rows

    def purge(self, identity: str, run_id: str, manifest_sha256: str) -> tuple[str, dict[str, Any] | None]:
        """Remove one run's active reuse entry so the job can be generated again.

        Returns ("purged", removed entry); ("stale", current entry) when the entry is not the one the caller saw
        (for example, a stale browser tab after a newer version was made); or ("active", reservation) while a
        preparation is running. Job events, human states (approved, applied_confirmed), other candidates' rows,
        and the spending record are never touched. The caller deletes that run's files afterwards."""
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            res = c.execute("SELECT * FROM reservations WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
            if res is not None and res["expires_at"] > self.clock():
                c.execute("COMMIT")
                return "active", self.reservation(identity)
            row = c.execute("SELECT * FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity)).fetchone()
            if row is None or row["run_id"] != run_id or row["manifest_sha256"] != manifest_sha256:
                c.execute("COMMIT")
                return "stale", self.queue_entry(identity)
            entry = dict(row)
            c.execute("DELETE FROM queue WHERE candidate=? AND identity=?", (self.candidate, identity))
            c.execute("UPDATE jobs SET state='purged', state_reason=?, state_at=?, state_run_id=? "
                      "WHERE candidate=? AND identity=? AND state NOT IN ('approved', 'applied_confirmed')",
                      (f"run {run_id} purged by the workspace owner; it may be generated again", now(), run_id,
                       self.candidate, identity))
            self._event(c, identity, run_id, "purged", {"package_dir": entry["package_dir"],
                                                        "manifest_sha256": manifest_sha256})
            c.execute("COMMIT")
            return "purged", entry

    def record_spend(self, run_id: str, phase: str, mode: str, known_usd: float, uncertain_usd: float,
                     requests: int) -> None:
        """Append-only spending record. Purging a run never deletes or refunds these rows."""
        with self._conn() as c:
            c.execute("INSERT INTO spend(candidate, run_id, phase, mode, known_usd, uncertain_usd, requests, at) "
                      "VALUES (?,?,?,?,?,?,?,?)",
                      (self.candidate, run_id, phase, mode, known_usd, uncertain_usd, requests, now()))

    def spend_summary(self) -> dict[str, Any]:
        with self._conn() as c:
            r = c.execute("SELECT COUNT(*) n, COALESCE(SUM(known_usd),0) k, COALESCE(SUM(uncertain_usd),0) u, "
                          "COALESCE(SUM(requests),0) q FROM spend WHERE candidate=?", (self.candidate,)).fetchone()
        return {"entries": r["n"], "known_usd": round(r["k"], 6), "uncertain_usd": round(r["u"], 6), "requests": r["q"]}
