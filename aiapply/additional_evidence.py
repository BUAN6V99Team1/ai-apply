"""Candidate-provided additional evidence: saved answers to agent questions, with explicit provenance.

Two separate sources of candidate evidence exist:

* the **uploaded profile** (``aiapply/evidence.py``): the original document, unchanged, cited as ``pv-…:job-01``;
* **additional evidence** (this module): answers the candidate saved in Memory, cited as ``ae:<memory id>@v<n>``.

An answer is evidence *as stated by the candidate, within the meaning of the question it answers*. Each item keeps
the full question, the original answer, its topic, any limit the candidate gave, the job it was asked for, when it
was answered, its version and its status. Its citable text is always "Question: … / Answer: …", so a bare "yes"
never separates from its question, and a quotation from it must come from that text.

Rules enforced here (not in prompts):

* **Status.** ``active`` items may be cited. ``conflicting`` items (two active answers on the same topic that
  differ) are supplied with the conflict shown and may not be cited until the candidate resolves it. Replaced,
  withdrawn, skipped, pending, deleted or unconfirmed answers are never evidence.
* **Original scope is preserved.** An answer saved before this model existed with the old "this job only" scope
  stays limited to that job; one saved as "any job for this profile" is general. Newer answers are kept for the
  candidate's future work, limited by their question's meaning and any limit the candidate wrote.
* **Snapshots.** A run receives an exact snapshot (items + hash). The Preparer may cite only refs in its snapshot;
  the Judge receives the same snapshot and can cite it; the review and the package are bound to its hash. Edits in
  Memory create a new version and reach only future runs.
* **Bounded context.** At most ``MAX_ITEMS`` items are supplied: this job's answers first, then answers whose words
  overlap the posting, then the most recent. The count left out is reported, never hidden.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

PREFIX = "ae:"
MAX_ITEMS = 12
LABEL = ("candidate-provided additional evidence: what the candidate stated in answer to the question shown. It "
         "establishes that answer within the question's meaning and any stated limit, and nothing more specific.")
_REF = re.compile(r"^ae:(mem-[0-9a-f]+)@v(\d+)$")
_STOP = {"with", "have", "from", "that", "this", "your", "year", "years", "experience", "required", "preferred",
         "must", "will", "able", "work", "role", "least", "minimum", "plus", "knowledge", "strong", "what", "when",
         "were", "been", "about", "would", "could", "does", "there", "their", "which"}


def make_ref(memory_id: str, version: int) -> str:
    return f"{PREFIX}{memory_id}@v{version}"


def is_ref(ref: str) -> bool:
    return isinstance(ref, str) and ref.startswith(PREFIX)


def parse_ref(ref: str) -> tuple[str, int] | None:
    m = _REF.match(ref or "")
    return (m.group(1), int(m.group(2))) if m else None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").casefold()).strip()


def _words(text: str) -> set[str]:
    return {w for w in _norm(text).split() if len(w) >= 4 and w not in _STOP}


def item_text(question: str, answer: str, restriction: str | None) -> str:
    """The citable text of one answer: the question always travels with the answer."""
    text = f"Question: {question.strip()}\nAnswer: {answer.strip()}"
    if restriction and restriction.strip():
        text += f"\nLimit stated by the candidate: {restriction.strip()}"
    return text


def snapshot_sha(items: list[dict[str, Any]]) -> str:
    return hashlib.sha256(json.dumps(items, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


@dataclass
class Snapshot:
    """The exact additional evidence one run received."""
    items: list[dict[str, Any]]
    omitted: int = 0
    sha256: str = ""
    by_ref: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.by_ref = {i["ref"]: i for i in self.items}
        if not self.sha256:
            self.sha256 = snapshot_sha(self.items)

    def citable(self, ref: str) -> tuple[dict[str, Any] | None, str]:
        """(item, "") when ``ref`` names an active item of this snapshot, else (None, why not)."""
        item = self.by_ref.get(ref)
        if item is None:
            known = parse_ref(ref)
            if known and any(i["memory_id"] == known[0] for i in self.items):
                cur = next(i["ref"] for i in self.items if i["memory_id"] == known[0])
                return None, f"{ref} is not the version in this snapshot (current: {cur})"
            return None, f"{ref} is not in the additional evidence supplied to this run"
        if item["status"] != "active":
            return None, (f"{ref} conflicts with {', '.join(item.get('conflicts_with') or [])}; the candidate must "
                          "resolve the conflict in Memory before it can be cited")
        return item, ""

    def for_model(self) -> dict[str, Any]:
        out: dict[str, Any] = {"label": LABEL, "items": [{k: v for k, v in i.items() if k != "memory_id"} for i in self.items]}
        if self.omitted:
            out["not_supplied"] = (f"{self.omitted} older answer(s) whose words do not overlap this posting were left "
                                   "out to bound the context; they remain in Memory")
        return out

    def to_json(self) -> dict[str, Any]:
        return {"sha256": self.sha256, "omitted": self.omitted, "items": self.items}

    @classmethod
    def from_json(cls, data: dict[str, Any] | None) -> "Snapshot":
        data = data or {}
        return cls(list(data.get("items") or []), int(data.get("omitted") or 0), data.get("sha256") or "")


EMPTY = Snapshot([])


def build(records: list[dict[str, Any]], posting_id: str | None, posting_text: str = "",
          max_items: int = MAX_ITEMS) -> Snapshot:
    """Additional evidence applicable to one job (or to no particular job when ``posting_id`` is None).

    ``records`` are answered memory rows of one candidate, each with ``version`` (answer revision), ``restriction``,
    ``topic``, ``legacy_scope`` (``job``/``profile`` for answers saved under the old scope choice, else None) and
    ``replaced_by``. Rows that are not active answers must already be excluded by the caller except replaced ones,
    which are dropped here."""
    usable = []
    for r in records:
        if r.get("replaced_by") or r.get("status") != "answered" or r.get("needs_confirmation") or not r.get("answer"):
            continue
        same_job = posting_id is not None and r["posting_id"] == posting_id
        if r.get("legacy_scope") == "job" and not same_job:
            continue  # saved as "this job only" before additional evidence existed: the original scope is kept
        usable.append((r, same_job))
    words = _words(posting_text)
    usable.sort(key=lambda x: x[0].get("answered_at") or "", reverse=True)  # most recent first among equals
    usable.sort(key=lambda x: (not x[1], -len(words & _words(x[0]["question"] + " " + (x[0].get("topic") or "")))))
    kept, omitted = usable[:max_items], max(0, len(usable) - max_items)
    items = []
    for r, same_job in kept:
        restriction = r.get("restriction")
        if r.get("legacy_scope") == "job":
            restriction = (f"Saved as applying only to {r.get('posting_title') or r['posting_id']}"
                           + (f" at {r['posting_employer']}" if r.get("posting_employer") else "") + ".")
        items.append({
            "ref": make_ref(r["clar_id"], int(r.get("version") or 1)), "memory_id": r["clar_id"],
            "version": int(r.get("version") or 1), "status": "active",
            "topic": r.get("topic") or r["requirement"], "question": r["question"], "answer": r["answer"],
            "restriction": restriction or "",
            "text": item_text(r["question"], r["answer"], restriction),
            "asked_for": {"posting_id": r["posting_id"], "title": r.get("posting_title") or "",
                          "employer": r.get("posting_employer") or "", "this_job": same_job},
            "asked_by": r.get("asked_by"), "answered_at": r.get("answered_at"),
            "recorded_with_profile_version": r.get("profile_version"),
        })
    # Two active answers on the same topic that differ: both are shown as conflicting and neither can be cited.
    groups: dict[str, list[dict[str, Any]]] = {}
    for it in items:
        groups.setdefault(_norm(it["topic"]), []).append(it)
    for group in groups.values():
        if len({_norm(g["answer"]) for g in group}) > 1:
            for g in group:
                g["status"] = "conflicting"
                g["conflicts_with"] = [o["ref"] for o in group if o is not g]
    return Snapshot(items, omitted)
