"""Discovery progress across sessions (discovery-progress-2026-11-28). No model calls, no network.

One candidate profile in one account keeps ONE body of discovery progress, whatever button started each session
(the first search, "Continue finding jobs" inside the same allowance, or an explicitly paid new session):

* **Assessments** (recommended, held, question pending, skipped) are read from every discovery run of the profile
  (``search``, ``continuation``, ``reassessment``) in time order. A later run overrides an earlier assessment of the
  same posting only when it reassessed it (a focused reassessment, or a reassessment after a change, below).
* **Reuse.** A completed assessment is reused (not offered again, not paid for again) while nothing it depended on has
  changed. Prepared applications are reused by the preparation path (queue entries), not by discovery.
* **Read but undecided** postings resume first in the next session from their saved text.
* **Offered but not assessed** postings are NOT treated as assessed: they stay in the pool; within an equal score
  they follow listings not yet offered, and their summary says they were offered before.

Targeted invalidation (what makes a saved assessment *stale*, so the posting is offered again first):

* **Posting content.** A Greenhouse listing's ``updated_at`` later than the assessment. Lever listings carry no update
  time, so a changed Lever posting is detected only if its title changes (job history ``renamed``) or it is read
  again (limitation).
* **Profile.** The profile version changed and (recommended/held) a record the assessment cited changed or was
  removed, or (skip/question) added or changed records share at least two keywords with an unresolved required item.
  When the older version's text is not available, every assessment made with it is stale (conservative fallback).
  Renaming a profile keeps its ID and text, so nothing becomes stale.
* **Saved answers.** A question of this job (its own or one it is linked to) was answered, corrected, replaced,
  skipped, withdrawn or deleted after the assessment; or a reusable answer elsewhere changed after the assessment and
  shares at least two keywords with one of this job's unresolved required items.
* **Policy.** Not automatic: the deterministic checks are re-applied to every saved assessment for free when it is
  shown (``current_state``); a model-judgment policy change is recorded (``scout_policy`` on each row) and shown, but
  older assessments are reassessed only by an operator correction or an explicit reassessment (documented fallback).

Keyword overlap is an approximation: it can miss a relevant change or flag an unrelated one. It never changes a
disposition by itself; it only decides which postings the next paid session offers again first.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

PROGRESS_VERSION = "discovery-progress-2026-11-28"
DISCOVERY_KINDS = ("search", "continuation", "reassessment")
_UNRESOLVED = ("not_established", "contradicted")


def discovery_runs(space: Any, profile_id: str) -> list[dict[str, Any]]:
    runs = [r for k in DISCOVERY_KINDS for r in space.runs(profile_id, kind=k)]
    return sorted(runs, key=lambda r: (r["started_at"], r["run_id"]))


def _load(space: Any, run: dict[str, Any], name: str) -> dict[str, Any] | None:
    d = space.run_dir(run)
    if d is None or not (d / name).exists():
        return None
    return json.loads((d / name).read_text(encoding="utf-8"))


def aggregate_results(space: Any, profile_id: str) -> dict[str, tuple[dict[str, Any], Path, dict[str, Any]]]:
    """posting_id -> (result row, run dir, run) across every discovery run of the profile."""
    out: dict[str, tuple[dict[str, Any], Path, dict[str, Any]]] = {}
    for run in discovery_runs(space, profile_id):
        res = _load(space, run, "results.json")
        if res is None:
            continue
        d = space.run_dir(run)
        for r in res.get("results", []):
            pid = r["posting_id"]
            reassessed = run["kind"] == "reassessment" or r.get("reassessed_after_change")
            if pid in out and not reassessed:
                continue  # a later session never re-decides a completed assessment silently
            tag = {"reassessed_in": run["run_id"]} if pid in out else {"found_in": run["run_id"]}
            out[pid] = ({**r, **tag}, d, run)
    return out


def listing_screening(space: Any, profile_id: str, profile_version: str) -> dict[str, dict[str, Any]]:
    """Latest listing-level verdict per posting from earlier sessions made with this profile version. A set-aside
    listing is not offered again while the profile is unchanged (a new profile version screens it afresh); an
    investigate verdict that was never read comes first next time. Never a job decision."""
    out: dict[str, dict[str, Any]] = {}
    for run in discovery_runs(space, profile_id):
        data = _load(space, run, "listing_screening.json")
        if not data or data.get("profile_version") != profile_version:
            continue
        for pid, v in (data.get("verdicts") or {}).items():
            out[pid] = {**v, "run_id": run["run_id"], "screening_version": data.get("screening_version")}
    return out


TITLE_EXCLUDED = ("set_aside", "clearly_outside_scope")


FIT_POLICY_SCOUT = "scout-policy-2026-11-30-fit"


def policy_reconsideration(row: dict[str, Any], disposition: dict[str, Any], fields: set[str]) -> str | None:
    """fit-2026-11-30: a skip recorded under an earlier policy (which required every hard requirement) is offered
    again when the posting is in a field the profile includes and no legal prerequisite was among its unmet items.
    The number of unmet items is not a gate: the Scout weighs overall occupational relevance and transferable
    experience, and may skip again without reading. The original decision is kept as history."""
    from aiapply.scout.requirements import UNRESOLVED, is_legal_prerequisite
    from aiapply.sources.pool import occupation_groups
    if row.get("disposition") != "skipped" or row.get("scout_policy") == FIT_POLICY_SCOUT or not fields:
        return None
    skip = disposition.get("skip") or {}
    if skip.get("screening") == "not_relevant":
        return None
    items = [r.get("requirement", "") for r in skip.get("requirements") or [] if r.get("required")
             and r.get("status") in UNRESOLVED]
    if not items or any(is_legal_prerequisite(x) for x in items):
        return None
    if not set(occupation_groups(row.get("title") or "")) & fields:
        return None
    return ("skipped under the earlier policy that required every hard requirement; the recorded gap(s) ("
            + "; ".join(x[:80] for x in items) + ") may now make it a reasonable or stretch match (fit-2026-11-30)")


def application_instruction_skip(disposition: dict[str, Any]) -> str | None:
    """2026-11-30: a skip whose only unmet required items are application instructions (e.g. "include a portfolio")
    was not decided on a qualification; it is offered again for a full assessment (the original record is kept)."""
    from aiapply.scout.requirements import UNRESOLVED, is_application_instruction
    skip = disposition.get("skip") or {}
    items = [r.get("requirement", "") for r in skip.get("requirements") or [] if r.get("required")
             and r.get("status") in UNRESOLVED]
    if items and all(is_application_instruction(x) for x in items):
        return ("it was skipped only on an application instruction (" + "; ".join(x[:80] for x in items)
                + "), which is not a qualification; a full assessment is needed")
    return None


def screening_skip_needs_review(title: str, disposition: dict[str, Any], candidate_fields: set[str]) -> str | None:
    """2026-11-30: a screening skip recorded as 'not relevant' for a title in a field the profile includes is not a
    completed assessment; it is offered again for a full one (the original record is kept)."""
    skip = disposition.get("skip") or {}
    if skip.get("screening") != "not_relevant" or not candidate_fields:
        return None
    from aiapply.sources.pool import occupation_groups
    hit = sorted(set(occupation_groups(title)) & candidate_fields)
    return ("it was skipped at screening as 'not relevant', but the profile includes " + ", ".join(hit)
            + "; a full assessment is needed (screening-2026-11-30)") if hit else None


def field_years(sig: Any) -> dict[str, int]:
    """Years in roles per occupation group; an adjacent group takes the years of the held group it is next to."""
    from aiapply.sources.pool import ADJACENT_GROUPS
    out = dict(sig.group_years)
    for g, y in sig.group_years.items():
        for a in ADJACENT_GROUPS.get(g, ()):
            out[a] = max(out.get(a, 0), y)
    return out


def saved_prospects(screened: dict[str, dict[str, Any]], pool: Any, skip: set[str], fields: set[str],
                    cap: int = 40, years: dict[str, int] | None = None) -> list[Any]:
    """Listings an earlier title screen retained (investigate / potentially relevant), not yet read or decided, in a
    field the record includes and with no seniority penalty in the rule ranking (a senior title only where the record
    shows enough years in that occupation), best rule score first. A ranked shortlist of what to read; never an
    assessment, and the Scout chooses."""
    keep = {"investigate", "investigate_first", "possible", "potentially_relevant"}
    out = []
    for c in pool.candidates:
        v = screened.get(c.identity)
        comp = c.components or {}
        groups = set(comp.get("occupation") or []) | set(comp.get("adjacent") or [])
        if not v or v.get("verdict") not in keep or c.identity in skip or not (groups & fields):
            continue
        if comp.get("seniority") or comp.get("schedule") or comp.get("domain"):
            continue
        out.append(c)
    years = years or {}

    def priority(c: Any) -> float:  # relevant years in that field first (capped), then the rule score
        comp = c.components or {}
        y = max([years.get(g, 0) for g in (comp.get("occupation") or []) + (comp.get("adjacent") or [])] or [0])
        return min(y, 7) + 0.3 * c.score
    return sorted(out, key=lambda c: -priority(c))[:cap]


def split_title_exclusions(screened: dict[str, dict[str, Any]], current_version: str) -> tuple[set[str], dict[str, str]]:
    """(still excluded, reopened -> reason). A title-level exclusion is reused only when it was made under the current
    screening version; earlier ones (made before the candidate summary was given at the start of screening,
    2026-11-30) are screened again. A title screen is never a completed assessment."""
    keep, reopened = set(), {}
    for pid, v in screened.items():
        if v.get("verdict") not in TITLE_EXCLUDED:
            continue
        if v.get("screening_version") == current_version:
            keep.add(pid)
        else:
            reopened[pid] = (f"set aside at title level in {v.get('run_id')} before the candidate summary was given "
                             f"to the screen ({current_version}); screened again")
    return keep, reopened


def _record_of(space: Any, run: dict[str, Any], pid: str, cache: dict[str, Any]) -> dict[str, Any]:
    if run["run_id"] not in cache:
        cache[run["run_id"]] = (_load(space, run, "scout_session.json") or {}).get("dispositions", {})
    return cache[run["run_id"]].get(pid) or {}


def _unresolved(disp: dict[str, Any]) -> list[str]:
    rec = disp.get("brief") or disp.get("skip") or disp.get("question") or {}
    items = [r.get("requirement", "") for r in rec.get("requirements", [])
             if r.get("required") and (r.get("status") in _UNRESOLVED or r.get("support_shown") is False)]
    return items + list(rec.get("unassessed_requirements") or [])


def _cited_ids(disp: dict[str, Any]) -> set[str]:
    rec = disp.get("brief") or {}
    return {ref.split(":", 1)[-1] for r in rec.get("requirements", []) for ref in r.get("evidence_refs") or []
            if not ref.startswith(("ae:", "mem-"))}


def _profile_change(space: Any, profile_id: str, old: str, new: str, cache: dict) -> tuple[set[str], list[str]] | None:
    key = (old, new)
    if key not in cache:
        try:
            a = {r.evidence_id: r.text for r in space.candidate(profile_id, old).profile.records}
            b = {r.evidence_id: r.text for r in space.candidate(profile_id, new).profile.records}
        except (KeyError, ValueError, LookupError):
            cache[key] = None
        else:
            changed = {i for i in set(a) | set(b) if a.get(i) != b.get(i)}
            cache[key] = (changed, [b[i] for i in changed if i in b])
    return cache[key]


@dataclass
class Progress:
    assessed: dict[str, dict[str, Any]] = field(default_factory=dict)   # posting -> {row, run, dir, disposition}
    stale: dict[str, list[str]] = field(default_factory=dict)            # posting -> reasons it is offered again
    read_undecided: dict[str, dict[str, Any]] = field(default_factory=dict)  # posting -> saved snapshot
    offered_before: dict[str, int] = field(default_factory=dict)        # offered, never assessed
    older_policy: set[str] = field(default_factory=set)

    @property
    def reusable(self) -> set[str]:
        return set(self.assessed) - set(self.stale)

    def prior_assessments(self) -> dict[str, dict[str, Any]]:
        return {pid: {"recorded_in_run": a["run"]["run_id"], **a["disposition"]} for pid, a in self.assessed.items()}


def compute(space: Any, profile_id: str, current_version: str, *, memory: Any = None, store: Any = None,
            listing_updates: dict[str, str] | None = None, candidate_fields: set[str] | None = None) -> Progress:
    from aiapply.memory import keywords
    prog = Progress()
    sessions: dict[str, Any] = {}
    changes: dict = {}
    agg = aggregate_results(space, profile_id)
    revisions = []
    if memory is not None:
        with space.conn() as c:
            revisions = [dict(r) for r in c.execute(
                "SELECT r.clar_id, r.at, r.action, c.posting_id, c.requirement, c.question FROM clarification_revisions r "
                "JOIN clarifications c ON c.clar_id = r.clar_id WHERE c.profile_id=? AND r.action != 'asked' "
                "AND r.action != 'linked'", (profile_id,))]
            reusable_ids = {r["clar_id"] for r in c.execute("SELECT clar_id FROM evidence_meta")}
        links = memory.links(profile_id)
    for pid, (row, d, run) in agg.items():
        disp = _record_of(space, run, pid, sessions)
        prog.assessed[pid] = {"row": row, "run": run, "dir": d, "disposition": disp}
        t = run["started_at"]
        why: list[str] = []
        upd = (listing_updates or {}).get(pid)
        if upd and str(upd) >= t:
            why.append(f"the posting was updated on the job board ({str(upd)[:10]}) after it was assessed")
        if store is not None:
            renamed = [e for e in store.history(pid, limit=50)["events_newest_first"]
                       if e.get("kind") == "renamed" and e.get("at", "") >= t]
            if renamed:
                why.append("the posting's title changed after it was assessed")
        old_v = row.get("assessed_profile_version") or run.get("profile_version")
        if old_v and old_v != current_version:
            ch = _profile_change(space, profile_id, old_v, current_version, changes)
            if ch is None:
                why.append("the profile changed and the older version is not available to compare (conservative)")
            else:
                ids, texts = ch
                if row.get("disposition") == "recommended":
                    hit = sorted(_cited_ids(disp) & ids)
                    if hit:
                        why.append("evidence the assessment cited changed: " + ", ".join(hit))
                else:
                    new_kw = set().union(*(keywords(x) for x in texts)) if texts else set()
                    for req in _unresolved(disp):
                        if len(keywords(req) & new_kw) >= 2:
                            why.append(f"new or changed profile evidence may address: {req[:100]}")
                            break
        if memory is not None:
            own = {pid} | set()
            linked_ids = {ln["clar_id"] for ln in links if ln["posting_id"] == pid}
            for rv in revisions:
                if rv["at"] < t:  # timestamps have one-second resolution: a change in the same second counts as after
                    continue
                if rv["action"] == "superseded":  # a question withdrawn after review carries no answer: nothing changed
                    continue
                if rv["posting_id"] in own or rv["clar_id"] in linked_ids:
                    why.append(f"the candidate's response to the question about {rv['requirement'][:80]!r} changed "
                               f"({rv['action']})")
                    break
                if rv["action"] in ("skipped", "resolved_by_preference"):  # no answer that another job could use
                    continue
                if rv["clar_id"] in reusable_ids and any(len(keywords(req) & keywords(f"{rv['requirement']} "
                                                                                       f"{rv['question']}")) >= 2
                                                         for req in _unresolved(disp)):
                    why.append(f"a saved answer about {rv['requirement'][:80]!r} changed after the assessment")
                    break
        reason = screening_skip_needs_review(row.get("title") or "", disp or {}, candidate_fields or set())
        if reason:
            why.append(reason)
        reason = application_instruction_skip(disp or {})
        if reason:
            why.append(reason)
        reason = policy_reconsideration(row, disp or {}, candidate_fields or set())
        if reason and not why:
            why.append(reason)
        if row.get("scout_policy") is None or row.get("scout_policy") != _current_policy():
            prog.older_policy.add(pid)
        if why:
            prog.stale[pid] = why
    for run in discovery_runs(space, profile_id):
        sess = _load(space, run, "scout_session.json") or {}
        for pid in sess.get("read_postings", []):
            if pid not in agg and pid in sess.get("posting_snapshots", {}):
                prog.read_undecided[pid] = sess["posting_snapshots"][pid]
        res = _load(space, run, "results.json") or {}
        for b in (res.get("outcome") or {}).get("batches") or []:
            for pid in b.get("postings", []):
                if pid not in agg:
                    prog.offered_before[pid] = prog.offered_before.get(pid, 0) + 1
    return prog


def _current_policy() -> str:
    from aiapply.workspace import SCOUT_POLICY_VERSION
    return SCOUT_POLICY_VERSION


def snapshot_for(space: Any, prog: Progress, pid: str) -> dict[str, Any] | None:
    """Saved posting text for a stale posting, unless the posting itself changed (then it must be read again)."""
    if any("posting" in w and ("updated" in w or "title" in w) for w in prog.stale.get(pid, [])):
        return None
    a = prog.assessed.get(pid)
    if a is None:
        return prog.read_undecided.get(pid)
    sess = _load(space, a["run"], "scout_session.json") or {}
    return (sess.get("posting_snapshots") or {}).get(pid)
