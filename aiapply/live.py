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
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from aiapply.accounts import AppStore
from aiapply.accountspace import AccountSpace, resolve_artifact
from aiapply.ledger import (ADDITIONAL_PREPARATION_CAP_USD, DISCOVERY_SHARE_USD, JOURNEY_CAP_USD, Ledger,
                            make_budget)
from aiapply.memory import MemoryStore
from aiapply.scout.agent import DEFAULT_MODEL, new_run_id

MAX_REVIEWS = 3
MAX_RECOMMENDATIONS = 30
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

    def check_upload(self, filename: str, data: bytes):
        return self._space().check_upload(filename, data)

    def name_available(self, name: str) -> str | None:
        return self._space().name_available(name)

    def create_profile(self, name: str, text: str, filename: str) -> str:
        return self._space().create_profile(name, text, filename)

    def update_profile(self, profile_id: str, text: str, filename: str) -> dict[str, Any]:
        return self._space().update_profile(profile_id, text, filename)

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
        hooks = {"memory": lambda posting_id: mem.applicable(pid, posting_id, ver), "ask_hook": ask}
        if asked_by == "scout":
            hooks["profile_memory"] = lambda: mem.applicable(pid, "\x00no job\x00", ver)
        return hooks

    def _record_memory_uses(self, space: AccountSpace, run_id: str, events: list[dict[str, Any]]) -> None:
        mem = MemoryStore(space)
        for e in events:
            if e.get("kind") == "memory_retrieval" and e.get("memory_ids"):
                mem.record_use(e["memory_ids"], run_id, e.get("agent"), e.get("seq"), e.get("supplied"))

    def find_jobs(self, profile_id: str, on_event: Callable | None = None, *, employers: list[str] | None = None,
                  focus: dict[str, Any] | None = None, journey_cap: float = JOURNEY_CAP_USD,
                  discovery_cap: float = DISCOVERY_SHARE_USD, max_recommendations: int = MAX_RECOMMENDATIONS
                  ) -> dict[str, Any]:
        """Run the Scout over the configured job boards. Opens a new $0.50 journey (or, with ``focus``, reassesses
        one paused job inside its search's journey)."""
        from aiapply.workspace import run_discovery
        space = self._space()
        cand = space.candidate(profile_id)
        problems = runtime_problems(self.app)
        if problems:
            raise ConfigProblem(" ".join(problems))
        run_id = new_run_id("search")
        acct = space.account
        if focus is None:
            jid = self.ledger.open_journey(acct.account_id, profile_id, "search", cap_usd=journey_cap,
                                           search_run_id=run_id)
        else:
            jid = focus["journey_id"]
        employers = employers or (focus["employers"] if focus else live_employers())
        provider = make_provider("discovery", {"profile_id": profile_id, "focus": focus, "run_id": run_id})
        budget = make_budget(self.ledger, account_id=acct.account_id, journey_id=jid, run_id=run_id, phase="discovery",
                             phase_cap=discovery_cap, mode=provider.mode, model=DEFAULT_MODEL)
        if budget is None:
            raise ConfigProblem("No balance is available for a search: "
                                + json.dumps(self.ledger.available(acct.account_id, jid, "discovery", discovery_cap)))
        sources, _client = make_sources(employers)
        employers = [e for e in employers if sources.has(e)] or list(sources.by_name)
        extra = {}
        if focus:
            extra = {"focus_postings": [focus["posting_id"]], "opening_note": focus["note"]}
        res = run_discovery(cand, provider, store=space.store(profile_id), sources=sources, employers=employers,
                            out_root=space.runs_root, max_results=1 if focus else max_recommendations,
                            max_steps=REASSESS_MAX_STEPS if focus else DISCOVERY_MAX_STEPS, on_event=on_event,
                            budget=budget, hooks=self._hooks(space, cand, "scout", run_id), us_only=True,
                            scenario_extra=extra, run_id=run_id,
                            context={"account_journey": jid, "provider_mode": provider.mode,
                                     "reassessment_of": focus.get("search_run_id") if focus else None})
        self._record_memory_uses(space, run_id, res.trace["timeline"])
        space.record_run(run_id, profile_id, "reassessment" if focus else "search", status=res.status, dir=res.out_dir,
                         detail=res.detail or res.stop_reason, journey_id=jid, mode=provider.mode,
                         search_run_id=focus.get("search_run_id") if focus else None,
                         profile_version=cand.profile.version, posting_id=focus.get("posting_id") if focus else None,
                         title=focus.get("title") if focus else None, employer=focus.get("employer") if focus else None)
        return {"run_id": run_id, "status": res.status, "stop_reason": res.stop_reason, "detail": res.detail,
                "counts": res.trace["outcome"].get("counts"), "journey_id": jid,
                "spent": self.ledger.journey_summary(jid), "mode": provider.mode}

    # --- the Jobs view ------------------------------------------------------------------------------

    def latest_search(self, profile_id: str) -> dict[str, Any] | None:
        runs = self._space().runs(profile_id, kind="search")
        return runs[0] if runs else None

    def rows(self, profile_id: str, search_run_id: str | None = None) -> dict[str, Any]:
        """Every assessed job of the profile's current search, with reassessments applied, plus its state."""
        space = self._space()
        base = space.run(search_run_id) if search_run_id else (space.runs(profile_id, kind="search") or [None])[0]
        if base is None or base["profile_id"] != profile_id:
            return {"search": None, "rows": [], "counts": None}
        results = json.loads((space.run_dir(base) / "results.json").read_text(encoding="utf-8"))
        rows: dict[str, Row] = {r["posting_id"]: Row(r, space.run_dir(base), base["run_id"]) for r in results["results"]}
        for re_run in sorted((r for r in space.runs(profile_id, kind="reassessment") if r["search_run_id"] == base["run_id"]),
                             key=lambda r: r["started_at"]):
            d = space.run_dir(re_run)
            if d is None or not (d / "results.json").exists():
                continue
            for r in json.loads((d / "results.json").read_text(encoding="utf-8"))["results"]:
                rows[r["posting_id"]] = Row({**r, "reassessed_in": re_run["run_id"]}, d, re_run["run_id"])
        store, mem = space.store(profile_id), MemoryStore(space)
        dismissed = {d["posting_id"] for d in space.dismissed(profile_id)}
        out = []
        for pid, row in rows.items():
            r = dict(row.data)
            q = store.queue_entry(pid)
            r["prepared"] = bool(q and q["package_usable"])
            r["dismissed"] = pid in dismissed
            r["paused"] = mem.is_paused(profile_id, pid)
            r["memory"] = mem.for_job(profile_id, pid)
            r["search_dir"], r["row_run_id"] = str(row.search_dir), row.search_run_id
            out.append(r)
        return {"search": base, "rows": out, "counts": results["outcome"].get("counts"),
                "outcome": results["outcome"]}

    def recommendations(self, profile_id: str, search_run_id: str | None = None) -> list[dict[str, Any]]:
        """Recommended, not dismissed, not prepared, not paused, in the Scout's order (prepared/dismissed ones leave
        the list, so the next assessed match fills the slot)."""
        data = self.rows(profile_id, search_run_id)
        return [r for r in data["rows"] if r["disposition"] == "recommended" and not r["prepared"]
                and not r["dismissed"] and not r["paused"]]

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

    def dismiss(self, profile_id: str, row: dict[str, Any]) -> None:
        self._space().dismiss(profile_id, row["posting_id"], row.get("row_run_id"), row.get("title") or "",
                              row.get("employer") or "")

    def restore(self, profile_id: str, posting_id: str) -> None:
        self._space().restore(profile_id, posting_id)

    def trash(self, profile_id: str) -> list[dict[str, Any]]:
        return self._space().dismissed(profile_id)

    # --- preparation ----------------------------------------------------------------------------------

    def prepare(self, profile_id: str, search_dir: str, posting_id: str, *, new_version: bool = False,
                on_event: Callable | None = None) -> dict[str, Any]:
        from aiapply.workspace import load_search, prepare_selected, reuse_decision, text_sha, _posting_for
        space = self._space()
        sd = Path(search_dir)
        if not space.contains(sd):
            raise PermissionError("that search is not part of this account")
        cand = space.candidate(profile_id)
        store = space.store(profile_id)
        search = load_search(sd)
        row = next((r for r in search["results"]["results"] if r["posting_id"] == posting_id), None)
        if row is None or row.get("disposition") != "recommended":
            return {"status": "refused", "detail": "this job is not a current recommendation", "requests": 0}
        if MemoryStore(space).is_paused(profile_id, posting_id):
            return {"status": "needs_answer", "detail": "answer the saved question for this job first", "requests": 0}
        # Reuse before anything paid (no provider is built for a reuse).
        entry = json.loads((sd / row["brief_file"]).read_text(encoding="utf-8"))
        posting, _ = _posting_for(entry)
        kind, existing, why = reuse_decision(store, posting_id, cand.profile.version,
                                             text_sha(posting.text) if posting else None)
        if kind == "reuse" and not new_version:
            return {"status": "existing_package", "detail": why, "requests": 0, "existing": existing,
                    "spent_usd": 0.0}
        problems = runtime_problems(self.app)
        if problems:
            raise ConfigProblem(" ".join(problems))
        root_search = search["results"].get("reassessment_of") or search["results"]["run_id"]
        journey, jkind = self._prep_journey(space, profile_id, root_search, open_new=True)
        run_id = new_run_id("prep")
        provider = make_provider("preparation", {"profile_id": profile_id, "posting_id": posting_id, "run_id": run_id})
        budget = make_budget(self.ledger, account_id=space.account.account_id, journey_id=journey["journey_id"],
                             run_id=run_id, phase="preparation", phase_cap=None, mode=provider.mode, model=DEFAULT_MODEL)
        if budget is None:
            raise ConfigProblem("No balance is available for this preparation: " + json.dumps(
                self.ledger.available(space.account.account_id, journey["journey_id"], "preparation")))
        client = None
        if (entry["brief"].get("source")):
            _reg, client = make_sources([entry["brief"]["employer"]])
        res = prepare_selected(sd, posting_id, cand, provider, store=store, budget=budget,
                               hooks=self._hooks(space, cand, "preparer", run_id), max_reviews=MAX_REVIEWS,
                               availability_client=client, on_event=on_event, new_version=new_version, run_id=run_id,
                               context={"account_journey": journey["journey_id"], "journey_kind": jkind,
                                        "provider_mode": provider.mode})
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
        base = data["search"]
        journey = self.ledger.search_journey(space.account.account_id, base["run_id"])
        if journey is None:
            journey = self.ledger.journey(self.ledger.open_journey(space.account.account_id, profile_id, "search",
                                                                   search_run_id=base["run_id"]))
        status = "answered" if last["status"] == "answered" else last["status"]
        note = (f"RESUMED AFTER THE CANDIDATE RESPONDED. This is a workflow event; you did not choose it. Reassess only "
                f"posting {posting_id} ({row.get('title')} at {row.get('employer')}). Your earlier question "
                f"({last['clar_id']}) is now {status}; check_history shows the saved question and answer. Record one "
                "disposition for this posting, then finish_search.")
        return self.find_jobs(profile_id, on_event, focus={
            "journey_id": journey["journey_id"], "employers": [row.get("employer")], "posting_id": posting_id,
            "note": note, "search_run_id": base["run_id"], "title": row.get("title"), "employer": row.get("employer")})

    # --- memory ------------------------------------------------------------------------------------

    def memory(self, profile_id: str) -> list[dict[str, Any]]:
        space = self._space()
        if space.profile_row(profile_id) is None:
            raise PermissionError("that profile is not in this account")
        mem = MemoryStore(space)
        return [{**r, "uses": mem.uses(r["clar_id"]), "revisions": mem.revisions(r["clar_id"])}
                for r in mem.all(profile_id)]

    def answer(self, profile_id: str, clar_id: str, text: str, scope: str = "job"):
        return MemoryStore(self._space()).answer(clar_id, profile_id, text, scope)

    def skip(self, profile_id: str, clar_id: str):
        return MemoryStore(self._space()).skip(clar_id, profile_id)

    def delete_memory(self, profile_id: str, clar_id: str):
        return MemoryStore(self._space()).delete(clar_id, profile_id)

    def confirm_memory(self, profile_id: str, clar_id: str):
        space = self._space()
        return MemoryStore(space).confirm(clar_id, profile_id, space.profile_row(profile_id)["current_version"])

    # --- prepared applications, attention, deletion ------------------------------------------------------

    def prepared(self, profile_id: str) -> list[dict[str, Any]]:
        space = self._space()
        out = []
        for p in space.store(profile_id).queued_packages():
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
            if r["status"] in ("needs_attention", "technical_failure", "stopped", "stopped_budget", "held") \
                    and store.queue_entry(r["posting_id"]) is None:
                d = space.run_dir(r)
                outcome = {}
                if d is not None and (d / "trace.json").exists():
                    outcome = json.loads((d / "trace.json").read_text(encoding="utf-8")).get("outcome", {})
                out.append({**r, "outcome": outcome})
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
