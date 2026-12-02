"""Account-scoped service layer for the live workspace UI.

Every public method first calls ``AppStore.authorize(token)`` (session row + account checks in the
database) and then works only inside that account's ``AccountSpace``. The UI never touches stores or
files directly, so hiding a control is never the only protection.

Paid work happens only in ``find_jobs``, ``prepare``, and ``resume_job`` (an explicit user action
each). Everything else (listing, paging, previews, opening documents, answering questions, editing
memory, dismissing, deleting) makes **no model call**.

Real execution needs: ``OPENAI_API_KEY`` on the server, paid execution switched on by the administrator
(``python -m aiapply.admin paid on``), and available balance. Job boards are the live Greenhouse and
Lever boards in ``data/sources/employers.json`` (read-only HTTP). If any of this is missing, the UI shows
the actual configuration problem; it never substitutes scripted results.

Verification hooks (tests and browser checks only): ``AIAPPLY_PROVIDER_FACTORY`` and
``AIAPPLY_SOURCES_FACTORY`` name ``module:function`` factories for an offline provider double and
fixture boards. When set, every run and page is labelled TEST DOUBLE.
"""

from __future__ import annotations

import importlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from aiapply.accounts import AppStore
from aiapply.accountspace import AccountSpace, resolve_artifact
from aiapply.ledger import (ADDITIONAL_PREPARATION_CAP_USD, DISCOVERY_SHARE_USD, JOURNEY_CAP_USD, Ledger,
                            make_budget)
from aiapply.memory import MemoryStore
from aiapply.scout.agent import DEFAULT_MODEL, new_run_id

MAX_REVIEWS = 3
MAX_RECOMMENDATIONS = 30  # hard cap on one session's recommendations
DEFAULT_SEARCH_TARGET = 10  # the desired number of ACTIVE eligible matches (operator setting "search_target")


def is_active_match(row: dict[str, Any]) -> bool:
    """An eligible job available to prepare: recommended now, and not prepared, dismissed, or waiting on an answer.
    Questions, held jobs, dismissed jobs and prepared applications never count toward the list target."""
    return (row.get("current_disposition") == "recommended" and not row.get("prepared") and not row.get("dismissed")
            and not row.get("paused"))
# Operator setting "search_preferences". Initial project scope chosen by Sathya (2026-11-26): U.S.-wide, no
# relocation restriction. A search preference only: never evidence, never a document claim, and silent on work
# authorization, citizenship, or export-control status.
DEFAULT_SEARCH_PREFERENCES = {"us_wide": True, "relocation_restriction": "none",
                              "source": "initial project scope selected by the operator (2026-11-26)"}


def preference_note(prefs: dict[str, Any]) -> str:
    if not prefs.get("us_wide"):
        return ""
    return ("Search preference set by the user for this search (not evidence): any U.S. location is acceptable and there "
            "is no relocation restriction, so do not ask whether a U.S. city, relocation, commuting, or on-site work is "
            "acceptable. Never state this preference in documents. It says nothing about work authorization, "
            "citizenship, or export-control status; those stay unknown unless evidence or an answer establishes them.")
DISCOVERY_MAX_STEPS = 70  # bounded in practice by the $0.25 discovery share
REASSESS_MAX_STEPS = 8
PAGE_SIZE = 10


class ConfigProblem(RuntimeError):
    """Live execution is not possible as configured; the message says exactly what is missing."""


def _factory(var: str) -> Callable | None:
    spec = os.environ.get(var)
    if not spec:
        return None
    mod, _, fn = spec.partition(":")
    return getattr(importlib.import_module(mod), fn)


def live_employers() -> list[str]:
    from aiapply.sources.registry import load_employer_config
    return [e["employer"] for e in load_employer_config() if e["mode"] == "live"]


RECHECK_MIN_USD = 0.10  # below this, a recheck opens a new session instead of starting in a nearly used one
_CITED_CACHE: dict[str, tuple[float, list[tuple[str, str]]]] = {}


def _cited_answers(trace: Path) -> list[tuple[str, str]]:
    """(memory id, posting id) for every accepted Scout decision in one recorded run that explicitly cites a saved
    answer: a detailed assessment's requirement marked candidate_confirmed, or a discovery decision
    (``record_decisions``) whose evidence_ids include the answer's ``ae:`` ref. Refused decisions are not counted.
    Read from the saved trace (cached by modification time)."""
    import re as _re
    try:
        mtime = trace.stat().st_mtime
    except OSError:
        return []
    hit = _CITED_CACHE.get(str(trace))
    if hit and hit[0] == mtime:
        return hit[1]
    found: list[tuple[str, str]] = []
    try:
        tl = json.loads(trace.read_text(encoding="utf-8")).get("timeline") or []
    except (OSError, ValueError):
        tl = []
    for i, e in enumerate(tl):
        if e.get("kind") != "tool_call" or not isinstance(e.get("arguments"), dict):
            continue
        if e.get("tool") == "record_decisions":  # light discovery: one request decides several jobs
            obs = next((x for x in tl[i + 1:] if x.get("kind") == "observation" and x.get("tool") == "record_decisions"),
                       {})
            res = obs.get("result") if isinstance(obs.get("result"), dict) else {}
            accepted = {r.get("posting_id") for r in res.get("results") or [] if isinstance(r, dict) and r.get("accepted")}
            for d in e["arguments"].get("decisions") or []:
                if isinstance(d, dict) and d.get("posting_id") in accepted:
                    for mid in sorted(set(_re.findall(r"ae:(mem-[0-9a-f]+)", json.dumps(d.get("evidence_ids") or [])))):
                        found.append((mid, d["posting_id"]))
            continue
        cited = [q for q in e["arguments"].get("requirements") or []
                 if isinstance(q, dict) and q.get("status") == "candidate_confirmed"]
        if not cited:
            continue
        obs = next((x for x in tl[i + 1:] if x.get("kind") == "observation"), {})
        if not obs.get("ok"):
            continue
        for mid in sorted(set(_re.findall(r"mem-[0-9a-f]+", json.dumps(cited)))):
            found.append((mid, e["arguments"].get("posting_id") or ""))
    _CITED_CACHE[str(trace)] = (mtime, found)
    return found


def _without_deleted_answers(space: Any, profile_id: str, reqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A requirement the Scout recorded as candidate_confirmed from a saved answer that no longer exists (deleted, or
    removed with all memory) is not treated as confirmed any more: it becomes not established, with the reason."""
    import re as _re
    if not any(r.get("status") == "candidate_confirmed" for r in reqs or []):
        return reqs
    live = {m["clar_id"] for m in MemoryStore(space).all(profile_id) if m.get("status") == "answered"}
    out = []
    for r in reqs:
        if r.get("status") == "candidate_confirmed":
            ids = {x for ref in r.get("evidence_refs") or [] for x in _re.findall(r"mem-[0-9a-f]+", str(ref))}
            if ids and not ids & live:
                r = {**r, "status": "not_established", "answer_deleted": True,
                     "note": "the saved answer this relied on was deleted"}
        out.append(r)
    return out


_STATUS_WORDS = {"met": "met", "not_established": "not shown", "contradicted": "contradicted",
                 "candidate_confirmed": "confirmed by your answer", "accepted_by_preference": "covered by your search "
                 "preference"}


def _prior_requirements(prior: dict[str, Any] | None) -> list[dict[str, Any]]:
    for key in ("brief", "skip", "question"):
        reqs = ((prior or {}).get(key) or {}).get("requirements")
        if reqs:
            return [r for r in reqs if isinstance(r, dict)]
    return []


def _light_note(row: dict[str, Any]) -> str:
    """The saved discovery decision a light recheck starts from (the Scout's fit, gaps and pending conditions)."""
    if row.get("assessment_level") != "discovery" or not row.get("brief_file"):
        return ""
    f = Path(row["search_dir"]) / row["brief_file"]
    if not f.exists():
        return ""
    from aiapply.scout.light import LIGHT_RECHECK_NOTE
    b = json.loads(f.read_text(encoding="utf-8")).get("brief") or {}
    return (chr(10) + LIGHT_RECHECK_NOTE + chr(10) + f"SAVED DISCOVERY DECISION: fit {b.get('fit_strength')}; reason: "
            f"{b.get('fit_reason')}; apparent gaps: {'; '.join(b.get('gaps') or []) or 'none listed'}; conditions "
            "asked: " + "; ".join(c.get("condition", "") for c in b.get("conditions_pending") or [])
            + (f"; other blockers: {'; '.join(b.get('other_blockers'))}" if b.get("other_blockers") else ""))


def _prior_note(prior: dict[str, Any] | None) -> str:
    """The saved assessment a targeted recheck starts from (live 2026-12-01: a recheck rebuilt the whole assessment
    from three items and changed unrelated conclusions without saying why)."""
    reqs = _prior_requirements(prior)
    if not reqs:
        return ""
    lines = [f"- [{r.get('status')}{'' if r.get('required') else ', preferred'}] {r.get('requirement', '')[:220]}"
             for r in reqs]
    return ("\nSAVED ASSESSMENT OF THIS JOB (recorded earlier; every item is kept as recorded unless you restate it). "
            "Recheck the answered item and anything it affects; restate only the items you change, and say why any "
            "other conclusion changes:\n" + "\n".join(lines))


def recheck_explanation(disp: dict[str, Any], recs: list[dict[str, Any]], prior: dict[str, Any] | None) -> str:
    """Plain words for a recorded recheck: what the answer confirmed, what changed, and what still stands in the way
    (built from the recorded decision only)."""
    level = (disp.get("brief") or disp.get("question") or disp.get("skip") or {}).get("assessment_level")
    if level == "discovery":  # a light recheck: the Scout's one decision, in its own words
        qa = "; ".join(f"“{r['question']}” → “{r.get('answer')}”" for r in recs if r.get("status") == "answered")
        kind = disp.get("disposition")
        b_ = disp.get("brief") or {}
        if kind == "recommended":
            gaps = b_.get("gaps") or []
            return (f"The Scout rechecked the job with your answer ({qa}). It is now a {b_.get('fit_strength')} match"
                    + (f"; gaps disclosed: {'; '.join(gaps[:3])}." if gaps else "."))
        if kind == "skipped":
            return (f"The Scout rechecked the job with your answer ({qa}) and did not recommend it: "
                    f"{(disp.get('skip') or {}).get('reason')}")
        q = disp.get("question") or {}
        return f"The Scout rechecked the job with your answer ({qa}); it still needs your answer to: {q.get('question')}"
    rec = disp.get("brief") or disp.get("skip") or disp.get("question") or {}
    reqs = [r for r in rec.get("requirements") or [] if isinstance(r, dict)]
    ids = {r["clar_id"] for r in recs if r.get("status") == "answered"}
    cites = lambda r: any(x == i or x.startswith(f"ae:{i}@") for x in r.get("evidence_refs") or [] for i in ids)  # noqa: E731
    confirmed = [r["requirement"] for r in reqs if r.get("status") == "candidate_confirmed" and cites(r)]
    topic = "; ".join(x[:120].rstrip(" .") for x in confirmed) or None
    first = (f"Your answer confirmed: {topic}." if topic else
             "Your answer was read, but the Scout did not cite it as confirming a requirement.")
    before = {(r.get("requirement") or "").strip().lower(): r.get("status") for r in _prior_requirements(prior)}
    changed = [f"{r['requirement'][:90]} ({_STATUS_WORDS.get(before[k], before[k])} → "
               f"{_STATUS_WORDS.get(r.get('status'), r.get('status'))})"
               for r in reqs for k in [(r.get("requirement") or "").strip().lower()]
               if k in before and before[k] != r.get("status") and r["requirement"] not in confirmed]
    gaps = [r["requirement"][:110] for r in reqs if r.get("required") and r.get("status") == "not_established"]
    kind = disp.get("disposition")
    if kind == "recommended" and disp.get("held"):
        out = f"{first} This job is not ready yet: it still needs {'; '.join(gaps[:3]) or 'a review of its requirements'}."
    elif kind == "recommended":
        fit = (disp.get("brief") or {}).get("fit_strength") or "reasonable"
        out = f"{first} The job is now a {fit} match" + (f"; gaps disclosed: {'; '.join(gaps[:3])}." if gaps else ".")
    elif kind == "skipped":
        out = f"{first} This job was not recommended because: {(disp.get('skip') or {}).get('reason', 'see the Scout page')}"
    elif kind == "needs_answer":
        out = f"{first} This job still needs your answer to: {(disp.get('question') or {}).get('question')}"
    else:
        out = first
    if changed:
        out += " Changed from the earlier assessment: " + "; ".join(changed[:4]) + "."
    return out


def test_double_active() -> bool:
    return bool(os.environ.get("AIAPPLY_PROVIDER_FACTORY") or os.environ.get("AIAPPLY_SOURCES_FACTORY"))


def runtime_problems(app: AppStore) -> list[str]:
    """What prevents a paid run right now (empty when everything is in place)."""
    problems = []
    if _factory("AIAPPLY_PROVIDER_FACTORY") is None:
        if not os.environ.get("OPENAI_API_KEY"):
            problems.append("The server has no OPENAI_API_KEY in its environment, so no model call can be made. "
                            "The operator must start the app with the key set.")
        if not app.paid_enabled():
            problems.append("Paid execution is switched off by the administrator "
                            "(python -m aiapply.admin paid on).")
    return problems


def make_provider(phase: str, context: dict[str, Any]):
    f = _factory("AIAPPLY_PROVIDER_FACTORY")
    if f is not None:
        return f(phase, context)
    from aiapply.scout.provider import OpenAIResponsesProvider, ProviderError
    try:
        return OpenAIResponsesProvider()
    except ProviderError as exc:
        raise ConfigProblem(str(exc)) from None


def make_sources(employers: list[str]):
    """(registry, availability client). Live boards unless a verification fixture factory is configured."""
    f = _factory("AIAPPLY_SOURCES_FACTORY")
    if f is not None:
        return f(employers)
    from aiapply.sources.http import UrllibClient
    from aiapply.sources.registry import build_registry
    reg = build_registry(employers, allow_network=True)
    return reg, reg.live_client or UrllibClient()


@dataclass
class Row:
    """One job in the Jobs view (from the search that last assessed it)."""

    data: dict[str, Any]
    search_dir: Path
    search_run_id: str


_COMPARE_LOCKS: dict = {}
OPEN_REQUEST_WAIT_S = 15 * 60  # longer than any model request can run (provider timeout)


class Workspace:
    def __init__(self, app: AppStore, token: str | None) -> None:
        self.app, self.token = app, token
        self.ledger = Ledger(app)

    # --- authorization ------------------------------------------------------------------------------

    def _space(self) -> AccountSpace:
        return AccountSpace(self.app, self.app.authorize(self.token))  # raises AuthError

    def account(self):
        return self.app.authorize(self.token)

    def sign_out(self) -> None:
        self.app.sign_out(self.token)
        self.token = None

    # --- profiles ---------------------------------------------------------------------------------

    def profiles(self) -> list[dict[str, Any]]:
        return self._space().profiles()

    def candidate(self, profile_id: str, version: str | None = None):
        return self._space().candidate(profile_id, version)

    def profile_versions(self, profile_id: str) -> list[dict[str, Any]]:
        return self._space().versions(profile_id)

    def check_upload(self, filename: str, data: bytes, confirmed: bool = False):
        return self._space().check_upload(filename, data, confirmed=confirmed)

    # --- deleting a candidate, restoring the demo profile ---------------------------------------------------

    def delete_candidate(self, profile_id: str, *, request_id: str, confirm_name: str) -> dict[str, Any]:
        """Permanently remove one candidate and all of its activity from this account (see
        ``AccountSpace.delete_profile``). Refused while any search, recheck, preparation or comparison of this
        candidate is active or a request is unsettled; holds the profile's lock so nothing new starts meanwhile."""
        from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
        space = self._space()
        row = space.profile_row(profile_id)
        if row is None:
            return {"status": "already_done", "detail": "This candidate is no longer in your account."}
        if confirm_name.strip() != row["name"]:
            return {"status": "refused", "detail": f"Type the candidate's name exactly ({row['name']}) to confirm."}
        token = acquire_discovery_lock(space, profile_id, "delete_candidate")
        if token is None:
            return {"status": "refused", "detail": "A search or recheck for this candidate is running; nothing was "
                                                   "removed. Try again when it has finished."}
        try:
            pre = self.reset_preview(profile_id)
            if pre["blocked"] and "search for this profile is running" not in pre["blocked"]:
                extra = (" If a preparation was interrupted, open the job and recover it first (or wait 15 minutes "
                         "for an unsettled request to be recorded)." if "settled" in pre["blocked"] else "")
                return {"status": "refused", "detail": pre["blocked"][:1].upper() + pre["blocked"][1:]
                                                       + "; nothing was removed." + extra}
            closed = []
            cur = self._current_session(space, profile_id)
            if cur["journey"] is not None and cur["closed"] is None:
                c_, why = self._close_locked(space, profile_id, cur["journey"]["journey_id"],
                                             "closed because the candidate was deleted", request_id)
                if c_ is None:
                    return {"status": "refused", "detail": why + "; nothing was removed."}
                closed.append(cur["journey"]["journey_id"])
            return space.delete_profile(profile_id, request_id=request_id, by=self.account().username,
                                        closed_journeys=closed)
        finally:
            release_discovery_lock(space, profile_id, token)

    def demo_reset_preview(self) -> dict[str, Any]:
        """What "Reset all demo candidates" would do, and whether active work blocks it (no change)."""
        from aiapply.candidates import list_candidates
        space = self._space()
        here = {p["profile_id"]: p for p in space.profiles() if p["kind"] == "synthetic"}
        demos = []
        for c in list_candidates():
            row = here.get(c.candidate_id)
            pre = self.reset_preview(c.candidate_id) if row else None
            demos.append({"profile_id": c.candidate_id, "name": c.name, "present": row is not None,
                          "blocked": (pre or {}).get("blocked") or "",
                          "rows": (pre or {}).get("rows"), "files": (pre or {}).get("files", 0)})
        blocked = [f"{d['name']}: {d['blocked']}" for d in demos if d["blocked"]]
        return {"demos": demos, "blocked": blocked}

    def reset_all_demos(self, *, request_id: str) -> dict[str, Any]:
        """Return every bundled demo candidate to a fresh start: restore deleted ones, return the others to their
        original content, and clear all their activity. Uploaded candidates, other accounts, spending records, limits
        and the counter baseline are untouched. Refused as a whole while any demo has active work; every demo's lock
        is held during the reset, so nothing new starts for them meanwhile. Repeat-safe."""
        from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
        from aiapply.candidates import list_candidates
        space = self._space()
        pre = self.demo_reset_preview()
        if any(d["blocked"] and "search for this profile is running" not in d["blocked"] for d in pre["demos"]):
            return {"status": "refused", "detail": "Not reset; nothing was changed: " + "; ".join(pre["blocked"])}
        held: list[tuple[str, str]] = []
        try:
            for d in pre["demos"]:
                if not d["present"]:
                    continue
                tok = acquire_discovery_lock(space, d["profile_id"], "reset_all_demos")
                if tok is None:
                    return {"status": "refused", "detail": f"A search for {d['name']} is running; nothing was changed."}
                held.append((d["profile_id"], tok))
            for d in pre["demos"]:  # re-check with every lock held: no new work can have started since
                if d["present"]:
                    p2 = self.reset_preview(d["profile_id"])
                    if p2["blocked"] and "search for this profile is running" not in p2["blocked"]:
                        return {"status": "refused", "detail": f"{d['name']}: {p2['blocked']}; nothing was changed."}
            done = []
            for c in list_candidates():
                pid = c.candidate_id
                if space.profile_row(pid) is None:
                    space.restore_builtin(pid)
                    done.append({"profile_id": pid, "name": c.name, "action": "restored"})
                    continue
                cur = self._current_session(space, pid)
                if cur["journey"] is not None and cur["closed"] is None:
                    self._close_locked(space, pid, cur["journey"]["journey_id"],
                                       "closed by Reset all demo candidates", f"{request_id}-{pid}")
                space.purge(pid, "all", request_id=f"{request_id}-{pid}", by=self.account().username,
                            closed_journeys=[])
                changed = space.reset_builtin_content(pid)
                done.append({"profile_id": pid, "name": c.name,
                             "action": "reset" + (" and returned to its original content" if changed else "")})
            return {"status": "reset", "demos": done, "selected": space.BUILTIN_DEMO}
        finally:
            for pid, tok in held:
                release_discovery_lock(space, pid, tok)

    def restore_demo_profile(self) -> dict[str, Any]:
        """Restore the bundled Samwise Gamgee demonstration profile into this account (profile only; no model call)."""
        return self._space().restore_builtin()

    def name_available(self, name: str) -> str | None:
        return self._space().name_available(name)

    def create_profile(self, name: str, text: str, filename: str, original: str | None = None,
                       ingest: dict | None = None) -> str:
        return self._space().create_profile(name, text, filename, original, ingest)

    def update_profile(self, profile_id: str, text: str, filename: str, original: str | None = None,
                       ingest: dict | None = None) -> dict[str, Any]:
        return self._space().update_profile(profile_id, text, filename, original, ingest)

    def upload_source(self, profile_id: str, version: str) -> dict[str, Any] | None:
        return self._space().upload_source(profile_id, version)

    def rename_profile(self, profile_id: str, name: str) -> None:
        self._space().rename_profile(profile_id, name)

    # --- spending ------------------------------------------------------------------------------

    def spending(self, profile_id: str | None = None) -> dict[str, Any]:
        acct = self.account()
        return {"account": self.ledger.total(acct.account_id), "account_allowance": acct.allowance_usd,
                "application": self.ledger.total(), "application_allowance": self.app.global_allowance_usd(),
                "paid_enabled": self.app.paid_enabled()}

    def preview_search(self) -> dict[str, Any]:
        acct = self.account()
        return self.ledger.preview(acct.account_id, journey_cap=JOURNEY_CAP_USD, phase_cap=DISCOVERY_SHARE_USD)

    def preview_preparation(self, profile_id: str, search_run_id: str) -> dict[str, Any]:
        space = self._space()
        journey, kind = self._prep_journey(space, profile_id, search_run_id, open_new=False)
        acct = space.account
        if journey is None:
            out = self.ledger.preview(acct.account_id, journey_cap=ADDITIONAL_PREPARATION_CAP_USD)
            out["policy"] = ("A package from this search was already prepared, so this one starts a new preparation "
                             f"allowance of ${ADDITIONAL_PREPARATION_CAP_USD:.2f}. The completed search is not charged "
                             "again, and account and application balances still apply.")
        else:
            out = {**self.ledger.available(acct.account_id, journey["journey_id"], "preparation"),
                   "paid_enabled": self.app.paid_enabled()}
            out["policy"] = (f"This uses what remains of the search's ${journey['cap_usd']:.2f} allowance "
                             "(one search plus one package).")
        return out

    def preview_preparation_for(self, profile_id: str, search_dir: str) -> dict[str, Any]:
        """The limit ``prepare`` would actually use for a job found in ``search_dir`` (its own search's allowance, or a
        new $0.25 allowance once a package from that search exists). Live 2026-12-01: the label used the latest
        search instead of the job's own and showed $0.30 where a different limit applied."""
        from aiapply.workspace import load_search
        space = self._space()
        sd = Path(search_dir)
        if not space.contains(sd):
            raise PermissionError("that search is not part of this account")
        res = load_search(sd)["results"]
        out = self.preview_preparation(profile_id, res.get("reassessment_of") or res["run_id"])
        out["limit_kind"] = "further_application" if "new preparation allowance" in out.get("policy", "") else \
            "search_and_application"
        return out

    def _prep_journey(self, space: AccountSpace, profile_id: str, search_run_id: str, *, open_new: bool):
        """The search's journey until a package from it is queued; afterwards a new additional-preparation journey."""
        j = self.ledger.search_journey(space.account.account_id, search_run_id)
        if j is not None:
            used = [r for r in space.runs(profile_id, kind="preparation") if r.get("journey_id") == j["journey_id"]
                    and r["status"] in ("queued", "deleted")]
            if not used:
                return j, "search"
        if not open_new:
            return None, "additional_preparation"
        jid = self.ledger.open_journey(space.account.account_id, profile_id, "additional_preparation",
                                       cap_usd=ADDITIONAL_PREPARATION_CAP_USD, search_run_id=search_run_id,
                                       note="preparing a further job from an existing search")
        return self.ledger.journey(jid), "additional_preparation"

    # --- discovery --------------------------------------------------------------------------------

    def _hooks(self, space: AccountSpace, cand, asked_by: str, run_id: str) -> dict[str, Any]:
        mem = MemoryStore(space)
        pid, ver = cand.candidate_id, cand.profile.version

        def ask(posting_id, question, requirement, posting):
            return mem.record_question(pid, posting_id, requirement=requirement, question=question, asked_by=asked_by,
                                       run_id=run_id, profile_version=ver, title=posting.title, employer=posting.employer)
        hooks = {"memory": lambda posting_id: mem.applicable(pid, posting_id, ver), "ask_hook": ask,
                 # candidate-provided additional evidence (saved answers), a snapshot per job, for both agents
                 "additional_evidence": lambda posting_id, text="": mem.additional_evidence(pid, posting_id, text)}
        if asked_by == "scout":
            hooks["search_preferences"] = self.app.setting("search_preferences", DEFAULT_SEARCH_PREFERENCES)
        if asked_by == "preparer":
            hooks["require_plan"] = True  # the model's evidence selection is recorded and must match the citations
        return hooks

    def _record_memory_uses(self, space: AccountSpace, run_id: str, events: list[dict[str, Any]]) -> None:
        mem = MemoryStore(space)
        for e in events:
            if e.get("kind") == "memory_retrieval" and e.get("memory_ids"):
                mem.record_use(e["memory_ids"], run_id, e.get("agent"), e.get("seq"), e.get("supplied"))

    def active_match_count(self, profile_id: str) -> int:
        try:
            return sum(is_active_match(r) for r in self.rows(profile_id)["rows"])
        except (OSError, ValueError, KeyError):
            return 0

    def search_target(self) -> int:
        return max(1, min(MAX_RECOMMENDATIONS, int(self.app.setting("search_target", DEFAULT_SEARCH_TARGET))))

    def find_jobs(self, profile_id: str, on_event: Callable | None = None, *, request_id: str | None = None,
                  **kw: Any) -> dict[str, Any]:
        """One paid discovery session. At most one runs per profile at a time (``discovery_locks``, in the account
        database, so it holds across reruns, tabs and restarts); ``request_id`` makes one click start at most one
        session (a repeated click or rerun with the same ID is refused before anything is charged)."""
        from aiapply.accountspace import acquire_discovery_lock, claim_request, release_discovery_lock
        space = self._space()
        focus = kw.get("focus")
        kind = "reassessment" if focus and not focus.get("continuation") else ("continuation" if focus else "search")
        if request_id and not claim_request(space, request_id, profile_id, kind):
            return {"status": "refused", "requests": 0,
                    "detail": "This paid action was already started (a repeated click or a page refresh); nothing new "
                              "was started or charged."}
        token = acquire_discovery_lock(space, profile_id, kind)
        if token is None:
            return {"status": "refused", "requests": 0,
                    "detail": "A search for this profile is already running; nothing new was started or charged."}
        try:
            if focus is None or focus.get("continuation"):
                active = self.active_match_count(profile_id)
                if active >= self.search_target():
                    return {"status": "refused", "requests": 0,
                            "detail": f"You already have {active} active matches (the list target is "
                                      f"{self.search_target()}), so no search is needed; nothing was started or charged."}
            if focus is None:
                cur = self._current_session(space, profile_id)
                if cur["journey"] is not None and cur["closed"] is None:
                    if not cur["journey"].get("search_run_id"):  # opened, nothing searched yet: search in it
                        return self._find_jobs(profile_id, on_event, journey_id=cur["journey"]["journey_id"], **kw)
                    # A new paid session only through start_new_session (explicit, confirmed, closes this one first).
                    return {"status": "refused", "requests": 0,
                            "detail": "This profile's current search session is still open. End it and start a new "
                                      "session explicitly (its spending and unused allowance are shown first); "
                                      "nothing was started or charged."}
            return self._find_jobs(profile_id, on_event, **kw)
        finally:
            release_discovery_lock(space, profile_id, token)

    # --- ending a discovery session and starting a new one (UI and operator command use these) -----------------

    def _current_session(self, space: AccountSpace, profile_id: str) -> dict[str, Any]:
        """The profile's current discovery session: the latest opened session (a search journey), which may not have
        run a search yet; ``search`` is the latest search run (the Jobs list's base)."""
        base = (space.runs(profile_id, kind="search") or [None])[0]
        journey = self.ledger.latest_search_journey(space.account.account_id, profile_id)
        if journey is None and base is not None:
            journey = self.ledger.search_journey(space.account.account_id, base["run_id"])
        closed = self.ledger.discovery_closure(journey["journey_id"]) if journey else None
        return {"search": base, "journey": journey, "closed": closed}

    def session_summary(self, profile_id: str) -> dict[str, Any]:
        """What the confirmation shows before a session is ended (no model call, no write)."""
        from aiapply.accountspace import discovery_lock
        space = self._space()
        cur = self._current_session(space, profile_id)
        preview = self.preview_search()
        out: dict[str, Any] = {"search_run_id": cur["search"]["run_id"] if cur["search"] else None,
                               "journey_id": cur["journey"]["journey_id"] if cur["journey"] else None,
                               "closed": cur["closed"], "running": discovery_lock(space, profile_id) is not None,
                               "new_session_max_usd": round(min(preview["available"], DISCOVERY_SHARE_USD), 6),
                               "account_available_usd": preview["account"],
                               "application_available_usd": preview["application"]}
        if cur["journey"] is not None:
            out.update(self.ledger.discovery_session(space.account.account_id, cur["journey"]["journey_id"],
                                                     DISCOVERY_SHARE_USD))
            out["closed"] = cur["closed"]
        last = None
        if cur["search"] is not None:
            chain = [cur["search"]] + sorted((r for r in space.runs(profile_id, kind="continuation")
                                              if r["search_run_id"] == cur["search"]["run_id"]),
                                             key=lambda r: r["started_at"])
            d = space.run_dir(chain[-1])
            if d and (d / "results.json").exists():
                last = json.loads((d / "results.json").read_text(encoding="utf-8"))["outcome"]
        out["last_stop_category"] = (last or {}).get("stop_category")
        out["last_stop_detail"] = (last or {}).get("detail") or (last or {}).get("stop_reason")
        rows = self.rows(profile_id)["rows"] if cur["search"] else []
        out["retained"] = {"assessed": len(rows),
                           "matches": sum(is_active_match(r) for r in rows),
                           "waiting_on_answers": sum(r["current_disposition"] == "needs_answer" or bool(r.get("paused"))
                                                     for r in rows),
                           "held": sum(r["current_disposition"] == "held" for r in rows)}
        out["can_close"] = (cur["journey"] is not None and cur["closed"] is None and not out["running"]
                            and not out.get("open_reservations"))
        out["can_start"] = (not out["running"] and not out.get("open_reservations") and out["new_session_max_usd"] > 0
                            and not runtime_problems(self.app))
        return out

    def _close_locked(self, space: AccountSpace, profile_id: str, expected_journey_id: str | None, reason: str,
                      request_id: str | None) -> tuple[dict[str, Any] | None, str]:
        cur = self._current_session(space, profile_id)
        if cur["journey"] is None:
            return None, "there is no search session to close"
        if expected_journey_id is not None and cur["journey"]["journey_id"] != expected_journey_id:
            return None, "the current search session changed since this was confirmed; nothing was closed"
        if cur["closed"] is not None:
            return cur["closed"], ""
        last = self.session_summary(profile_id)
        stop = " ".join(x for x in (last.get("last_stop_category") or "", last.get("last_stop_detail") or "") if x)
        return self.ledger.close_discovery(space.account.account_id, cur["journey"]["journey_id"],
                                           phase_cap=DISCOVERY_SHARE_USD, reason=reason,
                                           closed_by=self.account().username, last_stop=stop, request_id=request_id)

    def close_discovery_session(self, profile_id: str, *, request_id: str, expected_journey_id: str,
                                reason: str = "ended by the user") -> dict[str, Any]:
        """End the current idle discovery session (no model call). Its charges stay as recorded; the unused part of
        its discovery allowance is recorded as unused (not spending, not transferred). Refused while a search of this
        profile is running or a request is unresolved, for a repeated request ID, or when the session changed."""
        from aiapply.accountspace import acquire_discovery_lock, claim_request, release_discovery_lock
        space = self._space()
        if not claim_request(space, request_id, profile_id, "close_session"):
            return {"status": "refused", "detail": "This action was already submitted; nothing new was done."}
        token = acquire_discovery_lock(space, profile_id, "close_session")
        if token is None:
            return {"status": "refused", "detail": "A search for this profile is running; its session cannot be "
                                                   "closed underneath it."}
        try:
            closed, why = self._close_locked(space, profile_id, expected_journey_id, reason, request_id)
        finally:
            release_discovery_lock(space, profile_id, token)
        return {"status": "closed", "closure": closed} if closed else {"status": "refused", "detail": why}

    def open_session(self, profile_id: str, *, request_id: str, expected_journey_id: str | None,
                     reason: str = "ended by the user to open a new session") -> dict[str, Any]:
        """Close the current discovery session (if open; its unused allowance is recorded as unused, nothing spent,
        moved or refunded) and open a new normal session. No model call, no job-board request, no search: the work
        to run in it is chosen afterwards (Find jobs, or rechecking an answered job). A repeated request ID, a running
        search or an unresolved request is refused before anything changes."""
        from aiapply.accountspace import acquire_discovery_lock, claim_request, release_discovery_lock
        space = self._space()
        space._require_profile(profile_id)
        if not claim_request(space, request_id, profile_id, "open_session"):
            return {"status": "refused", "detail": "This action was already submitted; nothing new was opened."}
        token = acquire_discovery_lock(space, profile_id, "open_session")
        if token is None:
            return {"status": "refused", "detail": "A search for this profile is running; no session was opened."}
        try:
            closure = None
            cur = self._current_session(space, profile_id)
            if cur["journey"] is not None and cur["closed"] is None:
                if cur["journey"].get("search_run_id") is None and not self.ledger.journey_summary(
                        cur["journey"]["journey_id"]).get("phases"):
                    return {"status": "already_open", "journey_id": cur["journey"]["journey_id"],
                            "detail": "A new session is already open and unused."}
                closure, why = self._close_locked(space, profile_id, expected_journey_id, reason, request_id)
                if closure is None:
                    return {"status": "refused", "detail": why + "; no session was opened."}
            jid = self.ledger.open_journey(space.account.account_id, profile_id, "search",
                                           note=f"opened by {self.account().username}")
            return {"status": "opened", "journey_id": jid, "closed_session": closure}
        finally:
            release_discovery_lock(space, profile_id, token)

    def start_new_session(self, profile_id: str, on_event: Callable | None = None, *, request_id: str,
                          expected_journey_id: str | None, reason: str = "ended by the user to start a new session",
                          run_cap: float | None = None) -> dict[str, Any]:
        """The one route to a new paid discovery session once a search exists: under one discovery lock, close the
        current session (if still open; the confirmed journey must still be current), then start a new session that
        reuses all saved progress. A repeated request ID starts nothing; a running search or an unresolved request
        refuses before anything is closed or charged."""
        from aiapply.accountspace import acquire_discovery_lock, claim_request, release_discovery_lock
        space = self._space()
        if not claim_request(space, request_id, profile_id, "new_session"):
            return {"status": "refused", "requests": 0,
                    "detail": "This paid action was already started (a repeated click or a page refresh); nothing new "
                              "was started or charged."}
        token = acquire_discovery_lock(space, profile_id, "new_session")
        if token is None:
            return {"status": "refused", "requests": 0,
                    "detail": "A search for this profile is already running; nothing new was started or charged."}
        try:
            closure = None
            cur = self._current_session(space, profile_id)
            if cur["journey"] is not None and cur["closed"] is None:
                closure, why = self._close_locked(space, profile_id, expected_journey_id, reason, request_id)
                if closure is None:
                    return {"status": "refused", "requests": 0, "detail": why + "; nothing new was started or charged."}
            active = self.active_match_count(profile_id)
            if active >= self.search_target():
                return {"status": "refused", "requests": 0, "closed_session": closure,
                        "detail": f"You already have {active} active matches, so no new search was started or charged."}
            # the same steps as opening a session and then choosing to search in it
            jid = self.ledger.open_journey(space.account.account_id, profile_id, "search",
                                           note=f"opened by {self.account().username} to search")
            out = self._find_jobs(profile_id, on_event, run_cap=run_cap, journey_id=jid)
            out["closed_session"] = closure
            return out
        finally:
            release_discovery_lock(space, profile_id, token)

    def _find_jobs(self, profile_id: str, on_event: Callable | None = None, *, employers: list[str] | None = None,
                   focus: dict[str, Any] | None = None, journey_cap: float = JOURNEY_CAP_USD,
                   discovery_cap: float = DISCOVERY_SHARE_USD, max_recommendations: int | None = None,
                   run_cap: float | None = None,
                   refresh_listings: bool = False, journey_id: str | None = None) -> dict[str, Any]:
        """Run the Scout over the configured job boards. Without ``focus`` and with no earlier progress: the first
        search, in a new $0.50 journey. Without ``focus`` but with earlier progress: an explicitly started new paid
        session (new journey) that REUSES that progress. With ``focus["continuation"]``: a continuation inside the
        existing journey. With another ``focus``: a reassessment of one paused job.

        Every board is fetched first (cached, concurrent, no model call) and ranked locally into a candidate pool;
        if no board can be read, nothing is charged and the reason is reported."""
        from aiapply.sources.pool import CandidatePool, prefetch
        from aiapply.workspace import run_discovery
        space = self._space()
        cand = space.candidate(profile_id)
        problems = runtime_problems(self.app)
        if problems:
            raise ConfigProblem(" ".join(problems))
        continuation = bool(focus and focus.get("continuation"))
        target = (focus.get("target") if continuation else None) or max_recommendations or self.search_target()
        employers = employers or (focus["employers"] if focus and not continuation else live_employers())
        sources, _client = make_sources(employers)
        employers = [e for e in employers if sources.has(e)] or list(sources.by_name)
        pool = board_status = None
        listings: list[dict[str, Any]] | None = None
        if not focus or continuation:
            board_status = prefetch(sources, self.app.root / "cache" / "boards", employers=employers,
                                    refresh=refresh_listings)
            if not any(b.ok for b in board_status):
                raise ConfigProblem("No job board could be read right now, so nothing was searched or charged: "
                                    + "; ".join(f"{b.employer}: {b.error}" for b in board_status[:4]))
            # the initial eligible listing pool this search starts from (already fetched; no extra network), kept
            # so the rule-based discovery comparison can rank the same listings the Scout could reach
            from aiapply.sources.location import us_eligibility
            listings = [{"identity": sp.identity, "employer": name, "title": sp.title, "location": sp.location,
                         "eligibility": us_eligibility(sp.location, sp.extra)}
                        for name, fetch in sources.fetches.items() for sp in fetch.postings]
            listings = [x for x in listings if x["eligibility"] != "non_us"]
            # progress from every earlier session of this profile (completed, read, offered; what changed since)
            from aiapply import progress as prg
            updates = {sp.identity: sp.extra.get("updated_at") for f in sources.fetches.values() for sp in f.postings
                       if (sp.extra or {}).get("updated_at")}
            from aiapply.sources.pool import SCREENING_VERSION, candidate_groups
            prog = prg.compute(space, profile_id, cand.profile.version, memory=MemoryStore(space),
                               store=space.store(profile_id), listing_updates=updates,
                               candidate_fields=set(candidate_groups(cand.profile)))
            if prog.assessed or prog.read_undecided or prog.offered_before:
                focus = self._progress_focus(space, profile_id, prog, focus)
                continuation = True
                target = focus["target"]
            screened = prg.listing_screening(space, profile_id, cand.profile.version)
            set_aside, reopened = prg.split_title_exclusions(screened, SCREENING_VERSION)
            reopened = {p: why for p, why in reopened.items() if p not in prog.assessed}
            look_first = ({p for p, v in screened.items() if v["verdict"] in ("investigate", "investigate_first")}
                          | set(reopened)) - set(prog.assessed)
            if reopened and focus is not None:
                focus["note"] = (focus.get("note") or "") + (
                    f"\n{len(reopened)} listing(s) set aside by earlier title screens that ran without the candidate "
                    "summary are shown again first and need a fresh verdict.")
            # dismissed or cleared jobs stay out of discovery until restored, even when their record changed
            hidden = {d["posting_id"] for d in space.dismissed(profile_id)}
            look_first -= hidden
            pool = CandidatePool.build(sources, cand.profile, cand.role_focus,
                                       exclude=(set(focus.get("decided", ())) if continuation else set()) | set_aside
                                       | hidden,
                                       priority=(set(focus.get("priority", ())) if continuation else set()) | look_first,
                                       offered_before=focus.get("offered_before") if continuation else None)
            if continuation and focus.get("catalog_change"):  # record the boards actually searched now
                orig = focus["catalog_change"]["original_employers"]
                focus["catalog_change"].update(current_employers=employers, added=[e for e in employers if e not in orig],
                                               removed=[e for e in orig if e not in employers])
            # the ranked shortlist of already-screened, unread prospects (built from the pool just made)
            prospects = []
            if focus is not None:
                from aiapply.sources.pool import ProfileSignals
                sig = ProfileSignals.build(cand.profile, cand.role_focus)
                fy = prg.field_years(sig)
                prospects = prg.saved_prospects(screened, pool, set(prog.assessed) | set(prog.read_undecided)
                                                | set(set_aside), set(candidate_groups(cand.profile)), years=fy)
            if prospects:
                lines = []
                for i, c in enumerate(prospects, 1):
                    comp = c.components or {}
                    g = ((comp.get("occupation") or comp.get("adjacent") or ["?"])[0])
                    lines.append(f"{i}. {c.identity} | {c.title[:70]} | {c.employer} | {g}; about {fy.get(g, 0)} "
                                 "year(s) in roles of this or a neighbouring field")
                focus["note"] = (focus.get("note") or "") + (
                    "\n\nSAVED PROSPECTS (workflow facts: retained by earlier title screens, not yet read; ranked by the "
                    "rules by field and level; a title says nothing about the posting's requirements). New title "
                    "batches wait until these are read:\n" + "\n".join(lines))
                focus["saved_prospects"] = [c.identity for c in prospects]
            if continuation and not pool.candidates:
                return {"status": "refused", "detail": "no unassessed candidates remain in the configured boards; nothing "
                                                       "was charged", "remaining_candidates": 0}
        run_id = new_run_id("search")
        acct = space.account
        new_session = focus is None or bool(focus.get("new_session"))
        if new_session and journey_id:  # the session was opened first (open_session); its first search attaches to it
            jid = journey_id
            self.ledger.attach_search(jid, run_id)
        elif new_session:  # an explicit new paid session: a new search allowance; earlier spending is never reset
            pv = self.ledger.preview(acct.account_id, journey_cap=journey_cap, phase_cap=discovery_cap)
            if pv["available"] <= 0:  # refused before a session exists, so no empty session is left behind
                raise ConfigProblem("No balance is available for a search: " + json.dumps(pv))
            jid = self.ledger.open_journey(acct.account_id, profile_id, "search", cap_usd=journey_cap,
                                           search_run_id=run_id)
        else:
            jid = focus["journey_id"]
        provider = make_provider("discovery", {"profile_id": profile_id, "focus": focus, "run_id": run_id, "pool": pool,
                                               "profile_version": cand.profile.version})
        # light discovery (aiapply/scout/light.py) is the normal mode; a scripted test double may declare the older
        # detailed mode its plan was written for. The light Scout's model is the one the 2026-12-01 comparison chose.
        light = (getattr(provider, "discovery_mode", None) or self.app.setting("discovery_mode", "light")) == "light"
        from aiapply.scout.light import SCOUT_MODEL
        scout_model = self.app.setting("scout_model", SCOUT_MODEL) if light else DEFAULT_MODEL
        budget = make_budget(self.ledger, account_id=acct.account_id, journey_id=jid, run_id=run_id, phase="discovery",
                             phase_cap=discovery_cap, mode=provider.mode, model=scout_model, run_cap=run_cap)
        if budget is None:
            raise ConfigProblem("No balance is available for a search: "
                                + json.dumps(self.ledger.available(acct.account_id, jid, "discovery", discovery_cap)))
        extra = {"preference_note": preference_note(self.app.setting("search_preferences", DEFAULT_SEARCH_PREFERENCES))}
        if focus and not continuation:
            extra.update(focus_postings=[focus["posting_id"]], opening_note=focus["note"])
        elif continuation:
            extra.update(opening_note=focus["note"])
        kind = "search" if new_session else ("continuation" if continuation else "reassessment")
        res = run_discovery(cand, provider, store=space.store(profile_id), sources=sources, employers=employers,
                            model=scout_model,
                            out_root=space.runs_root, max_results=1 if focus and not continuation else target,
                            max_steps=REASSESS_MAX_STEPS if focus and not continuation else DISCOVERY_MAX_STEPS,
                            on_event=on_event, budget=budget, us_only=True,
                            hooks={**self._hooks(space, cand, "scout", run_id), "light": light,
                                   **({"prior_snapshots": focus.get("prior_snapshots") or {},
                                       "prior_assessments": focus.get("prior_assessments") or {},
                                       "saved_prospects": list(focus.get("saved_prospects") or [])}
                                      if continuation else
                                      {"prior_snapshots": focus.get("prior_snapshots") or {}, "targeted": True,
                                       "prior_assessments": focus.get("prior_assessments") or {},
                                       "supplied_read": set((focus.get("prior_snapshots") or {}))} if focus else {})},
                            scenario_extra=extra, run_id=run_id, pool=pool, board_status=board_status,
                            pool_decided=set(focus.get("decided", ())) if continuation else None,
                            context={"account_journey": jid, "provider_mode": provider.mode, "run_kind": kind,
                                     "reassessment_of": focus.get("search_run_id") if focus else None,
                                     "limit_source": getattr(budget, "limit_source", None),
                                     "limit_label": getattr(budget, "limit_label", None),
                                     "run_cap_usd": run_cap, "discovery_cap_usd": discovery_cap,
                                     **({"catalog_change": focus.get("catalog_change")} if continuation else {})})
        self._record_memory_uses(space, run_id, res.trace["timeline"])
        if focus and focus.get("stale"):  # a reassessment after a change replaces the earlier assessment in the Jobs view
            rp = Path(res.out_dir) / "results.json"
            data = json.loads(rp.read_text(encoding="utf-8"))
            for r in data["results"]:
                if r["posting_id"] in focus["stale"]:
                    r["reassessed_after_change"] = focus["stale"][r["posting_id"]]
            rp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        space.record_run(run_id, profile_id, kind, status=res.status, dir=res.out_dir,
                         detail=res.detail or res.stop_reason, journey_id=jid, mode=provider.mode,
                         search_run_id=None if new_session else (focus.get("search_run_id") if focus else None),
                         profile_version=cand.profile.version,
                         posting_id=focus.get("posting_id") if focus and not continuation else None,
                         title=focus.get("title") if focus else None, employer=focus.get("employer") if focus else None)
        from aiapply.baseline import write_discovery_comparison
        if listings is not None:
            (Path(res.out_dir) / "listing_pool.json").write_text(json.dumps(
                {"listings": listings, "note": "initial eligible (U.S. or unknown location) listings available to this "
                                               "search, as fetched; titles and locations only"}, ensure_ascii=False),
                encoding="utf-8", newline="\n")
        if listings is not None and locals().get("reopened"):
            (Path(res.out_dir) / "reopened_title_exclusions.json").write_text(json.dumps(
                {"note": "title-level exclusions screened again (not job decisions)", "reopened": reopened},
                indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        write_discovery_comparison(cand.profile, Path(res.out_dir), listings)  # zero model calls; once per search
        o = res.trace["outcome"]
        return {"run_id": run_id, "status": res.status, "stop_reason": res.stop_reason, "detail": res.detail,
                "counts": o.get("counts"), "journey_id": jid, "stop_category": o.get("stop_category"),
                "remaining_candidates": o.get("remaining_candidates"), "target": target,
                "spent": self.ledger.journey_summary(jid), "mode": provider.mode}

    # --- continuing a search ----------------------------------------------------------------------------

    def search_overview(self, profile_id: str) -> dict[str, Any] | None:
        """The current search's outcome for the Jobs page (no model call): matches, employers, stop reason, and
        whether an explicit "Continue search" is possible."""
        space = self._space()
        data = self.rows(profile_id)
        base = data["search"]
        if base is None:
            return None
        chain = [base] + sorted((r for r in space.runs(profile_id, kind="continuation") if r["search_run_id"] == base["run_id"]),
                                key=lambda r: r["started_at"])
        last = chain[-1]
        d = space.run_dir(last)
        outcome = json.loads((d / "results.json").read_text(encoding="utf-8"))["outcome"] if d else {}
        recs = [r for r in data["rows"] if is_active_match(r)]  # current, active (not prepared/dismissed/paused)
        target = self.search_target()
        journey = self.ledger.search_journey(space.account.account_id, base["run_id"])
        avail = 0.0
        if journey is not None:
            avail = self.ledger.available(space.account.account_id, journey["journey_id"], "discovery",
                                          DISCOVERY_SHARE_USD)["available"]
        remaining = outcome.get("remaining_candidates")
        # A search made before the candidate pool existed records no remaining count: whether candidates remain is
        # known only after the boards are fetched again (no model call); continuing is refused then, before any
        # spend, if nothing is left.
        legacy = "stop_category" not in outcome
        stop = outcome.get("stop_category") or {"search_finished": "model_finished",
                                                "search_complete": "target_reached"}.get(outcome.get("status"),
                                                                                         outcome.get("stop_reason"))
        closed = self.ledger.discovery_closure(journey["journey_id"]) if journey is not None else None
        can = ((remaining or 0) > 0 or legacy) and len(recs) < target and avail > 0 and closed is None and \
            stop not in ("target_reached", "paid_execution_off") and not runtime_problems(self.app)
        from aiapply import progress as prg
        prog = prg.compute(space, profile_id, space.candidate(profile_id).profile.version, memory=MemoryStore(space))
        waiting = sum(r["current_disposition"] == "needs_answer" or bool(r.get("paused")) for r in data["rows"])
        held = sum(r["current_disposition"] == "held" for r in data["rows"])
        # What the Find jobs card offers (no model call here): continue inside the remaining allowance while any is
        # left, and, always as a separate explicit choice, ending this session and starting a new one
        # (start_new_session); with nothing left (or the session closed) only the new session.
        cur = self._current_session(space, profile_id)
        fresh = cur["journey"] is not None and cur["closed"] is None and not cur["journey"].get("search_run_id")
        if fresh:  # a session opened without a search yet: its own balance, and searching runs in it
            avail = self.ledger.available(space.account.account_id, cur["journey"]["journey_id"], "discovery",
                                          DISCOVERY_SHARE_USD)["available"]
            can = False
        if len(recs) >= target:
            next_action = "target_reached"
        elif runtime_problems(self.app):
            next_action = "unavailable"
        elif fresh:
            next_action = "search_in_session"
        elif can:
            next_action = "continue"
        else:
            next_action = "new_session"
        druns = prg.discovery_runs(space, profile_id)
        kinds = {k: sum(1 for r in druns if r["kind"] == k) for k in ("search", "continuation", "reassessment")}
        budgets = sorted({r["journey_id"] for r in druns if r.get("journey_id")})
        spent = 0.0
        for j in budgets:
            for ph in self.ledger.journey_summary(j)["phases"]:
                if ph["phase"] == "discovery":
                    spent += ph["charged_usd"] + ph["uncertain_usd"]
        progress = {"version": prg.PROGRESS_VERSION, "sessions": len(druns), "run_kinds": kinds,
                    "budgets": len(budgets), "discovery_spent_usd": round(spent, 6),
                    "assessed": len(prog.assessed), "reusable": len(prog.reusable), "stale": len(prog.stale),
                    "read_undecided": len(prog.read_undecided), "offered_not_assessed": len(prog.offered_before),
                    "waiting_on_answers": waiting, "held": held, "older_policy": len(prog.older_policy)}
        return {"search": base, "runs": [r["run_id"] for r in chain], "matches": len(recs),
                "wanted": max(0, target - len(recs)),
                "progress": progress, "next_action": next_action, "session_closed": closed,
                "employers": len({r["employer"] for r in recs}), "target": target, "assessed": len(data["rows"]),
                "stop_category": stop, "remaining_candidates": remaining, "legacy_search": legacy,
                "discovery_available_usd": avail, "can_continue": can, "outcome": outcome,
                "coverage": outcome.get("coverage"), "batches": outcome.get("batches")}

    def continue_search(self, profile_id: str, on_event: Callable | None = None,
                        max_additional_usd: float | None = None, request_id: str | None = None) -> dict[str, Any]:
        """Explicit, paid: the Scout continues the same search from candidates not yet assessed, inside the same
        journey (the $0.25 search share and $0.50 journey keep counting; nothing is reset). ``max_additional_usd``
        further caps this continuation's own spend."""
        space = self._space()
        ov = self.search_overview(profile_id)
        if ov is None:
            return {"status": "refused", "detail": "no search to continue"}
        if not ov["can_continue"]:
            return {"status": "refused", "detail": "this search cannot be continued (target reached, no candidates "
                                                   "left, or no search balance left)"}
        journey = self.ledger.search_journey(space.account.account_id, ov["search"]["run_id"])
        base_trace = json.loads((space.run_dir(ov["search"]) / "trace.json").read_text(encoding="utf-8"))
        original = base_trace.get("scenario", {}).get("configured_employers", [])
        current = live_employers()
        change = {"original_employers": original, "current_employers": current,
                  "added": [e for e in current if e not in original], "removed": [e for e in original if e not in current],
                  "note": "The original search's coverage snapshot is unchanged in its own results.json and trace.json."}
        note = ("CONTINUED SEARCH inside the same search allowance (workflow event; you did not choose it).")
        return self.find_jobs(profile_id, on_event, request_id=request_id, focus={
            "continuation": True, "journey_id": journey["journey_id"], "search_run_id": ov["search"]["run_id"],
            "note": note, "catalog_change": change}, run_cap=max_additional_usd)

    def _progress_focus(self, space: AccountSpace, profile_id: str, prog: Any,
                        focus: dict[str, Any] | None) -> dict[str, Any]:
        """The session inputs that make a later session continue instead of starting over (aiapply/progress.py)."""
        from aiapply import progress as prg
        rows = self.rows(profile_id)["rows"]
        eligible = sum(is_active_match(r) for r in rows)
        waiting = sum(r["current_disposition"] == "needs_answer" or r.get("paused") for r in rows)
        target = max(1, self.search_target() - eligible)
        snaps = dict(prog.read_undecided)
        for pid in prog.stale:
            snap = prg.snapshot_for(space, prog, pid)
            if snap:
                snaps[pid] = snap
        stale_lines = "; ".join(f"{pid}: {why[0]}" for pid, why in list(prog.stale.items())[:5])
        note = ((focus or {}).get("note", "") + " " if focus else "") + (
            "SEARCH PROGRESS FROM EARLIER SESSIONS (workflow event; you did not choose it). "
            f"Kept and not offered again: {len(prog.reusable)} completed assessment(s) ({eligible} active eligible "
            "match(es), "
            f"{waiting} waiting on the candidate's answers, the rest skipped or held). "
            + (f"{len(prog.stale)} earlier assessment(s) need another look because something they depended on changed "
               f"({stale_lines}); they come first, and review_assessment shows the earlier record. " if prog.stale else "")
            + (f"{len(prog.read_undecided)} posting(s) were read but not decided; they come first and read_posting "
               "returns their saved text. " if prog.read_undecided else "")
            + f"Target for this session: {target} more eligible recommendation(s), to bring the candidate's active "
              f"matches to {self.search_target()}.")
        return {**(focus or {}), "continuation": True, "new_session": focus is None,
                "decided": sorted(prog.reusable), "priority": sorted(set(prog.read_undecided) | set(prog.stale)),
                "prior_snapshots": snaps, "offered_before": dict(prog.offered_before),
                "prior_assessments": prog.prior_assessments(), "stale": dict(prog.stale), "target": target,
                "note": note.strip()}

    # --- the Jobs view ------------------------------------------------------------------------------

    def latest_search(self, profile_id: str) -> dict[str, Any] | None:
        runs = self._space().runs(profile_id, kind="search")
        return runs[0] if runs else None

    def rows(self, profile_id: str, search_run_id: str | None = None) -> dict[str, Any]:
        """Every assessed job of the profile, plus its current state. Without ``search_run_id``: progress across every
        discovery session of the profile (aiapply/progress.py; the latest search is reported as ``search``). With it:
        that one search and its own continuations and reassessments (historical view)."""
        space = self._space()
        base = space.run(search_run_id) if search_run_id else (space.runs(profile_id, kind="search") or [None])[0]
        if base is None or base["profile_id"] != profile_id:
            return {"search": None, "rows": [], "counts": None}
        results = json.loads((space.run_dir(base) / "results.json").read_text(encoding="utf-8"))
        if search_run_id is None:
            from aiapply.progress import aggregate_results
            rows: dict[str, Row] = {pid: Row(r, d, run["run_id"])
                                    for pid, (r, d, run) in aggregate_results(space, profile_id).items()}
            later: list[dict[str, Any]] = []
        else:
            rows = {r["posting_id"]: Row(r, space.run_dir(base), base["run_id"]) for r in results["results"]}
            later = [r for k in ("reassessment", "continuation") for r in space.runs(profile_id, kind=k)
                     if r["search_run_id"] == base["run_id"]]
        for re_run in sorted(later, key=lambda r: (r["started_at"], r["run_id"])):
            d = space.run_dir(re_run)
            if d is None or not (d / "results.json").exists():
                continue
            for r in json.loads((d / "results.json").read_text(encoding="utf-8"))["results"]:
                prev = rows.get(r["posting_id"])
                rows[r["posting_id"]] = Row({**r, ("reassessed_in" if re_run["kind"] == "reassessment" else "found_in"):
                                             re_run["run_id"]}, d, re_run["run_id"])
                if prev is not None and re_run["kind"] == "continuation":
                    rows[r["posting_id"]] = prev  # a continuation never re-decides an assessed posting
        store, mem = space.store(profile_id), MemoryStore(space)
        dismissed = {d["posting_id"] for d in space.dismissed(profile_id)}
        returns: dict[str, dict[str, Any]] = {}
        for run in space.runs(profile_id, kind="preparation"):  # newest first: the latest attempt per posting
            if run["status"] == "returned_to_scout" and run["posting_id"] not in returns:
                returns[run["posting_id"]] = run
        flags: dict[str, list] = {}
        for fl in space.review_flags(profile_id):
            flags.setdefault(fl["posting_id"], []).append(fl)
        out = []
        ev_rows: dict[str, list[dict[str, Any]]] = {}
        for x in mem.evidence_rows(profile_id):  # with each answer's limit, version and original scope
            ev_rows.setdefault(x["posting_id"], []).append(x)
        for pid, row in rows.items():
            r = dict(row.data)
            q = store.queue_entry(pid)
            r["prepared"] = bool(q and q["package_usable"])
            r["dismissed"] = pid in dismissed
            r["paused"] = mem.is_paused(profile_id, pid)
            r["memory"] = ev_rows.get(pid, []) + [  # questions this job is linked to (shared with another job)
                {**x, "topic": x["requirement"], "restriction": "", "replaced_by": None, "legacy_scope": None,
                 "version": 0} for x in mem.for_job(profile_id, pid) if x.get("linked")]
            r["review_flags"] = flags.get(pid, [])
            r["search_dir"], r["row_run_id"] = str(row.search_dir), row.search_run_id
            self._apply_current_state(space, profile_id, r, row.search_dir)
            ret = returns.get(pid)
            if ret is not None and not any(c["kind"] == "disposition" and c["created_at"] > ret["started_at"]
                                           for c in r["corrections"]):
                # The Preparer returned this job: it is not eligible again until reviewed (a later correction or a
                # Scout reassessment decides); the reason comes from that preparation's own trace.
                d = space.run_dir(ret)
                tr = json.loads((d / "trace.json").read_text(encoding="utf-8")) if d and (d / "trace.json").exists() else {}
                back = next((e.get("return") for e in tr.get("timeline", []) if e.get("kind") == "return"), {}) or {}
                r["returned_by_preparer"] = {"run_id": ret["run_id"], "at": ret["started_at"],
                                             "reason": back.get("reason") or ret.get("detail"),
                                             "scout_after_return": (tr.get("outcome") or {}).get("scout_after_return")}
                if r["current_disposition"] == "recommended":
                    r["current_disposition"] = "held"
                    r["unresolved_mandatory"] = r["unresolved_mandatory"] + [
                        "returned by the Preparer: " + (r["returned_by_preparer"]["reason"] or "")]
            out.append(r)
        return {"search": base, "rows": out, "counts": results["outcome"].get("counts"),
                "outcome": results["outcome"]}

    def recommendations(self, profile_id: str, search_run_id: str | None = None) -> list[dict[str, Any]]:
        """Recommended, not dismissed, not prepared, not paused, in the Scout's order (prepared/dismissed ones leave
        the list, so the next assessed match fills the slot)."""
        data = self.rows(profile_id, search_run_id)
        return [r for r in data["rows"] if r["current_disposition"] == "recommended" and not r["prepared"]
                and not r["dismissed"] and not r["paused"]]

    @staticmethod
    def _apply_current_state(space: AccountSpace, profile_id: str, r: dict[str, Any], search_dir: Path) -> None:
        """The historical disposition stays in r["disposition"]; r["current_disposition"] applies later corrections and
        the consistency rule (an unresolved hard requirement is never a normal eligible recommendation)."""
        from aiapply.scout.requirements import current_state
        reqs, unassessed, text, brief_flags = [], [], None, {}
        if r.get("brief_file") and (Path(search_dir) / r["brief_file"]).exists():
            entry = json.loads((Path(search_dir) / r["brief_file"]).read_text(encoding="utf-8"))
            brief = entry.get("brief") or {}
            if brief.get("assessment_level") == "discovery":
                Workspace._apply_discovery_state(space, profile_id, r, brief)
                return
            brief_flags = {"requirements_not_identified": brief.get("requirements_not_identified")}
            reqs, unassessed = brief.get("requirements") or [], brief.get("unassessed_requirements") or []
            text = (entry.get("posting_snapshot") or {}).get("text")  # re-read with the walk the display uses
        elif r.get("assessment_level") == "discovery":  # a light skip: nothing to re-read
            Workspace._apply_discovery_state(space, profile_id, r, {})
            return
        reqs = _without_deleted_answers(space, profile_id, reqs)
        st = current_state(r["disposition"], reqs, unassessed, space.corrections(profile_id, r["posting_id"]), text)
        if brief_flags.get("requirements_not_identified") and st["current_disposition"] == "recommended":
            # the posting's requirements could not be identified, so a person reviews it before it is a match
            st["current_disposition"] = "held"
            st["unresolved"] = st["unresolved"] + ["the posting's requirements could not be identified; needs your review"]
        r["current_disposition"] = st["current_disposition"]
        r["unresolved_mandatory"] = st["unresolved"]
        r["effective_requirements"] = st["requirements"]
        r["corrections"] = st["corrections"]
        r["review_lines"] = st["review"]
        r["fit_gaps"] = st["gaps"]
        r["to_confirm"] = st["to_confirm"]

    @staticmethod
    def _apply_discovery_state(space: AccountSpace, profile_id: str, r: dict[str, Any], brief: dict[str, Any]) -> None:
        """A light discovery result (discovery-2026-12-01): its current state is the Scout's decision plus recorded
        disposition corrections (including an answer applied to a saved condition); requirements were not checked one
        by one, so none are listed as met or unresolved here. Preparation does the detailed check."""
        corr = space.corrections(profile_id, r["posting_id"])
        disp = [c for c in corr if c["kind"] == "disposition"]
        current = disp[-1]["disposition"] if disp else r["disposition"]
        others = list(brief.get("other_blockers") or [])
        if current == "recommended" and others:
            current = "held"
        r["current_disposition"] = current
        r["unresolved_mandatory"] = others if current == "held" else []
        r["effective_requirements"] = None
        r["corrections"] = corr
        r["review_lines"] = []
        r["fit_gaps"] = list(brief.get("gaps") or [])
        r["to_confirm"] = list(brief.get("to_confirm") or [])
        if brief.get("fit_strength") and not r.get("fit_strength"):
            r["fit_strength"] = brief["fit_strength"]
        r["assessment_level"] = "discovery"
        r["conditions_resolved"] = [c for c in brief.get("conditions_resolved") or []] + [
            {"by": c.get("source"), "note": c.get("note")} for c in disp if c.get("source", "").startswith("answer")]

    def posting(self, profile_id: str, search_run_id: str, posting_id: str) -> dict[str, Any] | None:
        """The full normalized posting text the Scout read (saved snapshot). No network, no model."""
        space = self._space()
        for r in self.rows(profile_id, search_run_id)["rows"]:
            if r["posting_id"] != posting_id:
                continue
            d = Path(r["search_dir"])
            if not space.contains(d):
                raise PermissionError("not in this account")
            if r.get("brief_file") and (d / r["brief_file"]).exists():
                snap = json.loads((d / r["brief_file"]).read_text(encoding="utf-8")).get("posting_snapshot")
                if snap:
                    return snap
            sess = d / "scout_session.json"
            if sess.exists():
                snap = json.loads(sess.read_text(encoding="utf-8")).get("posting_snapshots", {}).get(posting_id)
                if snap:
                    return snap
            try:
                from aiapply.postings import load_posting
                p = load_posting(posting_id)
                return {"posting_id": p.posting_id, "title": p.title, "employer": p.employer, "location": p.location,
                        "text": p.text, "source_label": p.source}
            except Exception:
                return None
        return None

    def brief(self, profile_id: str, row: dict[str, Any]) -> dict[str, Any] | None:
        """The Scout's saved brief for a recommended row (requirements and evidence). No model call."""
        space = self._space()
        d = Path(row.get("search_dir") or "")
        if not row.get("brief_file") or not space.contains(d) or (space.runs_root / profile_id).resolve() not in d.resolve().parents:
            return None
        p = d / row["brief_file"]
        return json.loads(p.read_text(encoding="utf-8")).get("brief") if p.exists() else None

    def dismiss(self, profile_id: str, row: dict[str, Any]) -> None:
        self._space().dismiss(profile_id, row["posting_id"], row.get("row_run_id"), row.get("title") or "",
                              row.get("employer") or "")

    def restore(self, profile_id: str, posting_id: str) -> None:
        self._space().restore(profile_id, posting_id)

    def trash(self, profile_id: str) -> list[dict[str, Any]]:
        return self._space().dismissed(profile_id)

    def job_activity(self, profile_id: str) -> list[dict[str, Any]]:
        return self._space().job_activity(profile_id)

    def reset_preview(self, profile_id: str) -> dict[str, Any]:
        """What "Reset this profile's activity" would remove, and whether it can run now (no change)."""
        from aiapply.accountspace import discovery_lock
        space = self._space()
        plan = space.reset_plan(profile_id)
        cur = self._current_session(space, profile_id)
        journeys = {r["journey_id"] for r in space.runs(profile_id) if r.get("journey_id")}
        if cur["journey"] is not None:
            journeys.add(cur["journey"]["journey_id"])
        open_res = [r for r in self.ledger.stale_reservations() if r.get("journey_id") in journeys]
        import time as _time
        space.store(profile_id)
        with space.conn() as c:
            preparing = c.execute("SELECT COUNT(*) FROM reservations WHERE candidate=? AND expires_at>?",
                                  (profile_id, _time.time())).fetchone()[0]
        from aiapply import tasks as _tasks
        preparing = preparing or any(_tasks.state(space, self.ledger, t) in ("running", "uncertain")
                                     for t in _tasks.tasks(space, profile_id))
        # The clearing actions hold their own search lock while they run and skip the "search is running" message,
        # so the preparation and open-request checks come first: they must never be hidden by that lock (INC-019).
        blocked = ("an application for this profile is being prepared" if preparing else
                   "a request of this profile is still being settled" if open_res else
                   "a search for this profile is running" if discovery_lock(space, profile_id) is not None else "")
        return {**plan, "profile_name": space.profile_row(profile_id)["name"], "blocked": blocked,
                "open_session": cur["journey"] is not None and cur["closed"] is None}

    # --- clearing controls (2026-11-30): one guard, one cleanup mechanism -----------------------------------------

    def _destructive(self, profile_id: str, request_id: str, kind: str, fn: Callable[[Any], dict[str, Any]],
                     close_session: bool = False) -> dict[str, Any]:
        """Run a clearing action once: refused while a search, a preparation or an unsettled request is active, and a
        repeated request ID does nothing. With ``close_session`` the open discovery session is closed first (its
        unused allowance recorded as unused; nothing charged, refunded or moved)."""
        from aiapply.accountspace import acquire_discovery_lock, claim_request, release_discovery_lock
        space = self._space()
        space._require_profile(profile_id)
        if not claim_request(space, request_id, profile_id, kind):
            return {"status": "already_done", "detail": "This was already done; nothing else was removed."}
        token = acquire_discovery_lock(space, profile_id, kind)
        if token is None:
            return {"status": "refused", "detail": "A search for this profile is running; nothing was removed."}
        try:
            pre = self.reset_preview(profile_id)
            if pre["blocked"] and "running" not in pre["blocked"]:
                return {"status": "refused", "detail": pre["blocked"][:1].upper() + pre["blocked"][1:]
                                                       + "; nothing was removed."}
            closed = []
            if close_session:
                cur = self._current_session(space, profile_id)
                if cur["journey"] is not None and cur["closed"] is None:
                    c_, why = self._close_locked(space, profile_id, cur["journey"]["journey_id"],
                                                 f"closed by {kind}", request_id)
                    if c_ is None:
                        return {"status": "refused", "detail": why + "; nothing was removed."}
                    closed.append(cur["journey"]["journey_id"])
            out = fn(space)
            out.setdefault("status", "done")
            out["closed_sessions"] = closed
            return out
        finally:
            release_discovery_lock(space, profile_id, token)

    def clear_all_jobs(self, profile_id: str, *, request_id: str) -> dict[str, Any]:
        """Clear the current job workspace: every match, question, held and prepared job card moves to Dismissed
        (restorable) and is not searched again until restored or its history is deleted. History, documents and
        saved answers are kept."""
        def run(space):
            data = self.rows(profile_id)
            seen = set()
            for r in data["rows"]:
                if not r.get("dismissed"):
                    space.dismiss(profile_id, r["posting_id"], r.get("row_run_id") or (data["search"] or {}).get("run_id"),
                                  r.get("title") or "", r.get("employer") or "")
                    seen.add(r["posting_id"])
            for p in self.prepared(profile_id):
                if p["identity"] not in seen:
                    space.dismiss(profile_id, p["identity"], p.get("run_id"), (p.get("run") or {}).get("title") or "",
                                  (p.get("run") or {}).get("employer") or "")
                    seen.add(p["identity"])
            return {"cleared": len(seen)}
        return self._destructive(profile_id, request_id, "clear_jobs", run)

    def delete_history_preview(self, profile_id: str, run_id: str | None = None) -> dict[str, Any]:
        """What deleting one run (or all history) removes, including linked applications and job assessments."""
        space = self._space()
        runs = space.runs(profile_id)
        if run_id is None:
            chosen = runs
        else:
            root = next((r for r in runs if r["run_id"] == run_id), None)
            chosen = [root] if root else []
            if root and root["kind"] != "preparation":  # preparations saved inside this search's folder go with it
                chosen += [r for r in runs if r["kind"] == "preparation" and r.get("search_run_id") == run_id
                           and r["run_id"] != run_id and (space.run_dir(r) and space.run_dir(root)
                                                          and space.run_dir(root) in space.run_dir(r).parents)]
        ids = {r["run_id"] for r in chosen}
        decided_elsewhere: set[str] = set()
        decided_here: set[str] = set()
        for r in runs:
            d = space.run_dir(r)
            if d is None or not (d / "results.json").exists():
                continue
            pids = {x["posting_id"] for x in json.loads((d / "results.json").read_text(encoding="utf-8")).get("results", [])}
            (decided_here if r["run_id"] in ids else decided_elsewhere).update(pids)
        apps = [r for r in chosen if r["kind"] == "preparation" and r["status"] == "queued"]
        return {"run_ids": sorted(ids), "postings": sorted(decided_here - decided_elsewhere),
                "applications": [{"title": a.get("title"), "employer": a.get("employer"), "run_id": a["run_id"]}
                                 for a in apps],
                "profile_name": space.profile_row(profile_id)["name"], "blocked": self.reset_preview(profile_id)["blocked"]}

    def delete_history(self, profile_id: str, *, request_id: str, run_id: str | None = None) -> dict[str, Any]:
        """Delete one run (with preparations saved inside it) or all of this profile's history: files, assessments,
        job states, dismissals, applications and reuse records. Saved answers stay in Memory. Spending records stay."""
        if run_id is None:
            return self._destructive(profile_id, request_id, "delete_history",
                                     lambda space: {"removed": space.purge(profile_id, "history", request_id=request_id,
                                                                           by=self.account().username,
                                                                           closed_journeys=[])},
                                     close_session=True)
        plan = self.delete_history_preview(profile_id, run_id)
        if not plan["run_ids"]:
            return {"status": "refused", "detail": "That run is not in this profile's history."}
        return self._destructive(profile_id, request_id, "delete_run",
                                 lambda space: {"removed": space.delete_runs(profile_id, plan["run_ids"],
                                                                             plan["postings"]), "plan": plan})

    def delete_all_memory(self, profile_id: str, *, request_id: str) -> dict[str, Any]:
        """Delete every question (pending or answered) and saved answer of this profile. Jobs that relied on a deleted
        answer show that as a gap or need another look; past run snapshots keep what they were given until their
        history is deleted."""
        return self._destructive(profile_id, request_id, "delete_memory",
                                 lambda space: {"removed": space.purge(profile_id, "memory", request_id=request_id,
                                                                       by=self.account().username, closed_journeys=[])})

    # --- one search action ----------------------------------------------------------------------------------

    def find_more(self, profile_id: str, on_event: Callable | None = None, *, request_id: str) -> dict[str, Any]:
        """"Find more jobs — up to $0.25": one confirmed click is one discovery session with its own $0.25 share
        (within the account and application balances), seeking up to (target - active) more matches. The previous
        session, if open, is closed first through the normal service (its unused allowance recorded, nothing charged,
        refunded or moved); all progress is reused. Never starts a second session by itself."""
        target, active = self.search_target(), self.active_match_count(profile_id)
        if active >= target:
            return {"status": "refused", "requests": 0, "list_full": True,
                    "detail": "Your list is full. Prepare or dismiss a job to make room."}
        space = self._space()
        cur = self._current_session(space, profile_id)
        if cur["journey"] is None:  # the profile's first search
            return self.find_jobs(profile_id, on_event, request_id=request_id)
        if cur["closed"] is None and not cur["journey"].get("search_run_id") and not \
                self.ledger.journey_summary(cur["journey"]["journey_id"]).get("phases"):
            return self.find_jobs(profile_id, on_event, request_id=request_id)  # an opened, unused session
        return self.start_new_session(profile_id, on_event, request_id=request_id,
                                      expected_journey_id=cur["journey"]["journey_id"] if cur["closed"] is None else None,
                                      reason="closed when you clicked Find more jobs (its unused budget is not charged)")

    def reset_profile_activity(self, profile_id: str, *, request_id: str, confirm_name: str) -> dict[str, Any]:
        """Remove this profile's jobs, assessments, questions and answers, applications, documents and run history,
        keeping the profile itself, other profiles, settings and every spending record. The open search session is
        closed first (its unused allowance is recorded as unused, nothing transferred). No model call."""
        from aiapply.accountspace import acquire_discovery_lock, release_discovery_lock
        space = self._space()
        name = space.profile_row(profile_id)["name"]
        if confirm_name.strip() != name:
            return {"status": "refused", "detail": f"Type the profile name exactly ({name}) to confirm."}
        with space.conn() as c:
            if c.execute("SELECT 1 FROM profile_resets WHERE request_id=?", (request_id,)).fetchone():
                return {"status": "already_done", "detail": "This reset was already done; nothing else was removed."}
        token = acquire_discovery_lock(space, profile_id, "reset")
        if token is None:
            return {"status": "refused", "detail": "A search for this profile is running; nothing was removed."}
        try:
            pre = self.reset_preview(profile_id)
            if pre["blocked"] and "running" not in pre["blocked"]:
                return {"status": "refused", "detail": pre["blocked"][:1].upper() + pre["blocked"][1:]
                                                       + "; nothing was removed."}
            closed = []
            cur = self._current_session(space, profile_id)
            if cur["journey"] is not None and cur["closed"] is None:
                c_, why = self._close_locked(space, profile_id, cur["journey"]["journey_id"],
                                             "closed by a reset of this profile's activity", request_id)
                if c_ is None:
                    return {"status": "refused", "detail": why + "; nothing was removed."}
                closed.append(cur["journey"]["journey_id"])
            res = space.reset_activity(profile_id, request_id=request_id, by=self.account().username,
                                       closed_journeys=closed)
        finally:
            release_discovery_lock(space, profile_id, token)
        return res

    # --- preparation ----------------------------------------------------------------------------------

    def prepare(self, profile_id: str, search_dir: str, posting_id: str, *, new_version: bool = False,
                on_event: Callable | None = None, max_additional_usd: float | None = None,
                regenerate_reason: str | None = None, run_id: str | None = None) -> dict[str, Any]:
        """``regenerate_reason`` is an explicit, intentional regeneration of a saved package whose inputs did not
        change (for example after a defect fix in the preparation code). The saved package is kept as an earlier
        version with that reason; if the new attempt does not produce a package, the earlier one becomes current
        again. Ordinary duplicate protection is unchanged: without a reason, identical inputs reopen the package."""
        from aiapply.workspace import load_search, prepare_selected, reuse_decision, text_sha, _posting_for
        space = self._space()
        sd = Path(search_dir)
        if not space.contains(sd):
            raise PermissionError("that search is not part of this account")
        cand = space.candidate(profile_id)
        store = space.store(profile_id)
        search = load_search(sd)
        row = next((r for r in search["results"]["results"] if r["posting_id"] == posting_id), None)
        cur = next((r for r in self.rows(profile_id)["rows"] if r["posting_id"] == posting_id), None) or row
        answered = bool(row and row.get("disposition") == "needs_answer" and row.get("brief_file")
                        and cur.get("current_disposition") == "recommended")  # a light question since answered
        if row is None or (row.get("disposition") != "recommended" and not answered):
            return {"status": "refused", "detail": "this job is not a current recommendation", "requests": 0}
        if "current_disposition" not in cur:
            self._apply_current_state(space, profile_id, cur, sd)
        if cur["current_disposition"] != "recommended":
            return {"status": "held" if cur["current_disposition"] == "held" else cur["current_disposition"],
                    "requests": 0,
                    "detail": "this job is not eligible to prepare: unresolved hard requirement(s): "
                              + ("; ".join(cur["unresolved_mandatory"]) or cur["current_disposition"])}
        if MemoryStore(space).is_paused(profile_id, posting_id):
            return {"status": "needs_answer", "detail": "answer the saved question for this job first", "requests": 0}
        # Reuse before anything paid (no provider is built for a reuse).
        entry = json.loads((sd / row["brief_file"]).read_text(encoding="utf-8"))
        posting, _ = _posting_for(entry)
        kind, existing, why = reuse_decision(store, posting_id, cand.profile.version,
                                             text_sha(posting.text) if posting else None,
                                             MemoryStore(space).additional_evidence(profile_id, posting_id,
                                                                                    posting.text).sha256
                                             if posting else None)
        regen = (regenerate_reason or "").strip()
        if kind == "reuse" and not regen:
            return {"status": "existing_package", "detail": why, "requests": 0, "existing": existing,
                    "spent_usd": 0.0}
        if regen and kind != "reuse":
            return {"status": "refused", "requests": 0,
                    "detail": "nothing to regenerate: there is no current package with unchanged inputs for this job"}
        problems = runtime_problems(self.app)
        if problems:
            raise ConfigProblem(" ".join(problems))
        if regen:
            return self._regenerate(space, store, existing, regen, profile_id, search_dir, posting_id,
                                    on_event=on_event, max_additional_usd=max_additional_usd)
        root_search = search["results"].get("reassessment_of") or search["results"]["run_id"]
        journey, jkind = self._prep_journey(space, profile_id, root_search, open_new=True)
        run_id = run_id or new_run_id("prep")
        provider = make_provider("preparation", {"profile_id": profile_id, "posting_id": posting_id, "run_id": run_id,
                                                 "profile_version": cand.profile.version})
        budget = make_budget(self.ledger, account_id=space.account.account_id, journey_id=journey["journey_id"],
                             run_id=run_id, phase="preparation", phase_cap=None, mode=provider.mode, model=DEFAULT_MODEL,
                             run_cap=max_additional_usd)
        if budget is None:
            raise ConfigProblem("No balance is available for this preparation: " + json.dumps(
                self.ledger.available(space.account.account_id, journey["journey_id"], "preparation")))
        client = None
        if (entry["brief"].get("source")):
            _reg, client = make_sources([entry["brief"]["employer"]])
        try:
            res = self._prepare_selected(sd, posting_id, cand, provider, store, budget, cur, space, run_id, client,
                                         on_event, new_version, journey, jkind)
        except BaseException as exc:  # INC-019: the attempt is recorded (with its partial trace) instead of vanishing
            from aiapply.workspace import safe_name
            out_dir = sd / f"prep-{safe_name(posting_id)}-{run_id}"
            space.record_run(run_id, profile_id, "preparation", status="interrupted",
                             dir=out_dir if out_dir.exists() else None, posting_id=posting_id,
                             title=row.get("title"), employer=row.get("employer"),
                             detail=f"the preparation stopped before finishing ({type(exc).__name__})",
                             search_run_id=search["results"]["run_id"], journey_id=journey["journey_id"],
                             mode=provider.mode, profile_version=cand.profile.version)
            raise
        if res.trace is not None:
            self._record_memory_uses(space, run_id, res.trace["timeline"])
        if res.out_dir is not None:
            space.record_run(run_id, profile_id, "preparation", status=res.status, dir=res.out_dir, posting_id=posting_id,
                             title=row.get("title"), employer=row.get("employer"), detail=res.detail,
                             search_run_id=search["results"]["run_id"], journey_id=journey["journey_id"],
                             mode=provider.mode, profile_version=cand.profile.version)
        return {"status": res.status, "detail": res.detail, "run_id": run_id if res.out_dir else None,
                "out_dir": str(res.out_dir) if res.out_dir else None,
                "outcome": res.trace["outcome"] if res.trace else None, "existing": res.existing,
                "requests": budget.requests_sent, "journey_id": journey["journey_id"], "journey_kind": jkind,
                "spent": self.ledger.journey_summary(journey["journey_id"]), "mode": provider.mode}

    def _prepare_selected(self, sd, posting_id, cand, provider, store, budget, cur, space, run_id, client, on_event,
                          new_version, journey, jkind):
        from aiapply.workspace import prepare_selected
        return prepare_selected(sd, posting_id, cand, provider, store=store, budget=budget,
                               effective_requirements=cur.get("effective_requirements"), preserve_search_files=True,
                               current_disposition=cur.get("current_disposition"),
                               hooks=self._hooks(space, cand, "preparer", run_id), max_reviews=MAX_REVIEWS,
                               availability_client=client, on_event=on_event, new_version=new_version, run_id=run_id,
                               context={"account_journey": journey["journey_id"], "journey_kind": jkind,
                                        "provider_mode": provider.mode},
                               compare=True, baseline_cache=space.root / "baselines",
                               # a fixed blind order only for verification doubles (tests and browser checks)
                               comparison_seed=(int(os.environ["AIAPPLY_COMPARISON_SEED"])
                                                if test_double_active() and os.environ.get("AIAPPLY_COMPARISON_SEED")
                                                else None))

    def _regenerate(self, space, store, existing, reason, profile_id, search_dir, posting_id, **kw) -> dict[str, Any]:
        """Keep the current package as an earlier version, prepare once more, and make the earlier package current
        again if the new attempt does not queue one (nothing is lost; the earlier review stays with its files)."""
        from aiapply.workspace import package_path
        old_run = existing["run_id"]
        if not store.supersede(posting_id, old_run, f"replaced by an intentional regeneration: {reason}"):
            return {"status": "refused", "requests": 0, "detail": "the saved package changed meanwhile; reload"}
        back = "the regeneration did not produce a package, so the earlier package is current again"
        try:
            out = self.prepare(profile_id, search_dir, posting_id, **kw)
        except BaseException:
            store.restore_superseded(posting_id, old_run, back)
            raise
        out["regenerated_from"] = {"run_id": old_run, "reason": reason, "package_dir": str(package_path(existing))}
        if out.get("status") != "queued":
            out["earlier_package_restored"] = store.restore_superseded(posting_id, old_run, back)
        return out

    # --- background preparation, interruption recovery (INC-019) ----------------------------------------------

    def start_preparation(self, profile_id: str, search_dir: str, posting_id: str, **kw: Any) -> dict[str, Any]:
        """Start preparing in a worker thread (independent of the browser) and return at once. The worker has its own
        short-lived server-side session for this account, revoked when it ends. A second start for the same job while
        one is running returns that run ("already_running"); nothing else is sent."""
        from aiapply import tasks
        space = self._space()
        if not space.contains(Path(search_dir)):
            raise PermissionError("that search is not part of this account")
        problems = runtime_problems(self.app)
        if problems:
            raise ConfigProblem(" ".join(problems))
        from aiapply.accountspace import discovery_lock
        if discovery_lock(space, profile_id) is not None:  # a search, reset or deletion holds this candidate
            return {"status": "refused", "detail": "a search or a clearing action for this candidate is running; "
                                                   "nothing was started"}
        cur = next((r for r in self.rows(profile_id)["rows"] if r["posting_id"] == posting_id), {})
        held = self.interruption(profile_id, posting_id)
        if held and held["state"] in ("running", "uncertain"):
            return {"status": "already_running", "run_id": held["run_id"], "state": held["state"]}
        if held and held["state"] == "interrupted":
            return {"status": "interrupted", "run_id": held["run_id"],
                    "detail": "an earlier attempt for this job was interrupted; recover it first"}
        acct = space.account
        worker_token = self.app.operator_session(acct.username, ttl_s=3 * 3600)
        worker = Workspace(self.app, worker_token)
        rid = new_run_id("prep")

        def work(run_id: str, on_event: Callable[[dict], None]) -> dict[str, Any]:
            return worker.prepare(profile_id, search_dir, posting_id, on_event=on_event, run_id=run_id, **kw)

        def done(_result, _error) -> None:
            self.app.sign_out(worker_token)
        return tasks.start(space, self.ledger, run_id=rid, profile_id=profile_id, posting_id=posting_id,
                           title=cur.get("title"), employer=cur.get("employer"), search_dir=str(search_dir),
                           work=work, on_done=done)

    def preparation_tasks(self, profile_id: str | None = None) -> list[dict[str, Any]]:
        """This account's background preparations (newest first), each with its display state."""
        from aiapply import tasks
        space = self._space()
        return [{**t, "state": tasks.state(space, self.ledger, t)} for t in tasks.tasks(space, profile_id)]

    def _settle_window(self, info: dict[str, Any] | None) -> dict[str, Any] | None:
        """An uncertain attempt whose worker is dead and whose open requests all started more than
        OPEN_REQUEST_WAIT_S ago (longer than any request can run) is recoverable: shown as interrupted."""
        if not info or info.get("state") != "uncertain" or not info.get("worker_dead"):
            return info
        from datetime import datetime as _dt
        rows = [r for r in self.ledger.stale_reservations() if r.get("run_id") == info["run_id"]]
        if rows and all(time.time() - _dt.fromisoformat(r["at"]).timestamp() >= OPEN_REQUEST_WAIT_S for r in rows):
            return {**info, "state": "interrupted", "open_requests_to_settle": len(rows)}
        return info

    def interruption(self, profile_id: str, posting_id: str) -> dict[str, Any] | None:
        return self._settle_window(self._interruption(profile_id, posting_id))

    def _interruption(self, profile_id: str, posting_id: str) -> dict[str, Any] | None:
        """Who holds this job's preparation reservation and in what state, from recorded facts only:
        running | uncertain (a request's outcome is still open) | interrupted | None (nothing holds it)."""
        from aiapply import tasks
        space = self._space()
        store = space.store(profile_id)
        res = store.reservation(posting_id)
        ts = tasks.tasks(space, profile_id, posting_id)
        live = next((t for t in ts if tasks.state(space, self.ledger, t) in ("running", "uncertain")), None)
        if live is not None:
            st_ = tasks.state(space, self.ledger, live)
            return {"run_id": live["run_id"], "state": st_, "task": live, "reservation": res,
                    "worker_dead": st_ == "uncertain" and tasks.alive(live) is False}
        if res is None:
            return None
        rid = res["run_id"]
        t = next((x for x in ts if x["run_id"] == rid), None)
        if tasks.open_requests(self.ledger, rid):
            dead = (tasks.alive(t) is False) if t is not None else not res.get("active")
            return {"run_id": rid, "state": "uncertain", "task": t, "reservation": res, "worker_dead": dead,
                    "legacy": t is None}
        if t is not None:
            st_ = tasks.state(space, self.ledger, t)
            return {"run_id": rid, "state": "interrupted" if st_ in ("interrupted", "failed", "finished") else st_,
                    "task": t, "reservation": res}
        # An attempt started before background preparation existed (no task record): it ran inside a page request.
        # Its reservation is renewed before every model request, so an expired one means no request was started for
        # at least 15 minutes; with no open request in the ledger, that attempt is no longer running.
        return {"run_id": rid, "state": "interrupted" if not res.get("active") else "running", "task": None,
                "reservation": res, "legacy": True}

    def recover_interrupted(self, profile_id: str, posting_id: str) -> dict[str, Any]:
        """Release the reservation of an attempt established as interrupted, record what it left, and make the job
        preparable again. Refused while the worker may be running or a request's outcome is open. No model call."""
        from aiapply import tasks
        space = self._space()
        info = self.interruption(profile_id, posting_id)
        if info is None:
            return {"status": "nothing_to_recover", "detail": "no attempt holds this job"}
        rid = info["run_id"]
        settled_uncertain = []
        if info.get("open_requests_to_settle") or (info["state"] == "uncertain" and info.get("worker_dead")):
            # The worker is gone (its process or thread ended), so nothing of ours is still waiting on a request; the
            # provider may still have billed it. After OPEN_REQUEST_WAIT_S (longer than any request can run) the open
            # request is recorded as uncertain (charged at its reserved upper bound), never as "not sent".
            from datetime import datetime as _dt
            rows = [r for r in self.ledger.stale_reservations() if r.get("run_id") == rid]
            young = [r for r in rows if time.time() - _dt.fromisoformat(r["at"]).timestamp() < OPEN_REQUEST_WAIT_S]
            if young:
                return {"status": "refused", "state": "uncertain",
                        "detail": "a model request of that attempt started less than 15 minutes ago and has no recorded "
                                  "outcome yet; it can be recovered once that time has passed"}
            for r in rows:
                self.ledger.settle(r["id"], "uncertain", None, "worker stopped while the request was in flight; "
                                                               "outcome unknown (recorded at its reserved upper bound)")
                settled_uncertain.append({"ledger_row": r["id"], "reserved_usd": r["reserved_usd"]})
        elif info["state"] != "interrupted":
            return {"status": "refused", "state": info["state"],
                    "detail": ("the attempt is still running" if info["state"] == "running" else
                               "a model request of that attempt has no recorded outcome yet, so it can't be "
                               "declared interrupted")}
        store = space.store(profile_id)
        facts = self._attempt_facts(space, profile_id, posting_id, rid)
        facts["requests_recorded_uncertain"] = settled_uncertain
        released = store.release_abandoned(posting_id, rid, "worker established as not running; no open request")
        if info.get("task") is not None and info["task"]["status"] == "running":
            tasks.mark_interrupted(space, rid, "worker no longer running")
        if facts.get("dir") and Path(facts["dir"]).exists():
            (Path(facts["dir"]) / "interruption.json").write_text(json.dumps(
                {**facts, "recovered_at": tasks._now(), "reservation_released": released,
                 "how_established": ("task record: worker not alive" if info.get("task") else
                                     "no task record (started before background preparation); reservation not renewed "
                                     "for 15+ minutes; no open ledger request")},
                indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        if space.run(rid) is None:
            run_dir = Path(facts["dir"]) if facts.get("dir") else None
            row = next((r for r in self.rows(profile_id)["rows"] if r["posting_id"] == posting_id), {})
            space.record_run(rid, profile_id, "preparation", status="interrupted", dir=run_dir, posting_id=posting_id,
                             title=row.get("title"), employer=row.get("employer"),
                             detail=f"interrupted after {facts['requests']} model request(s); "
                                    f"{'drafts kept' if facts['drafts'] else 'no drafts were saved'}",
                             search_run_id=facts.get("search_run_id"), journey_id=facts.get("journey_id"),
                             mode="live", profile_version=None)
        return {"status": "recovered", "run_id": rid, "facts": facts, "reservation_released": released}

    def _attempt_facts(self, space, profile_id: str, posting_id: str, run_id: str) -> dict[str, Any]:
        """What an attempt left: its files and drafts, and its model requests from the ledger."""
        import glob
        dirs = glob.glob(str(space.runs_root / profile_id / "*" / f"prep-*-{run_id}"))
        d = Path(dirs[0]) if dirs else None
        with self.app.conn() as c:
            rows = [dict(r) for r in c.execute("SELECT status, actual_usd, journey_id FROM spend_ledger WHERE run_id=?",
                                               (run_id,))]
        search_run_id = None
        if d is not None:
            m = re.search(r"(search-\d{8}T\d{6}Z-[0-9a-f]{6})", d.parent.name)
            search_run_id = m.group(1) if m else None
        drafts = sorted(p.stem for p in (d / "preparer-1" / "drafts").glob("*.json")) if d else []
        return {"run_id": run_id, "posting_id": posting_id, "dir": str(d) if d else None,
                "requests": len(rows), "settled": sum(1 for r in rows if r["status"] in ("known", "uncertain",
                                                                                          "released")),
                "known_usd": round(sum(r["actual_usd"] or 0 for r in rows if r["status"] == "known"), 6),
                "journey_id": rows[0]["journey_id"] if rows else None, "search_run_id": search_run_id,
                "drafts": drafts, "trace": bool(d and (d / "trace.json").exists()),
                "files": sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file()) if d else []}

    # --- comparison only (INC-019) -----------------------------------------------------------------------

    def retry_comparison(self, profile_id: str, run_id: str) -> dict[str, Any]:
        """Run the AI-versus-rule-based comparison again for a saved package, on exactly the documents offered for
        download and the run's rule-based documents. Never regenerates documents or buys another factual review.
        Idempotent: a completed comparison of the same versions is returned as it is (no request)."""
        from aiapply import comparison as cmp
        from aiapply.additional_evidence import Snapshot
        from aiapply.workspace import _posting_for, load_search
        space = self._space()
        run = space.run(run_id)
        if run is None or run["profile_id"] != profile_id or run["kind"] != "preparation":
            return {"status": "refused", "detail": "no such preparation for this profile"}
        pkg = self.package_for_run(profile_id, run_id)
        if not pkg:
            return {"status": "refused", "detail": "this attempt has no saved application to compare"}
        d = space.run_dir(run)
        pdir = Path(pkg["package_path"])
        m = json.loads((pdir / "manifest.json").read_text(encoding="utf-8"))
        agentic = {doc: json.loads((pdir / f"{doc}.json").read_text(encoding="utf-8"))["content"]
                   for doc in ("resume", "cover_letter")}
        bman = d / "baseline" / "manifest.json"
        if not bman.exists():
            return {"status": "refused", "detail": "this attempt has no rule-based documents to compare with"}
        bm = json.loads(bman.read_text(encoding="utf-8"))
        base = {doc: json.loads((d / "baseline" / f"{doc}.json").read_text(encoding="utf-8")) for doc in
                ("resume", "cover_letter")}
        versions = {"agentic": {"resume": m["documents"]["resume"]["version"],
                                "cover_letter": m["documents"]["cover_letter"]["version"],
                                "resume_hash": m["documents"]["resume"]["content_hash"],
                                "cover_letter_hash": m["documents"]["cover_letter"]["content_hash"]},
                    "baseline": {"baseline_version": bm["baseline_version"],
                                 "resume_hash": bm["documents"]["resume"]["content_hash"],
                                 "cover_letter_hash": bm["documents"]["cover_letter"]["content_hash"]}}
        # The documents compared are exactly the recorded versions: the saved files must still hash to the manifests.
        changed = [f"AI Apply {doc}" for doc in ("resume", "cover_letter")
                   if cmp._sha(agentic[doc]) != m["documents"][doc]["content_hash"]]
        changed += [f"rule-based {doc}" for doc in ("resume", "cover_letter")
                    if cmp._sha(base[doc]) != bm["documents"][doc]["content_hash"]]
        if changed:
            return {"status": "refused", "requests": 0,
                    "detail": "the saved files no longer match their recorded versions (" + ", ".join(changed)
                              + "), so they are not compared"}
        lock = _COMPARE_LOCKS.setdefault(run_id, threading.Lock())
        if not lock.acquire(blocking=False):
            return {"status": "in_progress", "detail": "the comparison is already running"}
        try:
            cf = d / "comparison.json"
            prev = json.loads(cf.read_text(encoding="utf-8")) if cf.exists() else None
            if prev and prev.get("status") == "completed" and prev.get("versions") == versions:
                return {"status": "completed", "reused": True, "requests": 0, "comparison": prev}
            problems = runtime_problems(self.app)
            if problems:
                raise ConfigProblem(" ".join(problems))
            search = space.run(run["search_run_id"]) if run.get("search_run_id") else None
            sd = space.run_dir(search) if search else None
            posting = None
            if sd is not None:
                srch = load_search(sd)
                row = next((r for r in srch["results"]["results"] if r["posting_id"] == run["posting_id"]), None)
                if row and row.get("brief_file"):
                    posting, _p = _posting_for(json.loads((sd / row["brief_file"]).read_text(encoding="utf-8")))
            if posting is None:
                return {"status": "refused", "detail": "the saved posting of this job is not available"}
            snap_f = pdir / "additional_evidence.json"
            snap = Snapshot.from_json(json.loads(snap_f.read_text(encoding="utf-8"))) if snap_f.exists() else None
            cand = space.candidate(profile_id, m["profile_version"])
            provider = make_provider("preparation", {"profile_id": profile_id, "posting_id": run["posting_id"],
                                                     "run_id": run_id, "profile_version": m["profile_version"],
                                                     "comparison_only": True})
            budget = make_budget(self.ledger, account_id=space.account.account_id, journey_id=run["journey_id"],
                                 run_id=run_id, phase="preparation", phase_cap=None, mode=provider.mode,
                                 model=DEFAULT_MODEL)
            if budget is None:
                return {"status": "not_run_budget", "requests": 0,
                        "detail": "No balance is left for this application's comparison: " + json.dumps(
                            self.ledger.available(space.account.account_id, run["journey_id"], "preparation"))}
            correction = prev.get("problems") if prev and prev.get("status") == "invalid" else None
            rec = cmp.run(provider=provider, budget=budget, model=DEFAULT_MODEL, posting=posting, profile=cand.profile,
                          snapshot=snap, agentic=agentic, baseline=base, versions=versions, correction=correction,
                          as_of=(run.get("started_at") or "")[:10] or None)  # the run's own date context
            n = len(list(d.glob("comparison-attempt-*.json"))) + 1
            if prev is not None:
                (d / f"comparison-attempt-{n}.json").write_text(json.dumps(prev, indent=2, ensure_ascii=False) + "\n",
                                                                 encoding="utf-8")
            rec["attempt"] = n + (1 if prev is not None else 0)
            rec["retry_of"] = prev.get("status") if prev else None
            rec["documents"] = "the saved application's documents (offered for download) and this run's rule-based documents"
            cf.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return {"status": rec["status"], "requests": budget.requests_sent, "comparison": rec,
                    "detail": rec.get("detail") or "; ".join(rec.get("problems") or [])}
        finally:
            lock.release()

    # --- recorded API spending counter (display only) -----------------------------------------------------

    def spending_counter(self) -> dict[str, Any]:
        """This account's recorded model spending since its counter baseline (all profiles). Ledger-derived; the
        baseline is a ledger row id stored as a display setting. Never changes the ledger, allowances or limits."""
        acct = self._space().account
        base = self.app.setting(f"spend_counter_baseline:{acct.account_id}", {"after_id": 0, "reset_at": None})
        with self.app.conn() as c:
            r = c.execute("SELECT COALESCE(SUM(CASE status WHEN 'known' THEN actual_usd ELSE 0 END),0) k, "
                          "COALESCE(SUM(CASE status WHEN 'uncertain' THEN reserved_usd ELSE 0 END),0) u, "
                          "COALESCE(SUM(CASE status WHEN 'reserved' THEN reserved_usd ELSE 0 END),0) p, "
                          "COUNT(CASE WHEN status!='released' THEN 1 END) n "
                          "FROM spend_ledger WHERE account_id=? AND id>?", (acct.account_id, base["after_id"])).fetchone()
        return {"known_usd": round(r["k"], 6), "uncertain_usd": round(r["u"], 6), "in_flight_usd": round(r["p"], 6),
                "requests": r["n"], "reset_at": base.get("reset_at")}

    def reset_spending_counter(self) -> dict[str, Any]:
        """Move this account's display baseline to the latest ledger row. Charges recorded afterwards (including a run
        already in progress) count toward the new total. Nothing else changes."""
        from aiapply.tasks import _now
        acct = self._space().account
        with self.app.conn() as c:
            last = c.execute("SELECT COALESCE(MAX(id),0) FROM spend_ledger").fetchone()[0]
        self.app.set_setting(f"spend_counter_baseline:{acct.account_id}", {"after_id": last, "reset_at": _now()})
        return self.spending_counter()

    def package_for_run(self, profile_id: str, run_id: str) -> dict[str, Any] | None:
        """The released package of one preparation run, current or replaced by a later version (``current``), when its
        files are intact. Drafts are never a package."""
        from aiapply.history import file_sha256
        space = self._space()
        store = space.store(profile_id)
        for p in store.queued_packages():
            if p["run_id"] == run_id:
                return {**p, "current": True} if p.get("package_usable") else None
        run = space.run(run_id) or {}
        for o in store.superseded(run.get("posting_id") or "") if run.get("posting_id") else []:
            if o["run_id"] == run_id:
                m = Path(o["package_path"]) / "manifest.json"
                if m.exists() and file_sha256(m) == o["manifest_sha256"]:
                    return {**o, "current": False, "package_usable": True}
        return None

    # --- reviewed documents and posting availability (separate facts; INC-018) ----------------------------------

    def finalizable(self, profile_id: str, run_id: str) -> dict[str, Any] | None:
        """The passed review of documents an ended attempt left unsaved (None when there is none). No request."""
        from aiapply.workspace import finalizable
        space = self._space()
        run = space.run(run_id)
        d = space.run_dir(run) if run else None
        if d is None or run.get("profile_id") != profile_id or space.store(profile_id).queue_entry(run["posting_id"]):
            return None
        return finalizable(d)

    def finalize_reviewed(self, profile_id: str, run_id: str) -> dict[str, Any]:
        """Save the documents a Judge passed in an attempt that ended without saving them, through the normal release
        checks and the deterministic availability check. No model call, no spending; repeat-safe."""
        from aiapply.workspace import finalize_from_saved, source_posting_from
        from aiapply.sources.availability import check_availability
        space = self._space()
        run = space.run(run_id)
        if run is None or run.get("profile_id") != profile_id or run.get("kind") != "preparation":
            return {"status": "refused", "detail": "no such preparation for this profile"}
        cand = space.candidate(profile_id)
        search = space.run(run["search_run_id"]) if run.get("search_run_id") else None
        sd = space.run_dir(search) if search else None
        d = space.run_dir(run)
        if sd is None or d is None:
            return {"status": "refused", "detail": "the files of this attempt or its search are missing"}
        store = space.store(profile_id)
        availability = None
        row = next((r for r in json.loads((sd / "results.json").read_text(encoding="utf-8"))["results"]
                    if r["posting_id"] == run["posting_id"]), None)
        if row and row.get("brief_file"):
            entry = json.loads((sd / row["brief_file"]).read_text(encoding="utf-8"))
            if entry["brief"].get("source") or (entry.get("posting_snapshot") or {}).get("source"):
                if not entry["brief"].get("source"):
                    entry["brief"] = {**entry["brief"], "source": entry["posting_snapshot"]["source"]}
                sp = source_posting_from(entry)
                _reg, client = make_sources([entry["brief"]["employer"]])
                availability = (lambda: check_availability(client, sp))
        res = finalize_from_saved(d, sd, cand, store, availability=availability)
        out = {"status": res.status, "detail": res.detail, "verification": res.verification,
               "availability": res.availability, "requests": 0, "spent_usd": 0.0}
        if res.status == "finalized":
            pkg = self.package_for_run(profile_id, run_id)
            out["package_path"] = (pkg or {}).get("package_path")
        return out

    RECHECK_COOLDOWN_S = 20  # a repeated click within this window returns the last check (no second request)

    def check_posting_again(self, profile_id: str, posting_id: str) -> dict[str, Any]:
        """Check a saved application's posting again (read-only HTTP to the job board; no model, no document change)."""
        from aiapply.sources.adapters import SourcePosting
        from aiapply.sources.availability import check_availability
        store = self._space().store(profile_id)
        entry = store.queue_entry(posting_id)
        if not entry or not entry.get("package_usable"):
            return {"status": "refused", "detail": "there is no saved application for this job"}
        last = store.latest_availability(posting_id) or {}
        try:
            if last.get("checked_at") and (datetime.now(timezone.utc) - datetime.fromisoformat(
                    last["checked_at"])).total_seconds() < self.RECHECK_COOLDOWN_S:
                return {"status": "checked", "repeat": True, **last}  # a double click repeats nothing
        except ValueError:
            pass
        m = json.loads((Path(entry["package_path"]) / "manifest.json").read_text(encoding="utf-8"))
        src = (m.get("posting") or {}).get("job_board")
        if not src:
            return {"status": "refused", "detail": "this application was not prepared from a job-board posting"}
        sp = SourcePosting(provider=src["provider"], board=src["board"], source_posting_id=src["source_posting_id"],
                           employer=src["employer"], title=m["posting"].get("title", ""), location="", description="",
                           posting_url=src["posting_url"], application_url=src["application_url"],
                           retrieved_at=src.get("retrieved_at", ""),
                           simulated=str(src.get("retrieval", "")).startswith("SIMULATED"))
        _reg, client = make_sources([src["employer"]])
        detail = store.record_availability(posting_id, entry["run_id"], check_availability(client, sp),
                                           via="checked again by you")
        return {"status": "checked", **detail}

    def availability_for(self, profile_id: str, posting_id: str) -> dict[str, Any] | None:
        return self._space().store(profile_id).latest_availability(posting_id)

    def finalizations(self, profile_id: str, run_id: str) -> list[dict[str, Any]]:
        """Records of reviewed documents saved after the attempt ended (finalization-<n>.json), oldest first."""
        space = self._space()
        run = space.run(run_id)
        d = space.run_dir(run) if run and run.get("profile_id") == profile_id else None
        if d is None:
            return []
        return [json.loads(f.read_text(encoding="utf-8")) for f in sorted(d.glob("finalization-*.json"))]

    def earlier_versions(self, profile_id: str, posting_id: str) -> list[dict[str, Any]]:
        """Earlier packages for this job that a newer version replaced (kept on disk with their own review)."""
        return self._space().store(profile_id).superseded(posting_id)

    def resume_job(self, profile_id: str, posting_id: str, on_event: Callable | None = None) -> dict[str, Any]:
        """After the candidate answered (or skipped) a question: the agent that asked decides again (paid, explicit)."""
        space = self._space()
        mem = MemoryStore(space)
        recs = mem.for_job(profile_id, posting_id)
        if not recs:
            return {"status": "refused", "detail": "no saved question for this job"}
        if any(r["status"] == "pending" for r in recs):
            return {"status": "needs_answer", "detail": "answer or skip the question first"}
        last = recs[0]
        data = self.rows(profile_id)
        row = next((r for r in data["rows"] if r["posting_id"] == posting_id), None)
        if row is None:
            return {"status": "refused", "detail": "this job is not in the current search; run Find jobs again"}
        if last["asked_by"] == "preparer" and row["disposition"] == "recommended":
            return self.prepare(profile_id, row["search_dir"], posting_id, on_event=on_event)
        applied = self._apply_answers_without_model(space, profile_id, row, recs)
        if applied is not None:
            return applied
        base = data["search"]
        cur = self._current_session(space, profile_id)
        journey = cur["journey"]
        if journey is not None and cur["closed"] is None:
            # closeout 2026-11-30 (live): a recheck started in a session with $0.03 of its share left spent that and
            # stopped on the limit without a decision. Too little left for a recheck: close it (unused part recorded)
            # and open a new normal session for the recheck, as Find more jobs does.
            left = self.ledger.available(space.account.account_id, journey["journey_id"], "discovery",
                                         DISCOVERY_SHARE_USD)["available"]
            if left < RECHECK_MIN_USD:
                import uuid as _uuid
                o = self.open_session(profile_id, request_id="recheck-" + _uuid.uuid4().hex,
                                      expected_journey_id=journey["journey_id"],
                                      reason=f"only ${left:.4f} of this session's search budget was left, too little "
                                             "for a recheck; a new session was opened for it")
                if o.get("status") != "opened":
                    return {"status": "refused", "detail": o.get("detail") or "a new session could not be opened"}
                cur = self._current_session(space, profile_id)
                journey = cur["journey"]
        if journey is not None and cur["closed"] is not None:  # a recheck click opens a normal session (up to $0.25)
            journey = self.ledger.journey(self.ledger.open_journey(space.account.account_id, profile_id, "search",
                                                                   note="opened for a recheck"))
        if journey is None:
            journey = self.ledger.journey(self.ledger.open_journey(space.account.account_id, profile_id, "search",
                                                                   search_run_id=base["run_id"]))
        status = "answered" if last["status"] == "answered" else last["status"]
        from aiapply import progress as prg
        prog = prg.compute(space, profile_id, space.candidate(profile_id).profile.version, memory=mem,
                           store=space.store(profile_id))
        snap = prg.snapshot_for(space, prog, posting_id)  # None when the posting itself changed: read it again
        prior = prog.prior_assessments().get(posting_id) if snap else None  # reused only with the same posting text
        qa = "\n".join(f"- Question: {r['question']}\n  Answer ({r['status']}): {r.get('answer') or '(none)'}"
                       + (f"\n  Limit stated by the candidate: {r['restriction']}" if r.get("restriction") else "")
                       for r in recs if r["status"] in ("answered", "skipped"))
        note = (f"TARGETED RECHECK AFTER THE CANDIDATE RESPONDED. This is a workflow event; you did not choose it. "
                f"Recheck only posting {posting_id} ({row.get('title')} at {row.get('employer')}); a decision can be "
                "recorded for this posting only, and recording it ends the recheck.\n"
                f"Saved question(s) and answer(s) for this job (the candidate's own words; get_candidate_evidence returns "
                f"the citable ae: reference):\n{qa}\n"
                "Read the question and the answer together: a plain yes accepts what the question states (for example "
                "the travel frequency it names). The answer establishes that and nothing more."
                + _prior_note(prior) + _light_note(row)
                + (f"\nSAVED POSTING TEXT (supplied by the workflow; it counts as read):\n{json.dumps({k: snap.get(k) for k in ('posting_id', 'title', 'employer', 'location', 'text') if snap.get(k)}, ensure_ascii=False)}"
                   if snap else "\nThe posting changed since it was saved; read it again with read_posting."))
        res = self.find_jobs(profile_id, on_event, focus={
            "prior_snapshots": {posting_id: snap} if snap else {},
            "prior_assessments": {posting_id: prior} if prior else {},
            "memory_ids": [r["clar_id"] for r in recs if r["status"] == "answered"],
            "journey_id": journey["journey_id"], "employers": [row.get("employer")], "posting_id": posting_id,
            "note": note, "search_run_id": base["run_id"], "title": row.get("title"), "employer": row.get("employer")})
        if isinstance(res, dict) and res.get("run_id"):
            res["explanation"] = self._recheck_explanation(res["run_id"], posting_id, recs, prior)
        return res

    def _apply_answers_without_model(self, space: AccountSpace, profile_id: str, row: dict[str, Any],
                                     recs: list[dict[str, Any]]) -> dict[str, Any] | None:
        """A light-discovery job paused only on saved conditions: when every condition has an unambiguous yes that
        covers it as the posting states it, the saved fit stands and the job becomes a match without a model call
        (recorded as a disposition correction whose source names this mechanism). Anything that needs interpretation
        (a hedge, a limit, a different scope, a no) returns None, and the Scout rechecks it."""
        from aiapply.scout import light
        if row.get("assessment_level") != "discovery" or row.get("disposition") != "needs_answer" \
                or not row.get("brief_file"):
            return None
        f = Path(row["search_dir"]) / row["brief_file"]
        if not f.exists():
            return None
        brief = json.loads(f.read_text(encoding="utf-8")).get("brief") or {}
        pending = brief.get("conditions_pending") or []
        if not pending:
            return None
        answered = [r for r in recs if r["status"] == "answered"]
        used = []
        for c in pending:
            match = next((r for r in answered if (r["question"].strip() == (c.get("question") or "").strip()
                                                  or (c.get("condition") or "")[:60].lower() in r["question"].lower())), None)
            cond = {"kind": c.get("kind") or "other", "line": c.get("condition") or ""}
            if match is None:
                return None
            ok = light.unambiguous_yes(match.get("answer"), match.get("restriction")) and (
                cond["kind"] == "other" or light.answer_covers(cond, match["question"], match.get("answer") or "",
                                                               match.get("restriction")))
            if not ok:
                return None
            used.append(match)
        others = brief.get("other_blockers") or []
        q = "; ".join(f"“{m['question']}” → “{m['answer']}”" for m in used)
        if others:
            note = (f"answer applied without a model call: {q}. Still in the way: " + "; ".join(others))
            space.add_correction(profile_id, row["posting_id"], kind="disposition", disposition="held", note=note,
                                 source="answer applied (no model call)", evidence_refs=[m["clar_id"] for m in used])
            text = (f"Your answer confirmed the saved condition ({q}). This job still needs: {'; '.join(others)}.")
        else:
            note = f"answer applied without a model call: {q}; the Scout's saved discovery fit stands"
            space.add_correction(profile_id, row["posting_id"], kind="disposition", disposition="recommended",
                                 note=note, source="answer applied (no model call)",
                                 evidence_refs=[m["clar_id"] for m in used])
            gaps = brief.get("gaps") or []
            text = (f"Your answer confirmed the saved condition ({q}). The job is now a "
                    f"{brief.get('fit_strength') or 'stretch'} match" + (f"; gaps disclosed: {'; '.join(gaps[:3])}."
                                                                          if gaps else "."))
        return {"status": "resolved", "mechanism": "answer applied without a model call", "requests": 0,
                "counts": {"assessed": 1}, "explanation": text, "posting_id": row["posting_id"]}

    def _recheck_explanation(self, run_id: str, posting_id: str, recs: list[dict[str, Any]],
                             prior: dict[str, Any] | None) -> str | None:
        """'Your answer confirmed X. This job …' from the recorded recheck decision (no model call)."""
        _, d = self.run(run_id)
        if d is None:
            return None
        disp = (json.loads((Path(d) / "scout_session.json").read_text(encoding="utf-8")).get("dispositions") or {}
                ).get(posting_id)
        if not disp:
            return None
        return recheck_explanation(disp, recs, prior)

    def recheck_job(self, profile_id: str, posting_id: str, reason: str,
                    on_event: Callable | None = None) -> dict[str, Any]:
        """A targeted reassessment of one already-assessed job for a recorded reason (a fixed software check or a
        policy change), in the current open session. The earlier assessment is kept as history; the new decision is
        recorded for this posting only, with the reason. Saved questions and answers for the job are supplied with
        their full wording; pending ones are not facts."""
        if not (reason or "").strip():
            return {"status": "refused", "detail": "a reassessment needs a recorded reason"}
        space = self._space()
        data = self.rows(profile_id)
        row = next((r for r in data["rows"] if r["posting_id"] == posting_id), None)
        if row is None:
            return {"status": "refused", "detail": "this job has no saved assessment for this profile"}
        cur = self._current_session(space, profile_id)
        if cur["journey"] is None or cur["closed"] is not None:  # a reassessment opens a normal session (up to $0.25)
            jid = self.ledger.open_journey(space.account.account_id, profile_id, "search", note="opened for a recheck")
            cur = {"journey": self.ledger.journey(jid), "closed": None}
        from aiapply import progress as prg
        mem = MemoryStore(space)
        prog = prg.compute(space, profile_id, space.candidate(profile_id).profile.version, memory=mem,
                           store=space.store(profile_id))
        snap = prg.snapshot_for(space, prog, posting_id)
        prior = prog.prior_assessments().get(posting_id) if snap else None
        recs = mem.for_job(profile_id, posting_id)
        qa = "\n".join(f"- Question: {r['question']}\n  Answer ({r['status']}): {r.get('answer') or '(none; not a fact)'}"
                       + (f"\n  Limit stated by the candidate: {r['restriction']}" if r.get("restriction") else "")
                       for r in recs)
        note = (f"TARGETED REASSESSMENT. This is a workflow event; you did not choose it. Reason: {reason}. Reassess "
                f"only posting {posting_id} ({row.get('title')} at {row.get('employer')}) under the current fit policy; "
                "a decision can be recorded for this posting only, and recording it ends the reassessment. The earlier "
                "assessment is kept as history."
                + (f"\nSaved question(s) for this job (the candidate's own words):\n{qa}" if qa else "")
                + _prior_note(prior)
                + (f"\nSAVED POSTING TEXT (supplied by the workflow; it counts as read):\n"
                   f"{json.dumps({k: snap.get(k) for k in ('posting_id', 'title', 'employer', 'location', 'text') if snap.get(k)}, ensure_ascii=False)}"
                   if snap else "\nThe posting changed since it was saved; read it again with read_posting."))
        return self.find_jobs(profile_id, on_event, focus={
            "prior_snapshots": {posting_id: snap} if snap else {},
            "prior_assessments": {posting_id: prior} if prior else {},
            "memory_ids": [r["clar_id"] for r in recs if r["status"] == "answered"],
            "journey_id": cur["journey"]["journey_id"], "employers": [row.get("employer")], "posting_id": posting_id,
            "note": note, "search_run_id": (data["search"] or {}).get("run_id"), "title": row.get("title"),
            "employer": row.get("employer"), "stale": {posting_id: [reason]}})

    NO_PROGRESS_STOPS = ("invalid_actions", "technical_failure", "step_limit", "output_limit")

    def recheck_answered_jobs(self, profile_id: str, posting_ids: list[str],
                              on_event: Callable | None = None) -> list[dict[str, Any]]:
        """Recheck several answered jobs one after another. A stage that ends with no decision recorded for a
        non-model-judgement reason (invalid actions, a technical failure, a step or output limit) halts the later
        stages, so a shared broken path is not paid for again. A rejection or a new question is a decision and does
        not halt anything."""
        out: list[dict[str, Any]] = []
        for pid in posting_ids:
            r = self.resume_job(profile_id, pid, on_event)
            decided = bool((r.get("counts") or {}).get("assessed"))
            out.append({"posting_id": pid, **{k: r.get(k) for k in ("status", "run_id", "stop_category", "detail")},
                        "decision_recorded": decided})
            if r.get("status") == "refused" or (not decided and r.get("stop_category") in self.NO_PROGRESS_STOPS):
                out.append({"halted": True, "remaining_not_started": posting_ids[len(out):],
                            "reason": "the previous recheck recorded no decision (" + str(r.get("stop_category") or
                                      r.get("status")) + "); later rechecks were not started"})
                break
        return out

    # --- approach comparison (rule-based baseline vs agentic) ------------------------------------------------

    def comparison(self, profile_id: str, run_id: str) -> dict[str, Any]:
        """What was recorded for one preparation run: the baseline manifest and selection, the comparison record, and
        the evidence plans. Reads files only (no model call, nothing regenerated). In-app preference forms were removed
        (2026-11-30); any older ``comparison_feedback`` rows stay inert and are read by nothing."""
        space = self._space()
        run = space.run(run_id)
        if run is None or run["profile_id"] != profile_id:
            raise PermissionError("that run is not part of this profile")
        d = space.run_dir(run)
        out: dict[str, Any] = {"run_id": run_id, "baseline": None, "selection": None, "comparison": None}
        if d is not None:
            b = d / "baseline" / "manifest.json"
            if b.exists():
                out["baseline"] = json.loads(b.read_text(encoding="utf-8"))
                out["baseline_dir"] = str(d / "baseline")
                sel = d / "baseline" / "selection.json"
                out["selection"] = json.loads(sel.read_text(encoding="utf-8")) if sel.exists() else None
            c = d / "comparison.json"
            if c.exists():
                out["comparison"] = json.loads(c.read_text(encoding="utf-8"))
            # earlier attempts, kept as recorded (each with its own A/B mapping, versions and problems)
            out["attempts"] = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(
                d.glob("comparison-attempt-*.json"), key=lambda f: int(f.stem.rsplit("-", 1)[1]))]
            plans = d / "preparer-1" / "evidence_plans.json"
            out["evidence_plans"] = json.loads(plans.read_text(encoding="utf-8")) if plans.exists() else []
        return out

    def discovery_comparison(self, profile_id: str, run_id: str) -> dict[str, Any] | None:
        space = self._space()
        run = space.run(run_id)
        if run is None or run["profile_id"] != profile_id:
            raise PermissionError("that run is not part of this profile")
        d = space.run_dir(run)
        f = d / "discovery_baseline.json" if d is not None else None
        return json.loads(f.read_text(encoding="utf-8")) if f is not None and f.exists() else None

    # --- memory ------------------------------------------------------------------------------------

    def memory(self, profile_id: str) -> list[dict[str, Any]]:
        space = self._space()
        if space.profile_row(profile_id) is None:
            raise PermissionError("that profile is not in this account")
        mem = MemoryStore(space)
        from aiapply.additional_evidence import make_ref
        clash = {i["memory_id"]: i for i in mem.conflicts(profile_id)}
        relied = self._answer_reliance(space, profile_id)
        out = []
        for r in mem.evidence_rows(profile_id):
            ev = None
            if r["status"] == "answered" and not r["needs_confirmation"]:
                ev = ("replaced" if r["replaced_by"] else "conflicting" if r["clar_id"] in clash else "active")
            uses = mem.uses(r["clar_id"])
            shared: dict[str, set] = {}
            for u in uses:
                if u.get("run_id"):
                    shared.setdefault(u["run_id"], set()).add(u.get("agent") or "agent")
            out.append({**r, "uses": uses, "revisions": mem.revisions(r["clar_id"]),
                        "supplied_runs": len(shared),
                        "shared_with": sorted({a for v in shared.values() for a in v}),
                        "relied_on_in": [x["title"] for x in relied["assessments"].get(r["clar_id"], [])],
                        "cited_jobs": relied["assessments"].get(r["clar_id"], []),
                        "applied_automatically": relied["automatic"].get(r["clar_id"], []),
                        "in_documents": [x["title"] for x in relied["documents"].get(r["clar_id"], [])],
                        "document_items": relied["documents"].get(r["clar_id"], []),
                        "ref": make_ref(r["clar_id"], r["version"]) if r["status"] == "answered" else None,
                        "evidence_status": ev,
                        "conflicts_with": [x.split("@")[0][3:] for x in (clash.get(r["clar_id"]) or {}).get("conflicts_with", [])]})
        return out

    def _answer_reliance(self, space: AccountSpace, profile_id: str) -> dict[str, dict[str, list[str]]]:
        """What the stored records show about each saved answer beyond being supplied to a model: the jobs whose
        current assessment cites it for a requirement (candidate_confirmed), and the current packages whose documents
        cite it (an ``ae:`` reference). Reads saved files only; nothing is inferred from a model having seen it."""
        import re as _re
        out: dict[str, dict[str, list[dict[str, Any]]]] = {"assessments": {}, "documents": {}, "automatic": {}}
        try:
            rows = self.rows(profile_id)["rows"]
        except (OSError, ValueError, KeyError):
            rows = []
        titles = {r["posting_id"]: " at ".join(x for x in (r.get("title"), r.get("employer")) if x) or r["posting_id"]
                  for r in rows}
        # accepted job decisions (recommend/skip/review) whose recorded requirements cite the answer as
        # candidate_confirmed; refused attempts are not counted
        for run in space.runs(profile_id):
            if run["kind"] == "preparation":
                continue
            d = space.run_dir(run)
            for mid, pid in _cited_answers(d / "trace.json") if d is not None else []:
                lst = out["assessments"].setdefault(mid, [])
                if pid not in {x["posting_id"] for x in lst}:
                    lst.append({"posting_id": pid, "title": titles.get(pid, pid), "run_id": run["run_id"]})
        # answers applied by software without a model call (a scoped, unambiguous yes to a saved condition): the
        # correction names the answers (evidence_refs) or, for corrections recorded before 2026-12-02, quotes the
        # question in its note
        answers = {m["clar_id"]: m for m in MemoryStore(space).all(profile_id) if m.get("status") == "answered"}
        for cr in space.corrections(profile_id):
            if cr.get("source") != "answer applied (no model call)":
                continue
            refs = cr.get("evidence_refs")
            refs = json.loads(refs) if isinstance(refs, str) else (refs or [])
            mids = [x for x in refs if x in answers] or [
                mid for mid, m in answers.items() if m.get("question") and f"“{m['question']}”" in (cr.get("note") or "")]
            for mid in mids:
                out["automatic"].setdefault(mid, []).append(
                    {"posting_id": cr["posting_id"], "title": titles.get(cr["posting_id"], cr["posting_id"]),
                     "disposition": cr.get("disposition"), "at": cr.get("created_at"), "correction_id": cr.get("id")})
        for p in space.store(profile_id).queued_packages():
            if not p.get("package_usable"):
                continue
            title = " at ".join(x for x in (p.get("title"), p.get("employer")) if x) or p["identity"]
            for doc in ("resume.json", "cover_letter.json"):
                f = Path(p["package_path"]) / doc
                if f.exists():
                    for mid in set(_re.findall(r"ae:(mem-[0-9a-f]+)", f.read_text(encoding="utf-8"))):
                        lst = out["documents"].setdefault(mid, [])
                        if title not in {x["title"] for x in lst}:
                            lst.append({"title": title, "identity": p["identity"]})
        return out

    def answer(self, profile_id: str, clar_id: str, text: str, restriction: str | None = None):
        """Save an answer as additional evidence (a new version). ``restriction`` is the candidate's own limit."""
        return MemoryStore(self._space()).answer(clar_id, profile_id, text, restriction=restriction)

    def replace_answer(self, profile_id: str, old_id: str, new_id: str):
        """The candidate resolves a conflict: ``new_id`` replaces ``old_id`` for future work."""
        return MemoryStore(self._space()).replace(old_id, new_id, profile_id)

    def skip(self, profile_id: str, clar_id: str):
        return MemoryStore(self._space()).skip(clar_id, profile_id)

    def delete_memory(self, profile_id: str, clar_id: str):
        space = self._space()
        res = MemoryStore(space).delete(clar_id, profile_id)
        with space.conn() as c:  # jobs attached to this question no longer wait on it
            c.execute("DELETE FROM question_links WHERE profile_id=? AND clar_id=?", (profile_id, clar_id))
        return res

    def confirm_memory(self, profile_id: str, clar_id: str):
        space = self._space()
        return MemoryStore(space).confirm(clar_id, profile_id, space.profile_row(profile_id)["current_version"])

    # --- prepared applications, attention, deletion ------------------------------------------------------

    def prepared(self, profile_id: str) -> list[dict[str, Any]]:
        space = self._space()
        out = []
        hidden = {d["posting_id"] for d in space.dismissed(profile_id)}  # cleared or dismissed cards
        for p in space.store(profile_id).queued_packages():
            if p["identity"] in hidden:
                continue
            run = space.run(p["run_id"]) or {}
            out.append({**p, "run": run})
        return out

    def needs_attention(self, profile_id: str) -> list[dict[str, Any]]:
        space = self._space()
        store = space.store(profile_id)
        seen, out = set(), []
        for r in space.runs(profile_id, kind="preparation"):
            if r["posting_id"] in seen:
                continue
            seen.add(r["posting_id"])
            if r["status"] in ("needs_attention", "technical_failure", "stopped", "stopped_budget", "held",
                               "returned_to_scout", "interrupted") \
                    and store.queue_entry(r["posting_id"]) is None:
                d = space.run_dir(r)
                outcome = {}
                ret = None
                if d is not None and (d / "trace.json").exists():
                    tr = json.loads((d / "trace.json").read_text(encoding="utf-8"))
                    outcome = tr.get("outcome", {})
                    ret = next((e.get("return") for e in tr.get("timeline", []) if e.get("kind") == "return"), None)
                out.append({**r, "outcome": outcome, "return": ret})
        return out

    def mark_applied(self, profile_id: str, posting_id: str) -> bool:
        space = self._space()
        return space.store(profile_id).mark_applied_confirmed(posting_id, space.account.username,
                                                              "confirmed in the AI Apply workspace")

    def delete_plan(self, profile_id: str, posting_id: str) -> dict[str, Any] | None:
        from aiapply.workspace import purge_plan
        space = self._space()
        plan = purge_plan(space.store(profile_id), posting_id)
        if plan:
            plan["profile_name"] = space.profile_row(profile_id)["name"]
        return plan

    def delete_application(self, profile_id: str, posting_id: str, run_id: str, manifest_sha256: str):
        from aiapply.workspace import purge_run
        space = self._space()
        res = purge_run(space.store(profile_id), posting_id, run_id, manifest_sha256, allowed_root=space.root)
        if res.status == "purged":
            run = space.run(run_id)
            if run:
                space.record_run(run_id, profile_id, "preparation", status="deleted", dir=None, posting_id=posting_id,
                                 title=run["title"], employer=run["employer"],
                                 detail="application deleted by the user (files removed; spending kept)",
                                 search_run_id=run["search_run_id"], journey_id=run["journey_id"], mode=run["mode"],
                                 profile_version=run["profile_version"], started_at=run["started_at"])
        return res

    # --- documents and history ------------------------------------------------------------------------

    def document(self, profile_id: str, path: str | Path) -> Path:
        space = self._space()
        p = resolve_artifact(space, path)
        if (space.runs_root / profile_id).resolve() not in p.parents:
            raise PermissionError("that document belongs to another profile")
        return p

    def history(self, profile_id: str | None = None, query: str = "", status: str | None = None) -> list[dict[str, Any]]:
        return self._space().runs(profile_id, query=query, status=status)

    def run(self, run_id: str) -> tuple[dict[str, Any] | None, Path | None]:
        space = self._space()
        r = space.run(run_id)
        return (r, space.run_dir(r)) if r else (None, None)
