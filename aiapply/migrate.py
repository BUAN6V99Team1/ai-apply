"""Move the pre-account local workspace (``runs/workspace/``) into one designated owner account.

Nothing is exposed to other accounts: rows and run directories are copied into the owner's own
workspace database and directory only. Steps, all repeatable:

1. A consistent backup of the source database is taken with SQLite's online backup API
   (``<data root>/backups/legacy-history-<UTC time>.sqlite3``) and checked with ``PRAGMA integrity_check``.
2. Run directories are copied (existing files are never overwritten).
3. Job history rows are copied with ``INSERT OR IGNORE`` on their natural keys; events and spending rows
   are copied only if an identical row is not already there. Package paths are rewritten from
   ``runs/workspace/<profile>/…`` to the owner's ``runs/<profile>/…``.
4. Recorded clarification questions and answers become memory records; search and preparation traces
   are registered in the runs index.
5. The migration is recorded in ``app.sqlite3`` meta under ``legacy_migration``.

Running it again copies nothing twice. The source directory is left in place (delete it yourself
after checking the result). Legacy spending rows were SCRIPTED ($0); they are kept in the owner's
job-history ``spend`` table for the record and are not added to the paid ledger.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.evidence import REPO_ROOT

LEGACY_ROOT = REPO_ROOT / "runs" / "workspace"


def backup_sqlite(src: Path, dest_dir: Path) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"legacy-history-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.sqlite3"
    s = sqlite3.connect(str(src))
    d = sqlite3.connect(str(dest))
    try:
        s.backup(d)
        ok = d.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        d.close()
        s.close()
    if ok != "ok":
        raise RuntimeError(f"backup integrity check failed: {ok}")
    return dest


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def migrate_legacy(space: Any, legacy_root: Path = LEGACY_ROOT) -> dict[str, Any]:
    from aiapply.memory import MemoryStore

    src_db = legacy_root / "history.sqlite3"
    report: dict[str, Any] = {"owner": space.account.username, "source": str(legacy_root), "copied_files": 0,
                              "rows": {}, "memory_records": 0, "runs_indexed": 0}
    if not src_db.exists():
        report["status"] = "nothing to migrate (no legacy database)"
        return report
    backup = backup_sqlite(src_db, space.app.root / "backups")
    report["backup"] = str(backup)
    report["source_sha256"] = _sha(backup)

    profiles = {p["profile_id"] for p in space.profiles()}
    for d in sorted(p for p in legacy_root.iterdir() if p.is_dir()):
        for f in d.rglob("*"):
            if f.is_file():
                target = space.runs_root / d.name / f.relative_to(d)
                if not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(f, target)
                    report["copied_files"] += 1

    src = sqlite3.connect(str(backup))
    src.row_factory = sqlite3.Row
    space.store("dana-whitcombe")  # ensures the job-history tables exist in the account database
    old_prefix = "runs/workspace/"

    def fix(path: str | None) -> str | None:
        if path and path.startswith(old_prefix):
            return "runs/" + path[len(old_prefix):]
        if path and Path(path).is_absolute() and Path(path).resolve().is_relative_to(legacy_root.resolve()):
            return "runs/" + Path(path).resolve().relative_to(legacy_root.resolve()).as_posix()
        return path

    with space.conn() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            for table in ("jobs", "queue", "superseded_packages", "reservations", "job_events", "spend"):
                try:
                    rows = [dict(r) for r in src.execute(f"SELECT * FROM {table}")]
                except sqlite3.OperationalError:
                    continue
                n = 0
                for r in rows:
                    if table in ("queue", "superseded_packages"):
                        r["package_dir"] = fix(r["package_dir"])
                    if table == "reservations":
                        continue  # a legacy reservation belongs to a process that no longer exists
                    if table in ("job_events", "superseded_packages", "spend"):
                        r.pop("id", None)
                        where = " AND ".join(f"{k} IS ?" for k in r)
                        if c.execute(f"SELECT 1 FROM {table} WHERE {where}", tuple(r.values())).fetchone():
                            continue
                        cols = ", ".join(r)
                        c.execute(f"INSERT INTO {table}({cols}) VALUES ({', '.join('?' * len(r))})", tuple(r.values()))
                    else:
                        cols = ", ".join(r)
                        cur = c.execute(f"INSERT OR IGNORE INTO {table}({cols}) VALUES ({', '.join('?' * len(r))})",
                                        tuple(r.values()))
                        if cur.rowcount == 0:
                            continue
                    n += 1
                report["rows"][table] = n
            c.execute("COMMIT")
        except Exception:
            c.execute("ROLLBACK")
            raise

    mem = MemoryStore(space)
    for r in src.execute("SELECT * FROM job_events WHERE kind='clarification_requested' ORDER BY id"):
        if r["candidate"] not in profiles:
            continue
        detail = json.loads(r["detail"] or "{}")
        question = detail.get("reason") or ""
        job = src.execute("SELECT title, employer FROM jobs WHERE candidate=? AND identity=?",
                          (r["candidate"], r["identity"])).fetchone()
        rec, why = mem.record_question(r["candidate"], r["identity"], requirement=detail.get("blocking_requirement") or question,
                                       question=question, asked_by=detail.get("asked_by", "scout"), run_id=r["run_id"],
                                       profile_version=space.profile_row(r["candidate"])["current_version"],
                                       title=job["title"] if job else "", employer=job["employer"] if job else "")
        if rec is None:
            continue
        report["memory_records"] += 1
        ans = src.execute("SELECT detail FROM job_events WHERE candidate=? AND identity=? AND kind='clarification_answered' "
                          "ORDER BY id DESC LIMIT 1", (r["candidate"], r["identity"])).fetchone()
        if ans:
            a = json.loads(ans["detail"] or "{}").get("answer")
            if a:
                # the legacy answer applied to that job only; the limit is kept as written text
                mem.answer(rec["clar_id"], r["candidate"], a,
                           restriction=f"Saved as applying only to {job['title'] if job else r['identity']}.")
    src.close()

    known = {x["run_id"] for x in space.runs()}
    for trace in sorted(space.runs_root.glob("*/*/trace.json")) + sorted(space.runs_root.glob("*/*/prep-*/trace.json")):
        t = json.loads(trace.read_text(encoding="utf-8"))
        rid = t.get("workflow_run_id")
        if not rid or rid in known or t.get("candidate_id") not in profiles:
            continue
        posting = (t.get("outcome") or {}).get("posting_id")
        title = employer = None
        if posting:
            snap = next((e.get("brief") for e in t["timeline"] if e.get("kind") == "handoff"), None) or {}
            title, employer = snap.get("title"), snap.get("employer")
        space.record_run(rid, t["candidate_id"], "search" if t["phase"] == "discovery" else "preparation",
                         status=(t.get("outcome") or {}).get("status", "unknown"), dir=trace.parent, posting_id=posting,
                         title=title, employer=employer, detail="migrated from the pre-account local workspace",
                         search_run_id=t.get("search_run_id"), mode="scripted" if "SCRIPTED" in t.get("mode", "") else "live",
                         profile_version=t.get("profile_version"), started_at=t.get("started_at"))
        report["runs_indexed"] += 1
    report["status"] = "migrated"
    history = space.app.meta("legacy_migration") or []
    history.append({**report, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "account_id": space.account.account_id})
    space.app.set_meta("legacy_migration", history)
    return report
