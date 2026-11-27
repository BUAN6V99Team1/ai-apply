"""Clarification memory: the candidate's answers to agent questions, per account and profile.

A record holds: account (the database it lives in), profile, job (posting identity, title, employer),
the requirement it concerns, the question, who asked (Scout or Preparer) and in which run, when, the
profile version at the time, the answer, its scope, and its status.

Rules enforced here (not in prompts):

* **At most two distinct questions per profile and job**, across Scout and Preparer combined. A
  question that repeats an active one (same wording or same requirement) is refused and the existing
  record is returned instead. Deleted records do not count.
* An unanswered (``pending``) question pauses only that job.
* Answers are **candidate-provided assertions**, never profile evidence: the agents see them labelled
  that way, and they cannot be cited as evidence references.
* ``skipped`` and ``pending`` never become facts: the model is told only that no answer exists.
* **Scope.** ``job`` (default): applies to that posting only. ``profile``: the candidate said it is a
  general fact (for example, holding a certification), so it may inform other jobs for this profile.
  A job-specific preference therefore never becomes a universal fact unless the candidate chose so.
* **Edits and deletion** change what future runs receive. Historical traces keep the exact memory
  observation they were given (it is part of the trace), and ``clarification_revisions`` records every
  change. ``memory_uses`` records each time a record was supplied to a model (run, agent, event).
* **Profile updates.** When a profile gets a new version, answers recorded under an older version whose
  requirement words appear in added or changed evidence records are marked ``needs_confirmation``.
  Until the candidate confirms, the model is told an answer exists but awaits confirmation.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timezone
from typing import Any

MAX_QUESTIONS_PER_JOB = 2
SCOPES = ("job", "profile")
ASSERTION_LABEL = "candidate-provided assertion (not profile evidence; never cite it as an evidence reference)"
_STOP = {"with", "have", "from", "that", "this", "your", "year", "years", "experience", "required", "preferred",
         "must", "will", "able", "work", "role", "least", "minimum", "plus", "knowledge", "strong"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS clarifications (
  clar_id TEXT PRIMARY KEY, profile_id TEXT NOT NULL, posting_id TEXT NOT NULL, posting_title TEXT, posting_employer TEXT,
  requirement TEXT NOT NULL, question TEXT NOT NULL, asked_by TEXT NOT NULL, asked_in_run TEXT, asked_at TEXT NOT NULL,
  profile_version TEXT NOT NULL, status TEXT NOT NULL, answer TEXT, scope TEXT NOT NULL DEFAULT 'job',
  answered_at TEXT, updated_at TEXT NOT NULL, needs_confirmation INTEGER NOT NULL DEFAULT 0, confirmation_note TEXT
);
CREATE TABLE IF NOT EXISTS clarification_revisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, clar_id TEXT NOT NULL, at TEXT NOT NULL, action TEXT NOT NULL,
  before TEXT, after TEXT
);
CREATE TABLE IF NOT EXISTS memory_uses (
  id INTEGER PRIMARY KEY AUTOINCREMENT, clar_id TEXT NOT NULL, run_id TEXT, agent TEXT, event_seq INTEGER,
  used_at TEXT NOT NULL, supplied TEXT
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").casefold()).strip()


def keywords(text: str) -> set[str]:
    return {w for w in _norm(text).split() if len(w) >= 4 and w not in _STOP}


def ensure_schema(space: Any) -> None:
    with space.conn() as c:
        for stmt in [s for s in SCHEMA.split(";") if s.strip()]:
            c.execute(stmt)


class MemoryStore:
    def __init__(self, space: Any) -> None:
        self.space = space

    # --- reads ---------------------------------------------------------------------------------------

    def get(self, clar_id: str) -> dict[str, Any] | None:
        with self.space.conn() as c:
            r = c.execute("SELECT * FROM clarifications WHERE clar_id=?", (clar_id,)).fetchone()
        return dict(r) if r else None

    def all(self, profile_id: str, include_deleted: bool = False) -> list[dict[str, Any]]:
        with self.space.conn() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM clarifications WHERE profile_id=? ORDER BY asked_at DESC",
                                               (profile_id,))]
        return rows if include_deleted else [r for r in rows if r["status"] != "deleted"]

    def for_job(self, profile_id: str, posting_id: str) -> list[dict[str, Any]]:
        return [r for r in self.all(profile_id) if r["posting_id"] == posting_id]

    def pending(self, profile_id: str) -> list[dict[str, Any]]:
        return [r for r in self.all(profile_id) if r["status"] == "pending"]

    def is_paused(self, profile_id: str, posting_id: str) -> bool:
        return any(r["status"] == "pending" for r in self.for_job(profile_id, posting_id))

    def applicable(self, profile_id: str, posting_id: str, current_version: str) -> list[dict[str, Any]]:
        """What an agent may be told for this job: this job's records plus profile-scope answers from other jobs."""
        out = []
        for r in self.all(profile_id):
            same_job = r["posting_id"] == posting_id
            if not same_job and not (r["scope"] == "profile" and r["status"] == "answered"):
                continue
            item = {"memory_id": r["clar_id"], "about_job": r["posting_id"] if not same_job else "this job",
                    "requirement": r["requirement"], "question": r["question"], "asked_by": r["asked_by"],
                    "asked_at": r["asked_at"], "scope": r["scope"]}
            if r["status"] == "pending":
                item.update(status="pending", meaning="asked, not answered yet; no answer exists")
            elif r["status"] == "superseded":
                item.update(status="superseded", meaning="withdrawn after review (" + (r.get("confirmation_note") or "")
                            + "); no answer exists and nothing is implied")
            elif r["status"] == "resolved_by_preference":
                item.update(status="resolved_by_preference",
                            meaning="answered by the user's configured search preference, not by the candidate: "
                                    + (r.get("confirmation_note") or "") + " It is not evidence and is not a candidate claim.")
            elif r["status"] == "skipped":
                item.update(status="skipped", meaning="the candidate chose not to answer; this is not evidence either way")
            elif r["needs_confirmation"]:
                item.update(status="awaiting_confirmation",
                            meaning="an earlier answer exists but the profile changed since; the candidate has not "
                                    "confirmed it still holds, so do not rely on it")
            else:
                item.update(status="answered", answer=r["answer"], answered_at=r["answered_at"], label=ASSERTION_LABEL,
                            recorded_with_profile_version=r["profile_version"],
                            profile_changed_since=r["profile_version"] != current_version)
            out.append(item)
        return out

    def uses(self, clar_id: str) -> list[dict[str, Any]]:
        with self.space.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM memory_uses WHERE clar_id=? ORDER BY id DESC", (clar_id,))]

    def revisions(self, clar_id: str) -> list[dict[str, Any]]:
        with self.space.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM clarification_revisions WHERE clar_id=? ORDER BY id",
                                               (clar_id,))]

    # --- writes ----------------------------------------------------------------------------------

    def _revise(self, c, clar_id: str, action: str, before: dict | None, after: dict | None) -> None:
        c.execute("INSERT INTO clarification_revisions(clar_id, at, action, before, after) VALUES (?,?,?,?,?)",
                  (clar_id, _now(), action, json.dumps(before, ensure_ascii=False) if before else None,
                   json.dumps(after, ensure_ascii=False) if after else None))

    def record_question(self, profile_id: str, posting_id: str, *, requirement: str, question: str, asked_by: str,
                        run_id: str | None, profile_version: str, title: str = "", employer: str = ""
                        ) -> tuple[dict[str, Any] | None, str]:
        """Returns (new record, "") or (None, why it was refused, naming the existing record)."""
        with self.space.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            active = [dict(r) for r in c.execute("SELECT * FROM clarifications WHERE profile_id=? AND posting_id=? AND "
                                                 "status NOT IN ('deleted', 'superseded') ORDER BY asked_at",
                                                 (profile_id, posting_id))]
            # A profile-wide answer (or a question still pending on another job) about the same requirement is
            # reused, never asked again per posting.
            for r in c.execute("SELECT * FROM clarifications WHERE profile_id=? AND posting_id!=? AND status!='deleted'",
                               (profile_id, posting_id)):
                if _norm(r["requirement"]) != _norm(requirement) and _norm(r["question"]) != _norm(question):
                    continue
                if r["status"] == "answered" and r["scope"] == "profile":
                    c.execute("COMMIT")
                    return None, (f"the candidate already answered this for any job ({r['clar_id']}, profile scope); "
                                  "it is in candidate_assertions from get_candidate_evidence")
                if r["status"] == "pending":
                    c.execute("COMMIT")
                    return None, (f"the same question is already waiting for the candidate's answer on another job "
                                  f"({r['clar_id']}, {r['posting_title'] or r['posting_id']})")
            for r in active:
                if _norm(r["question"]) == _norm(question) or _norm(r["requirement"]) == _norm(requirement):
                    c.execute("COMMIT")
                    return None, (f"this question was already asked for this job ({r['clar_id']}, {r['status']}"
                                  + (f", answer: {r['answer']!r}" if r["status"] == "answered" else "") + ")")
            if any(r["status"] == "pending" for r in active):
                c.execute("COMMIT")
                return None, "a question about this job is already waiting for the candidate's answer"
            if len(active) >= MAX_QUESTIONS_PER_JOB:
                c.execute("COMMIT")
                return None, (f"at most {MAX_QUESTIONS_PER_JOB} distinct questions per profile and job; "
                              "decide with the evidence and the saved answers")
            clar_id = f"mem-{secrets.token_hex(5)}"
            c.execute("INSERT INTO clarifications(clar_id, profile_id, posting_id, posting_title, posting_employer, "
                      "requirement, question, asked_by, asked_in_run, asked_at, profile_version, status, updated_at) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (clar_id, profile_id, posting_id, title, employer, requirement.strip(), question.strip(), asked_by,
                       run_id, _now(), profile_version, "pending", _now()))
            self._revise(c, clar_id, "asked", None, {"question": question, "requirement": requirement,
                                                      "asked_by": asked_by, "run_id": run_id})
            c.execute("COMMIT")
        return self.get(clar_id), ""

    def _update(self, clar_id: str, profile_id: str, action: str, **fields: Any) -> dict[str, Any]:
        before = self.get(clar_id)
        if before is None or before["profile_id"] != profile_id:
            raise PermissionError("that memory record is not part of this profile")
        if before["status"] == "deleted":
            raise ValueError("that answer was deleted")
        fields["updated_at"] = _now()
        sets = ", ".join(f"{k}=?" for k in fields)
        with self.space.conn() as c:
            c.execute(f"UPDATE clarifications SET {sets} WHERE clar_id=?", (*fields.values(), clar_id))
            self._revise(c, clar_id, action, {k: before[k] for k in ("status", "answer", "scope")},
                         {k: fields.get(k, before[k]) for k in ("status", "answer", "scope")})
        return self.get(clar_id)

    def answer(self, clar_id: str, profile_id: str, answer: str, scope: str = "job") -> dict[str, Any]:
        if not answer.strip():
            raise ValueError("write an answer, or choose Skip")
        if scope not in SCOPES:
            raise ValueError(f"scope must be one of {SCOPES}")
        action = "answered" if (self.get(clar_id) or {}).get("status") in ("pending", "skipped") else "corrected"
        return self._update(clar_id, profile_id, action, status="answered", answer=answer.strip(), scope=scope,
                            answered_at=_now(), needs_confirmation=0, confirmation_note=None)

    def resolve_by_preference(self, clar_id: str, profile_id: str, note: str) -> dict[str, Any]:
        """The question is settled by a search preference the user configured (not an answer from the candidate).
        The original question and its asking stay in the record; it no longer pauses the job."""
        return self._update(clar_id, profile_id, "resolved_by_preference", status="resolved_by_preference",
                            answer=None, confirmation_note=note)

    def supersede(self, clar_id: str, profile_id: str, note: str) -> dict[str, Any]:
        """Withdraw an unanswered question after review (for example, the job is now skipped because a mandatory
        qualification is not documented). The question stays in the history; it leaves the active list."""
        return self._update(clar_id, profile_id, "superseded", status="superseded", confirmation_note=note)

    def skip(self, clar_id: str, profile_id: str) -> dict[str, Any]:
        return self._update(clar_id, profile_id, "skipped", status="skipped", answer=None, answered_at=_now())

    def confirm(self, clar_id: str, profile_id: str, current_version: str) -> dict[str, Any]:
        return self._update(clar_id, profile_id, "confirmed", needs_confirmation=0, confirmation_note=None,
                            profile_version=current_version)

    def delete(self, clar_id: str, profile_id: str) -> dict[str, Any]:
        """The answer stops reaching future runs. Old traces keep what they were given."""
        return self._update(clar_id, profile_id, "deleted", status="deleted", answer=None)

    def record_use(self, clar_ids: list[str], run_id: str | None, agent: str, event_seq: int | None,
                   supplied: Any) -> None:
        with self.space.conn() as c:
            for cid in clar_ids:
                c.execute("INSERT INTO memory_uses(clar_id, run_id, agent, event_seq, used_at, supplied) VALUES "
                          "(?,?,?,?,?,?)", (cid, run_id, agent, event_seq, _now(), json.dumps(supplied, ensure_ascii=False)))

    def flag_after_profile_update(self, profile_id: str, old_version: str, new_version: str) -> list[str]:
        """Mark answers whose requirement words appear in evidence records added or changed by the update."""
        if old_version == new_version:
            return []
        from aiapply.evidence import parse_profile
        try:
            old = {r.evidence_id: r.text for r in parse_profile(self.space.version_text(profile_id, old_version)).records}
        except KeyError:
            old = {}
        new = parse_profile(self.space.version_text(profile_id, new_version)).records
        changed = [r for r in new if old.get(r.evidence_id) != r.text]
        flagged = []
        for r in self.all(profile_id):
            if r["status"] != "answered":
                continue
            words = keywords(r["requirement"] + " " + r["question"])
            hits = [rec.evidence_id for rec in changed if words & keywords(rec.title + " " + rec.text)]
            if hits:
                self._update(r["clar_id"], profile_id, "flagged_after_profile_update", needs_confirmation=1,
                             confirmation_note=(f"The profile changed ({old_version} → {new_version}) in records "
                                                f"{', '.join(hits)}, which mention this requirement. Confirm the answer "
                                                "still holds, correct it, or delete it."))
                flagged.append(r["clar_id"])
        return flagged
