"""One signed-in account's durable workspace: profiles, job history, runs, documents, and dismissals.

Layout (``<data root>`` is ``$AIAPPLY_DATA_ROOT`` or ``runs/app``; both are outside Git)::

    <data root>/app.sqlite3                          accounts, sessions, settings, spending ledger
    <data root>/accounts/<account_id>/workspace.sqlite3
        profiles, profile_versions, runs, dismissals, clarifications (aiapply/memory.py),
        and the job-history tables of aiapply/history.py (candidate column = profile ID)
    <data root>/accounts/<account_id>/runs/<profile_id>/<search run>/...   traces, briefs, packages

Account isolation is structural: an ``AccountSpace`` is built only from an ``Account`` returned by
``AppStore.authorize`` and can open only its own directory and database. Two accounts that pick the
same synthetic profile have separate copies (same profile ID, different databases and directories).

**Profiles.** Each has a stable internal ``profile_id`` (synthetic ones keep their candidate IDs,
e.g. ``dana-whitcombe``; uploads get ``prof-…``) and a visible name that is unique within the account
(case and surrounding whitespace ignored). Renaming keeps the ID, so history and memory follow.
Every distinct content is a kept ``profile_versions`` row, keyed by the evidence version hash
(``pv-…``), so historical runs can always reload the inputs they used. Identical content is detected
by that hash, never by file name.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.accounts import Account, AppStore, _Closing
from aiapply.candidates import Candidate, list_candidates, validate_upload
from aiapply.evidence import REPO_ROOT, CandidateProfile, parse_profile
from aiapply.history import HistoryStore

SCHEMA = """
CREATE TABLE IF NOT EXISTS profiles (
  profile_id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE, kind TEXT NOT NULL,
  role_focus TEXT, current_version TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profile_versions (
  profile_id TEXT NOT NULL, version TEXT NOT NULL, content_sha256 TEXT NOT NULL, text TEXT NOT NULL, filename TEXT,
  created_at TEXT NOT NULL, note TEXT, PRIMARY KEY (profile_id, content_sha256)
);
CREATE TABLE IF NOT EXISTS comparison_feedback (
  id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id TEXT NOT NULL, run_id TEXT NOT NULL, verdict TEXT NOT NULL,
  preferred TEXT NOT NULL, explanation TEXT, saw_judge INTEGER NOT NULL, judge_preferred TEXT, comparison_status TEXT,
  username TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS removed_builtins (
  profile_id TEXT PRIMARY KEY, removed_at TEXT NOT NULL, removed_by TEXT
);
CREATE TABLE IF NOT EXISTS upload_sources (
  profile_id TEXT NOT NULL, version TEXT NOT NULL, content_sha256 TEXT NOT NULL, original_text TEXT NOT NULL,
  original_sha256 TEXT NOT NULL, filename TEXT, ingest_json TEXT, created_at TEXT NOT NULL,
  PRIMARY KEY (profile_id, content_sha256, original_sha256)
);
CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, kind TEXT NOT NULL, posting_id TEXT, title TEXT, employer TEXT,
  status TEXT NOT NULL, detail TEXT, started_at TEXT NOT NULL, finished_at TEXT, dir TEXT, search_run_id TEXT,
  journey_id TEXT, mode TEXT, profile_version TEXT
);
CREATE TABLE IF NOT EXISTS assessment_corrections (
  id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id TEXT NOT NULL, posting_id TEXT NOT NULL, kind TEXT NOT NULL,
  requirement TEXT, required INTEGER, status TEXT, evidence_refs TEXT, disposition TEXT, note TEXT NOT NULL,
  source TEXT NOT NULL, created_at TEXT NOT NULL, category TEXT
);
CREATE TABLE IF NOT EXISTS review_flags (
  id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id TEXT NOT NULL, posting_id TEXT NOT NULL, requirement TEXT NOT NULL,
  note TEXT NOT NULL, source TEXT NOT NULL, created_at TEXT NOT NULL, resolved_at TEXT
);
CREATE TABLE IF NOT EXISTS dismissals (
  profile_id TEXT NOT NULL, posting_id TEXT NOT NULL, search_run_id TEXT, title TEXT, employer TEXT,
  dismissed_at TEXT NOT NULL, restored_at TEXT, PRIMARY KEY (profile_id, posting_id)
);
CREATE TABLE IF NOT EXISTS discovery_locks (
  profile_id TEXT PRIMARY KEY, token TEXT NOT NULL, kind TEXT, started_at TEXT NOT NULL, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_requests (
  request_id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, kind TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS profile_resets (
  id INTEGER PRIMARY KEY AUTOINCREMENT, profile_id TEXT NOT NULL, request_id TEXT UNIQUE, at TEXT NOT NULL,
  by TEXT, removed TEXT NOT NULL, closed_journeys TEXT NOT NULL
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def content_sha(text: str) -> str:
    """Identity of the whole uploaded content (contact block included), independent of the file name."""
    import hashlib
    lines = text.replace(chr(13) + chr(10), chr(10)).replace(chr(13), chr(10)).strip().split(chr(10))
    norm = chr(10).join(line.rstrip() for line in lines)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def name_key(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip()).casefold()


@dataclass
class UploadCheck:
    status: str  # invalid | needs_more_information | identical | new
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    profile_id: str | None = None  # identical: the existing profile holding this exact content
    version: str | None = None
    text: str | None = None
    suggested_name: str | None = None
    profile: CandidateProfile | None = None
    original: str | None = None  # the uploaded file's text, kept beside the version
    ingest: dict | None = None
    category: str = ""


def _without_converter_version(text: str) -> str:
    """Evidence text without its ``converted_by`` line: two conversions of the same file by different converter
    versions are the same profile when everything else is identical."""
    return re.sub(r"(?m)^converted_by: .*$", "", text or "")


class AccountSpace:
    def __init__(self, app: AppStore, account: Account) -> None:
        if not re.fullmatch(r"acct-[0-9a-f]{12}", account.account_id):
            raise PermissionError("invalid account id")
        self.app, self.account = app, account
        self.root = app.root / "accounts" / account.account_id
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = str(self.root / "workspace.sqlite3")
        with self.conn() as c:
            for stmt in [s for s in SCHEMA.split(";") if s.strip()]:
                c.execute(stmt)
            if "category" not in {r[1] for r in c.execute("PRAGMA table_info(assessment_corrections)")}:
                c.execute("ALTER TABLE assessment_corrections ADD COLUMN category TEXT")  # older rows: NULL
        from aiapply.memory import ensure_schema
        ensure_schema(self)
        self._provision_synthetic()

    def conn(self):
        c = sqlite3.connect(self.db_path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        return _Closing(c)

    @property
    def runs_root(self) -> Path:
        return self.root / "runs"

    def store(self, profile_id: str) -> HistoryStore:
        self._require_profile(profile_id)
        return HistoryStore(self.db_path, candidate=profile_id, base_dir=self.root)

    def contains(self, path: Path | str) -> bool:
        """True only for paths inside this account's own directory (artifact access check)."""
        p, root = Path(path).resolve(), self.root.resolve()
        return p == root or root in p.parents

    # --- profiles ----------------------------------------------------------------------------------

    def _removed_builtins(self) -> set[str]:
        with self.conn() as c:
            return {r[0] for r in c.execute("SELECT profile_id FROM removed_builtins")}

    def _provision_synthetic(self, only: str | None = None) -> None:
        """Add the bundled demonstration profiles to this account. A built-in profile the user deleted stays deleted
        (``removed_builtins``) until it is restored explicitly (``only``)."""
        removed = self._removed_builtins()
        for cand in list_candidates():
            if (only is not None and cand.candidate_id != only) or (only is None and cand.candidate_id in removed):
                continue
            text = (REPO_ROOT / cand.source).read_text(encoding="utf-8")
            with self.conn() as c:
                row = c.execute("SELECT * FROM profiles WHERE profile_id=?", (cand.candidate_id,)).fetchone()
                if row is None:
                    key = name_key(cand.name)
                    if c.execute("SELECT 1 FROM profiles WHERE name_key=?", (key,)).fetchone():
                        key = name_key(f"{cand.name} (synthetic)")
                    c.execute("INSERT INTO profiles VALUES (?,?,?,?,?,?,?,?)",
                              (cand.candidate_id, cand.name if key == name_key(cand.name) else f"{cand.name} (synthetic)",
                               key, "synthetic", cand.role_focus, cand.profile.version, _now(), _now()))
                if c.execute("SELECT 1 FROM profile_versions WHERE profile_id=? AND content_sha256=?",
                             (cand.candidate_id, content_sha(text))).fetchone() is None:
                    c.execute("INSERT INTO profile_versions VALUES (?,?,?,?,?,?,?)",
                              (cand.candidate_id, cand.profile.version, content_sha(text), text, cand.source, _now(),
                               "synthetic profile"))
                    c.execute("UPDATE profiles SET current_version=?, updated_at=? WHERE profile_id=?",
                              (cand.profile.version, _now(), cand.candidate_id))

    def profiles(self) -> list[dict[str, Any]]:
        """Every profile, the canonical Samwise demo first (by its bundled ID and kind, never by name), then the
        existing order."""
        with self.conn() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM profiles ORDER BY kind DESC, created_at, name")]
        first = [r for r in rows if r["profile_id"] == self.BUILTIN_DEMO and r["kind"] == "synthetic"]
        return first + [r for r in rows if r not in first]

    def profile_row(self, profile_id: str) -> dict[str, Any] | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM profiles WHERE profile_id=?", (profile_id,)).fetchone()
        return dict(r) if r else None

    def _require_profile(self, profile_id: str) -> dict[str, Any]:
        row = self.profile_row(profile_id)
        if row is None:
            raise PermissionError("that profile is not in this account")
        return row

    def versions(self, profile_id: str) -> list[dict[str, Any]]:
        self._require_profile(profile_id)
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT profile_id, version, filename, created_at, note FROM "
                                               "profile_versions WHERE profile_id=? ORDER BY created_at, rowid", (profile_id,))]

    def version_text(self, profile_id: str, version: str) -> str:
        with self.conn() as c:
            r = c.execute("SELECT text FROM profile_versions WHERE profile_id=? AND version=? ORDER BY created_at DESC, rowid DESC",
                          (profile_id, version)).fetchone()
        if r is None:
            raise KeyError(f"profile version {version} is not saved for this profile")
        return r["text"]

    def candidate(self, profile_id: str, version: str | None = None) -> Candidate:
        row = self._require_profile(profile_id)
        version = version or row["current_version"]
        profile = parse_profile(self.version_text(profile_id, version))
        return Candidate(profile_id, row["name"], row["role_focus"] or "Uploaded profile", profile,
                         uploaded=row["kind"] == "uploaded", source=row["kind"])

    def check_upload(self, filename: str, data: bytes, confirmed: bool = False) -> UploadCheck:
        res = validate_upload(filename, data, confirmed=confirmed)
        if not res.ok and res.category == "needs_confirmation":
            # mixed signals: shown with its extraction preview; saved only after "This is my candidate résumé"
            return UploadCheck("needs_confirmation", res.errors, res.warnings, None, None, res.canonical_text,
                               original=res.original_text, ingest=res.ingest, category=res.category)
        if not res.ok:
            return UploadCheck("needs_more_information" if res.category == "needs_more_information" else "invalid",
                               res.errors, res.warnings, category=res.category)
        text = res.canonical_text  # the evidence text (equals the upload for a file already in AI Apply's format)
        version = res.candidate.profile.version
        with self.conn() as c:
            hit = c.execute("SELECT profile_id FROM profile_versions WHERE content_sha256=? ORDER BY created_at",
                            (content_sha(text),)).fetchone()
            if hit is None and res.original_text is not None:  # the very same uploaded file, converted earlier
                row = c.execute("SELECT s.profile_id, v.text FROM upload_sources s JOIN profiles p "
                                "ON p.profile_id=s.profile_id JOIN profile_versions v ON v.profile_id=s.profile_id "
                                "AND v.content_sha256=s.content_sha256 WHERE s.original_sha256=? ORDER BY s.created_at",
                                (content_sha(res.original_text),)).fetchone()
                # identical only when it still converts to the same evidence: an improved converter (INC-021) offers
                # the better conversion as new content, to update the existing profile or create one
                if row is not None and _without_converter_version(row["text"]) == _without_converter_version(text):
                    hit = row
            if hit is None:  # the same evidence converted by an earlier converter version (INC-020)
                norm = _without_converter_version(text)
                hit = next((r for r in c.execute("SELECT profile_id, text FROM profile_versions ORDER BY created_at")
                            if _without_converter_version(r["text"]) == norm), None)
        if hit:
            return UploadCheck("identical", (), res.warnings, hit["profile_id"], version, text,
                               profile=res.candidate.profile, original=res.original_text, ingest=res.ingest,
                               category=res.category)
        return UploadCheck("new", (), res.warnings, None, version, text, res.candidate.name, res.candidate.profile,
                           original=res.original_text, ingest=res.ingest, category=res.category)

    def _keep_source(self, c, profile_id: str, version: str, text: str, original: str | None, filename: str,
                     ingest: dict | None) -> None:
        """Keep the original upload beside the evidence version it produced (source-linked records)."""
        if original is None:
            return
        c.execute("INSERT OR IGNORE INTO upload_sources(profile_id, version, content_sha256, original_text, "
                  "original_sha256, filename, ingest_json, created_at) VALUES (?,?,?,?,?,?,?,?)",
                  (profile_id, version, content_sha(text), original, content_sha(original), filename,
                   json.dumps(ingest or {}, ensure_ascii=False), _now()))

    def upload_source(self, profile_id: str, version: str) -> dict[str, Any] | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM upload_sources WHERE profile_id=? AND version=? ORDER BY created_at DESC",
                          (profile_id, version)).fetchone()
        if r is None:
            return None
        out = dict(r)
        out["ingest"] = json.loads(out.pop("ingest_json") or "{}")
        return out

    def name_available(self, name: str, except_profile: str | None = None) -> str | None:
        """None if usable, else the reason."""
        key = name_key(name)
        if not key:
            return "Give the profile a name."
        if len(key) > 80:
            return "Use a name of at most 80 characters."
        with self.conn() as c:
            r = c.execute("SELECT profile_id, name FROM profiles WHERE name_key=?", (key,)).fetchone()
        if r and r["profile_id"] != except_profile:
            return f"This account already has a profile named “{r['name']}”. Choose another name or update that profile."
        return None

    def create_profile(self, name: str, text: str, filename: str, original: str | None = None,
                       ingest: dict | None = None) -> str:
        why = self.name_available(name)
        if why:
            raise ValueError(why)
        profile = parse_profile(text)
        pid = f"prof-{secrets.token_hex(6)}"
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                c.execute("INSERT INTO profiles VALUES (?,?,?,?,?,?,?,?)",
                          (pid, re.sub(r"\s+", " ", name.strip()), name_key(name), "uploaded", "Uploaded profile",
                           profile.version, _now(), _now()))
                c.execute("INSERT INTO profile_versions VALUES (?,?,?,?,?,?,?)",
                          (pid, profile.version, content_sha(text), text, filename, _now(), "uploaded"))
                self._keep_source(c, pid, profile.version, text, original, filename, ingest)
                c.execute("COMMIT")
            except sqlite3.IntegrityError:
                c.execute("ROLLBACK")
                raise ValueError("A profile with that name was just created. Choose another name.") from None
        return pid

    def update_profile(self, profile_id: str, text: str, filename: str, original: str | None = None,
                       ingest: dict | None = None) -> dict[str, Any]:
        """Add a new version and make it current; earlier versions are kept for historical runs."""
        row = self._require_profile(profile_id)
        if row["kind"] == "synthetic":
            raise PermissionError("synthetic profiles are read-only; upload your edit as a new profile")
        profile = parse_profile(text)
        old = row["current_version"]
        with self.conn() as c:
            if c.execute("SELECT 1 FROM profile_versions WHERE profile_id=? AND content_sha256=?",
                         (profile_id, content_sha(text))).fetchone() is None:
                c.execute("INSERT INTO profile_versions VALUES (?,?,?,?,?,?,?)",
                          (profile_id, profile.version, content_sha(text), text, filename, _now(), f"update of {old}"))
            self._keep_source(c, profile_id, profile.version, text, original, filename, ingest)
            c.execute("UPDATE profiles SET current_version=?, updated_at=? WHERE profile_id=?",
                      (profile.version, _now(), profile_id))
        from aiapply.memory import MemoryStore
        flagged = MemoryStore(self).flag_after_profile_update(profile_id, old, profile.version)
        return {"old_version": old, "new_version": profile.version, "memory_needing_confirmation": flagged}

    def rename_profile(self, profile_id: str, new_name: str) -> None:
        self._require_profile(profile_id)
        why = self.name_available(new_name, except_profile=profile_id)
        if why:
            raise ValueError(why)
        with self.conn() as c:
            c.execute("UPDATE profiles SET name=?, name_key=?, updated_at=? WHERE profile_id=?",
                      (re.sub(r"\s+", " ", new_name.strip()), name_key(new_name), _now(), profile_id))

    # --- runs index ---------------------------------------------------------------------------------

    def record_run(self, run_id: str, profile_id: str, kind: str, *, status: str, dir: Path | None,
                   posting_id: str | None = None, title: str | None = None, employer: str | None = None,
                   detail: str = "", search_run_id: str | None = None, journey_id: str | None = None,
                   mode: str | None = None, profile_version: str | None = None, started_at: str | None = None) -> None:
        rel = Path(dir).resolve().relative_to(self.root.resolve()).as_posix() if dir is not None else None
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (run_id, profile_id, kind, posting_id, title, employer, status, detail, started_at or _now(),
                       _now(), rel, search_run_id, journey_id, mode, profile_version))

    def runs(self, profile_id: str | None = None, *, kind: str | None = None, query: str = "",
             status: str | None = None, limit: int = 500) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM runs WHERE 1=1", []
        if profile_id:
            sql += " AND profile_id=?"; args.append(profile_id)
        if kind:
            sql += " AND kind=?"; args.append(kind)
        if status:
            sql += " AND status=?"; args.append(status)
        if query.strip():
            q = f"%{query.strip()}%"
            sql += " AND (title LIKE ? OR employer LIKE ? OR started_at LIKE ? OR status LIKE ? OR run_id LIKE ?)"
            args += [q] * 5
        sql += " ORDER BY started_at DESC, run_id DESC LIMIT ?"
        args.append(limit)
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql, args)]

    def run(self, run_id: str) -> dict[str, Any] | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return dict(r) if r else None

    def run_dir(self, run: dict[str, Any]) -> Path | None:
        if not run or not run.get("dir"):
            return None
        p = (self.root / run["dir"]).resolve()
        if not self.contains(p):
            raise PermissionError("run directory is outside this account")
        return p

    # --- review flags: unresolved mandatory qualifications found after an assessment ------------------------
    # The historical assessment is never edited; a flag is shown next to it and before preparation.

    def add_review_flag(self, profile_id: str, posting_id: str, requirement: str, note: str, source: str) -> int:
        self._require_profile(profile_id)
        with self.conn() as c:
            return c.execute("INSERT INTO review_flags(profile_id, posting_id, requirement, note, source, created_at) "
                             "VALUES (?,?,?,?,?,?)", (profile_id, posting_id, requirement, note, source, _now())).lastrowid

    def review_flags(self, profile_id: str, posting_id: str | None = None) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM review_flags WHERE profile_id=? AND resolved_at IS NULL", [profile_id]
        if posting_id:
            sql += " AND posting_id=?"
            args.append(posting_id)
        with self.conn() as c:
            return [dict(r) for r in c.execute(sql + " ORDER BY id", args)]

    # --- corrections: the current state of an assessment, recorded beside (never inside) the original ----------

    def add_correction(self, profile_id: str, posting_id: str, *, kind: str, note: str, source: str,
                       requirement: str | None = None, required: bool | None = None, status: str | None = None,
                       evidence_refs: list[str] | None = None, disposition: str | None = None,
                       category: str | None = None) -> int:
        """kind="requirement": the current status of one requirement (an omitted one is added). ``category`` may
        record it as required, preferred, or a job duty (not a prior qualification); only required items gate.
        kind="disposition": the job's current disposition (recommended | needs_answer | skipped | held)."""
        self._require_profile(profile_id)
        if kind not in ("requirement", "disposition"):
            raise ValueError("kind must be requirement or disposition")
        if kind == "disposition" and disposition not in ("recommended", "needs_answer", "skipped", "held"):
            raise ValueError("disposition must be recommended, needs_answer, skipped, or held")
        if category is not None:
            if kind != "requirement" or category not in ("required", "preferred", "duty"):
                raise ValueError("category must be required, preferred, or duty (requirement corrections only)")
            required = category == "required"
        with self.conn() as c:
            return c.execute("INSERT INTO assessment_corrections(profile_id, posting_id, kind, requirement, required, "
                             "status, evidence_refs, disposition, note, source, created_at, category) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             (profile_id, posting_id, kind, requirement, None if required is None else int(required),
                              status, json.dumps(evidence_refs or []), disposition, note, source, _now(),
                              category)).lastrowid

    def corrections(self, profile_id: str, posting_id: str | None = None) -> list[dict[str, Any]]:
        sql, args = "SELECT * FROM assessment_corrections WHERE profile_id=?", [profile_id]
        if posting_id:
            sql += " AND posting_id=?"
            args.append(posting_id)
        with self.conn() as c:
            rows = [dict(r) for r in c.execute(sql + " ORDER BY id", args)]
        for r in rows:
            r["evidence_refs"] = json.loads(r["evidence_refs"] or "[]")
        return rows

    # --- dismissals (Trash) ---------------------------------------------------------------------------

    def dismiss(self, profile_id: str, posting_id: str, search_run_id: str | None, title: str, employer: str) -> None:
        self._require_profile(profile_id)
        self.store(profile_id)  # job history tables exist
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO dismissals VALUES (?,?,?,?,?,?,NULL)",
                      (profile_id, posting_id, search_run_id, title, employer, _now()))
            c.execute("INSERT INTO job_events(candidate, identity, at, run_id, kind, detail) VALUES (?,?,?,?,?,?)",
                      (profile_id, posting_id, _now(), search_run_id, "dismissed",
                       json.dumps({"title": title, "employer": employer})))

    def restore(self, profile_id: str, posting_id: str) -> None:
        """Back from Dismissed with the same identity and history (no copy, no model call). The job lands wherever
        its current state puts it (a match, a question, on hold), never automatically among the matches."""
        self.store(profile_id)
        with self.conn() as c:
            row = c.execute("SELECT * FROM dismissals WHERE profile_id=? AND posting_id=? AND restored_at IS NULL",
                            (profile_id, posting_id)).fetchone()
            if row is None:
                return
            c.execute("UPDATE dismissals SET restored_at=? WHERE profile_id=? AND posting_id=?",
                      (_now(), profile_id, posting_id))
            c.execute("INSERT INTO job_events(candidate, identity, at, run_id, kind, detail) VALUES (?,?,?,?,?,?)",
                      (profile_id, posting_id, _now(), None, "restored",
                       json.dumps({"title": row["title"], "employer": row["employer"]})))

    def job_activity(self, profile_id: str, limit: int = 100) -> list[dict[str, Any]]:
        """The user's own actions on this profile's jobs (dismissed, restored, prepared, approved, applied), newest
        first, with the job's title where known."""
        self.store(profile_id)
        with self.conn() as c:
            rows = [dict(r) for r in c.execute(
                "SELECT e.*, j.title AS job_title, j.employer AS job_employer FROM job_events e LEFT JOIN jobs j "
                "ON j.candidate=e.candidate AND j.identity=e.identity WHERE e.candidate=? AND e.kind IN "
                "('dismissed','restored','awaiting_review','approved','applied_confirmed') ORDER BY e.id DESC LIMIT ?",
                (profile_id, limit))]
        for r in rows:
            d = json.loads(r.get("detail") or "{}") if (r.get("detail") or "").startswith("{") else {}
            r["title"] = r.get("job_title") or d.get("title") or "A job"
            r["employer"] = r.get("job_employer") or d.get("employer") or ""
        return rows

    # --- resetting one profile's activity (demonstrations) ----------------------------------------------------------
    # Removed: everything the candidate UI shows as activity for this profile. Kept: the profile and its versions,
    # other profiles, account settings, and every financial record (the ledger in the app database, and the
    # per-profile ``spend`` mirror here). A ``profile_resets`` row records what was removed and which discovery
    # sessions were closed; ledger rows keep their run IDs as audit references to runs that no longer exist.

    RESET_TABLES = (  # (table, column naming the profile)
        ("runs", "profile_id"), ("assessment_corrections", "profile_id"), ("review_flags", "profile_id"),
        ("dismissals", "profile_id"), ("comparison_feedback", "profile_id"), ("discovery_locks", "profile_id"),
        ("jobs", "candidate"), ("job_events", "candidate"), ("queue", "candidate"), ("superseded_packages", "candidate"),
        ("reservations", "candidate"), ("question_links", "profile_id"))

    def reset_plan(self, profile_id: str) -> dict[str, Any]:
        """What a reset would remove (no change)."""
        self._require_profile(profile_id)
        self.store(profile_id)
        with self.conn() as c:
            counts = {t: c.execute(f"SELECT COUNT(*) FROM {t} WHERE {col}=?", (profile_id,)).fetchone()[0]
                      for t, col in self.RESET_TABLES}
            counts["clarifications"] = c.execute("SELECT COUNT(*) FROM clarifications WHERE profile_id=?",
                                                 (profile_id,)).fetchone()[0]
        folder = self.runs_root / profile_id
        files = sum(1 for p in folder.rglob("*") if p.is_file()) if folder.exists() else 0
        return {"profile_id": profile_id, "rows": counts, "files": files}

    # Scoped cleanup (2026-11-30). One mechanism for every clearing control: "history" removes runs, their files,
    # assessments, job states, dismissals, applications and reuse records; "memory" removes questions, answers and
    # their links; "all" is both (the full demonstration reset). The profile, other profiles, settings and every
    # financial record are always kept.
    HISTORY_TABLES = ("runs", "assessment_corrections", "review_flags", "dismissals", "comparison_feedback", "jobs",
                      "job_events", "queue", "superseded_packages", "reservations")

    BUILTIN_DEMO = "samwise-gamgee"  # the restorable demonstration profile (its bundled identity, not its name)

    def delete_profile(self, profile_id: str, *, request_id: str, by: str, closed_journeys: list[str]) -> dict[str, Any]:
        """Permanently remove one candidate from this account: everything a full reset removes (runs and files,
        jobs, questions and answers, applications, caches) and then the profile, its versions and its uploaded
        sources. Spending records (the app ledger, ``spend``) and the reset audit are kept; no other profile is
        touched. A built-in profile is recorded as removed so it is not provisioned again."""
        row = self._require_profile(profile_id)
        purged = self.purge(profile_id, "all", request_id=request_id, by=by, closed_journeys=closed_journeys)
        removed: dict[str, Any] = {"activity": purged.get("removed") or purged}
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                for t in ("upload_sources", "profile_versions", "discovery_requests", "prep_tasks", "discovery_locks",
                          "profiles"):
                    if c.execute("SELECT 1 FROM sqlite_master WHERE name=?", (t,)).fetchone():
                        removed[t] = c.execute(f"DELETE FROM {t} WHERE profile_id=?", (profile_id,)).rowcount
                if row["kind"] == "synthetic":
                    c.execute("INSERT OR REPLACE INTO removed_builtins VALUES (?,?,?)", (profile_id, _now(), by))
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return {"status": "deleted", "profile_id": profile_id, "name": row["name"], "removed": removed}

    def reset_builtin_content(self, profile_id: str) -> bool:
        """Return a bundled demo profile to its original bundled content (current version, name); versions the user
        added are removed with their uploaded sources. True when anything changed."""
        cand = next((c for c in list_candidates() if c.candidate_id == profile_id), None)
        row = self.profile_row(profile_id)
        if cand is None or row is None or row["kind"] != "synthetic":
            return False
        text = (REPO_ROOT / cand.source).read_text(encoding="utf-8")
        sha = content_sha(text)
        changed = False
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                if c.execute("SELECT 1 FROM profile_versions WHERE profile_id=? AND content_sha256=?",
                             (profile_id, sha)).fetchone() is None:
                    c.execute("INSERT INTO profile_versions VALUES (?,?,?,?,?,?,?)",
                              (profile_id, cand.profile.version, sha, text, cand.source, _now(), "synthetic profile"))
                    changed = True
                changed |= c.execute("DELETE FROM profile_versions WHERE profile_id=? AND content_sha256!=?",
                                     (profile_id, sha)).rowcount > 0
                changed |= c.execute("DELETE FROM upload_sources WHERE profile_id=?", (profile_id,)).rowcount > 0
                key = name_key(cand.name)
                taken = c.execute("SELECT 1 FROM profiles WHERE name_key=? AND profile_id!=?",
                                  (key, profile_id)).fetchone()
                name = f"{cand.name} (synthetic)" if taken else cand.name
                if row["current_version"] != cand.profile.version or row["name"] != name:
                    c.execute("UPDATE profiles SET current_version=?, name=?, name_key=?, updated_at=? WHERE profile_id=?",
                              (cand.profile.version, name, name_key(name), _now(), profile_id))
                    changed = True
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return changed

    def restore_builtin(self, profile_id: str = BUILTIN_DEMO) -> dict[str, Any]:
        """Bring back a bundled demonstration profile (profile only: no jobs, answers or history). Identified by its
        bundled ID; an uploaded profile with the same name is never touched (the restored one gets a suffix)."""
        if profile_id not in {c.candidate_id for c in list_candidates()}:
            raise PermissionError("not a bundled demonstration profile")
        if self.profile_row(profile_id) is not None:
            return {"status": "already_available", "profile_id": profile_id}
        with self.conn() as c:
            c.execute("DELETE FROM removed_builtins WHERE profile_id=?", (profile_id,))
        self._provision_synthetic(only=profile_id)
        return {"status": "restored", "profile_id": profile_id}

    def reset_activity(self, profile_id: str, *, request_id: str, by: str,
                       closed_journeys: list[str]) -> dict[str, Any]:
        """The full reset: history and memory (see purge)."""
        return self.purge(profile_id, "all", request_id=request_id, by=by, closed_journeys=closed_journeys)

    def purge(self, profile_id: str, scope: str, *, request_id: str, by: str,
              closed_journeys: list[str]) -> dict[str, Any]:
        """Remove one profile's history, memory, or both, in one database transaction; files are moved aside first
        and deleted only after the transaction commits (moved back if it fails). A repeated request ID does nothing."""
        assert scope in ("history", "memory", "all"), scope
        import shutil
        import time as _time
        self._require_profile(profile_id)
        self.store(profile_id)
        with self.conn() as c:
            done = c.execute("SELECT * FROM profile_resets WHERE request_id=?", (request_id,)).fetchone()
        if done is not None:
            return {"status": "already_done", "reset": dict(done)}
        trash_root = self.root / ".reset-trash"
        if trash_root.exists():  # left by an earlier interrupted reset: finish deleting it
            shutil.rmtree(trash_root, ignore_errors=True)
        moved: list[tuple[Path, Path]] = []
        targets = [self.runs_root / profile_id] if scope in ("history", "all") else []
        versions = {r["version"] for r in self.versions(profile_id)}
        base_cache = self.root / "baselines"
        if scope in ("history", "all") and base_cache.exists() and versions:
            for d in base_cache.iterdir():
                m = d / "manifest.json"
                try:
                    pv = json.loads(m.read_text(encoding="utf-8")).get("inputs", {}).get("profile_version")
                except (OSError, ValueError):
                    pv = None
                if pv in versions:
                    targets.append(d)
        stamp = f"{profile_id}-{int(_time.time())}"
        for i, src in enumerate(t for t in targets if t.exists()):
            dst = trash_root / stamp / str(i)
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
            moved.append((src, dst))
        removed: dict[str, int] = {}
        try:
            with self.conn() as c:
                c.execute("BEGIN IMMEDIATE")
                try:
                    ids = [r[0] for r in c.execute("SELECT clar_id FROM clarifications WHERE profile_id=?", (profile_id,))]
                    if scope in ("memory", "all"):
                        for t in ("clarification_revisions", "memory_uses", "evidence_meta"):
                            n = 0
                            for cid in ids:
                                n += c.execute(f"DELETE FROM {t} WHERE clar_id=?", (cid,)).rowcount
                            removed[t] = n
                        removed["clarifications"] = c.execute("DELETE FROM clarifications WHERE profile_id=?",
                                                              (profile_id,)).rowcount
                        removed["question_links"] = c.execute("DELETE FROM question_links WHERE profile_id=?",
                                                              (profile_id,)).rowcount
                    if scope in ("history", "all"):
                        n = 0
                        for cid in ids:  # which runs used which answers: those runs are gone
                            n += c.execute("DELETE FROM memory_uses WHERE clar_id=?", (cid,)).rowcount
                        removed["memory_uses"] = removed.get("memory_uses", 0) + n
                        for t in self.HISTORY_TABLES:
                            col = dict(self.RESET_TABLES)[t]
                            removed[t] = c.execute(f"DELETE FROM {t} WHERE {col}=?", (profile_id,)).rowcount
                        # the profile's lock is NOT removed here: the clearing action that called purge holds it
                        # and releases it by token, so no search can start for this profile mid-way (INC-021)
                        # background preparation records of this profile (only ended ones can exist here: a running
                        # preparation holds a live reservation, which blocks clearing)
                        if c.execute("SELECT 1 FROM sqlite_master WHERE name='prep_tasks'").fetchone():
                            removed["prep_tasks"] = c.execute("DELETE FROM prep_tasks WHERE profile_id=? AND "
                                                              "status!='running'", (profile_id,)).rowcount
                    removed["scope"] = scope
                    removed["files_moved"] = len(moved)
                    c.execute("INSERT INTO profile_resets(profile_id, request_id, at, by, removed, closed_journeys) "
                              "VALUES (?,?,?,?,?,?)", (profile_id, request_id, _now(), by, json.dumps(removed),
                                                      json.dumps(closed_journeys)))
                    c.execute("COMMIT")
                except Exception:
                    c.execute("ROLLBACK")
                    raise
        except Exception:
            for src, dst in reversed(moved):  # nothing was removed: put the files back
                if dst.exists() and not src.exists():
                    dst.rename(src)
            raise
        shutil.rmtree(trash_root, ignore_errors=True)
        return {"status": "reset", "removed": removed, "closed_journeys": closed_journeys}

    def delete_runs(self, profile_id: str, run_ids: list[str], postings: list[str]) -> dict[str, Any]:
        """Delete these runs (files and rows) and the job records of ``postings`` (assessed only in these runs), in
        one transaction; files are moved aside first and restored if it fails. Spending records are kept."""
        import shutil
        import time as _time
        self.store(profile_id)
        trash = self.root / ".delete-trash" / f"{profile_id}-{int(_time.time() * 1000)}"
        moved: list[tuple[Path, Path]] = []
        for i, rid in enumerate(run_ids):
            run = self.run(rid)
            d = self.run_dir(run) if run else None
            if d is not None and d.exists() and not any(src in d.parents for src, _ in moved):
                dst = trash / str(i)
                dst.parent.mkdir(parents=True, exist_ok=True)
                d.rename(dst)
                moved.append((d, dst))
        removed: dict[str, int] = {}
        try:
            with self.conn() as c:
                c.execute("BEGIN IMMEDIATE")
                try:
                    removed["runs"] = sum(c.execute("DELETE FROM runs WHERE run_id=? AND profile_id=?",
                                                    (rid, profile_id)).rowcount for rid in run_ids)
                    removed["queue"] = sum(c.execute("DELETE FROM queue WHERE candidate=? AND run_id=?",
                                                     (profile_id, rid)).rowcount for rid in run_ids)
                    for t, col, key in (("jobs", "candidate", "identity"), ("job_events", "candidate", "identity"),
                                        ("assessment_corrections", "profile_id", "posting_id"),
                                        ("review_flags", "profile_id", "posting_id"),
                                        ("dismissals", "profile_id", "posting_id"),
                                        ("superseded_packages", "candidate", "identity")):
                        removed[t] = sum(c.execute(f"DELETE FROM {t} WHERE {col}=? AND {key}=?",
                                                   (profile_id, pid)).rowcount for pid in postings)
                    c.execute("COMMIT")
                except Exception:
                    c.execute("ROLLBACK")
                    raise
        except Exception:
            for src, dst in reversed(moved):
                if dst.exists() and not src.exists():
                    dst.rename(src)
            raise
        shutil.rmtree(trash, ignore_errors=True)
        removed["folders"] = len(moved)
        return removed

    def resets(self, profile_id: str) -> list[dict[str, Any]]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM profile_resets WHERE profile_id=? ORDER BY id DESC",
                                               (profile_id,))]

    def dismissed(self, profile_id: str) -> list[dict[str, Any]]:
        with self.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM dismissals WHERE profile_id=? AND restored_at IS NULL "
                                               "ORDER BY dismissed_at DESC", (profile_id,))]


# --- one paid discovery session at a time per profile (double clicks, reruns, two tabs) -------------------------

DISCOVERY_LOCK_TTL_S = 30 * 60


def acquire_discovery_lock(space: "AccountSpace", profile_id: str, kind: str, clock=None) -> str | None:
    """A token when no other discovery session of this profile is running (or the previous one expired), else None.
    Held in the account database, so it also holds across server restarts and browser tabs."""
    import secrets
    import time as _time
    t = (clock or _time.time)()
    token = secrets.token_hex(8)
    with space.conn() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT * FROM discovery_locks WHERE profile_id=?", (profile_id,)).fetchone()
        if row is not None and row["expires_at"] > t:
            c.execute("COMMIT")
            return None
        c.execute("INSERT OR REPLACE INTO discovery_locks VALUES (?,?,?,?,?)",
                  (profile_id, token, kind, _now(), t + DISCOVERY_LOCK_TTL_S))
        c.execute("COMMIT")
    return token


def release_discovery_lock(space: "AccountSpace", profile_id: str, token: str) -> None:
    with space.conn() as c:
        c.execute("DELETE FROM discovery_locks WHERE profile_id=? AND token=?", (profile_id, token))


def discovery_lock(space: "AccountSpace", profile_id: str) -> dict[str, Any] | None:
    import time as _time
    with space.conn() as c:
        row = c.execute("SELECT * FROM discovery_locks WHERE profile_id=?", (profile_id,)).fetchone()
    return dict(row) if row is not None and row["expires_at"] > _time.time() else None


def claim_request(space: "AccountSpace", request_id: str, profile_id: str, kind: str) -> bool:
    """False when this request ID was already used (a repeated click or rerun of the same paid action)."""
    with space.conn() as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM discovery_requests WHERE request_id=?", (request_id,)).fetchone():
            c.execute("COMMIT")
            return False
        c.execute("INSERT INTO discovery_requests VALUES (?,?,?,?)", (request_id, profile_id, kind, _now()))
        c.execute("COMMIT")
    return True


def resolve_artifact(space: AccountSpace, path: Path | str) -> Path:
    """The only way the UI opens a file for download: it must exist inside the signed-in account's directory."""
    p = Path(path).resolve()
    if not space.contains(p) or not p.is_file():
        raise PermissionError("that file is not part of this account's workspace")
    return p


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
