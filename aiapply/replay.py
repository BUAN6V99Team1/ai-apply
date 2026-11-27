"""Read-only replay adapter for the public demo (M4a).

Loads only the curated, tracked runs listed in ``CATALOG`` from ``evidence/`` and turns each
trace into decision records: what the agent had just learned, which tools it could choose,
what it selected, and what happened. Every fact shown comes from the recorded trace or a
tracked artifact; nothing here calls a model, touches the job-history database, or reads a
path supplied by a visitor.

Supported trace formats: ``aiapply-scout-trace-v1`` (M1a), ``aiapply-workflow-trace-v1`` (M1b),
``aiapply-preparer-demo-trace-v1`` (M1b demo), and ``aiapply-workflow-trace-v2`` (M2+). Fields
an older format did not record are reported as ``None`` and shown as "not recorded in this run".
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path, PurePosixPath
from typing import Any

from aiapply.evidence import REPO_ROOT

EVIDENCE = REPO_ROOT / "evidence"
NOT_RECORDED = "not recorded in this run"
ALLOWED_SUFFIXES = {".pdf", ".json", ".md"}
LOOPS = {"scout": "aiapply/scout/agent.py::run_scout", "preparer": "aiapply/preparer/agent.py::run_preparer"}

# The only runs the public demo can open. Paths are relative to evidence/.
CATALOG: list[dict[str, Any]] = [
    {"key": "m1b-live", "demo": "A", "title": "LIVE two-agent handoff (M1b)", "mode": "LIVE",
     "bundle": "workflow/LIVE-strong-fit-0388-wf-20261116T014129Z-ec0e1c", "trace": "trace.json",
     "summary": "The Scout reads a saved posting and the candidate evidence, then hands off. The Preparer drafts, "
                "renders a 2-page résumé and a 1-page letter, is refused once at the queue, reads the posting, and "
                "re-queues the same versions.",
     "key_events": [9, 21, 25, 27, 29]},
    {"key": "m2-live", "demo": "B", "title": "LIVE judge feedback cycle (M2)", "mode": "LIVE",
     "bundle": "workflow/LIVE-m2-planted-claim-0388-wf-20261116T025741Z-eb465c", "trace": "trace.json",
     "summary": "Starts from a SEEDED résumé that says the candidate led a team. The judge blocks it, the Preparer "
                "rewrites the sentence, the recheck is clear, and the corrected pair is queued.",
     "key_events": [9, 12, 18, 21, 23, 25]},
    {"key": "scripted-overlong", "demo": "C", "title": "SCRIPTED 3-page → 1-page résumé revision", "mode": "SCRIPTED",
     "bundle": "preparer/SCRIPTED-overlong-revision", "trace": "trace.json", "artifact_prefix": "",
     "summary": "A test-supplied 3-page résumé is rendered and measured, refused at the queue, revised, and re-rendered "
                "at 1 page. The renderer and page counts are real; the tool choices were written by a test script.",
     "key_events": [4, 12, 14, 16, 18]},
    {"key": "scripted-return", "demo": "C", "title": "SCRIPTED Preparer → Scout return", "mode": "SCRIPTED",
     "bundle": "workflow/SCRIPTED-fresh-return-path-wf-20261116T013007Z-6248a4", "trace": "trace.json",
     "summary": "A planted wrong 'met' status in the Scout's brief is caught by the Preparer, which returns the job; "
                "the Scout sees the return and rejects. The tool choices were written by a test script.",
     "key_events": [7, 15, 19, 21]},
    {"key": "m1a-live", "demo": None, "title": "LIVE Scout after a duplicate search (M1a)", "mode": "LIVE",
     "bundle": "scout", "trace": "LIVE-duplicate-history-scout-20261116T002737Z-579fb0.json",
     "summary": "After a seeded search showing an already-reviewed posting, the Scout looks elsewhere and asks a "
                "clarifying question about a required credential (policy in effect at the time).",
     "key_events": []},
    {"key": "m2-scripted", "demo": None, "title": "SCRIPTED judge cycle (M2 counterpart)", "mode": "SCRIPTED",
     "bundle": "workflow/SCRIPTED-m2-planted-claim-0388-wf-20261116T022123Z-061467", "trace": "trace.json",
     "summary": "The scripted version of Demo B, including a queue refusal while a blocking finding is unresolved.",
     "key_events": []},
    {"key": "m3-run1", "demo": None, "title": "SCRIPTED job-board run 1: find, prepare, verify, queue (M3)",
     "mode": "SCRIPTED", "bundle": "m3/walkthrough/run-1", "trace": "trace.json",
     "summary": "Fictional fixture board. The Scout finds a posting, the package is queued after a simulated "
                "availability check, and the provider's application link is kept.", "key_events": []},
    {"key": "m3-run2", "demo": None, "title": "SCRIPTED job-board run 2: the job is remembered (M3)",
     "mode": "SCRIPTED", "bundle": "m3/walkthrough/run-2", "trace": "trace.json",
     "summary": "Same database: the posting shows as awaiting review with its existing package.", "key_events": []},
    {"key": "m3-closed", "demo": None, "title": "SCRIPTED job-board posting closes before queueing (M3)",
     "mode": "SCRIPTED", "bundle": "m3/closed-during-prep/run", "trace": "trace.json",
     "summary": "The posting was open when read and closed at queue time; the package was held.", "key_events": []},
]
BY_KEY = {c["key"]: c for c in CATALOG}

# Human assessment recorded in docs/incident_log.md (INC-005); shown separately from any judge output.
M2_MEASURED_RESULTS_NOTE = (
    "Found by inspection after the run (not by the judge): the Preparer's revision also changed the summary from "
    "\"slotting analysis with a measured result\" to \"… with measured results\". The evidence (job-01) records one "
    "measured result (picks per labor hour rose from 118 to 131), so the plural is unsupported as worded, but minor "
    "and advisory-level. The judge's recorded verdict for this pair was CLEAR with no findings. Source: "
    "docs/incident_log.md, INC-005.")


# --- artifacts -------------------------------------------------------------------------------

def bundle_dir(key: str) -> Path:
    return (EVIDENCE / BY_KEY[key]["bundle"]).resolve()


def resolve_artifact(key: str, ref: str | None) -> Path | None:
    """Map a recorded reference to a tracked file inside the run's evidence bundle, or None.

    Accepts portable v2 refs ("preparer-1/renders/resume-v2.pdf"), old runs/ paths, and Windows
    separators. Rejects anything outside the bundle or with a non-allowlisted suffix.
    """
    if not ref:
        return None
    root = bundle_dir(key)
    parts = [p for p in PurePosixPath(str(ref).replace("\\", "/")).parts if p not in ("", ".")]
    if ".." in parts:
        return None
    name = root.name
    if name in parts:  # e.g. runs/workflow/live/<bundle-name>/preparer-1/package
        parts = parts[parts.index(name) + 1:]
    elif parts and parts[0] == "runs":
        return None
    candidate = (root.joinpath(*parts)).resolve() if parts else root
    if root not in candidate.parents or candidate.suffix.lower() not in ALLOWED_SUFFIXES or not candidate.is_file():
        return None
    return candidate


def _prefix(key: str) -> str:
    return BY_KEY[key].get("artifact_prefix", "preparer-1")


def _join(key: str, rel: str) -> str:
    p = _prefix(key)
    return f"{p}/{rel}" if p else rel


# --- loading ---------------------------------------------------------------------------------

@lru_cache(maxsize=None)
def load_trace(key: str) -> dict[str, Any]:
    path = resolve_artifact(key, BY_KEY[key]["trace"])
    if path is None:
        raise FileNotFoundError(f"trace for {key} is not in the evidence bundle")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def tool_sets(key: str) -> dict[str, Any]:
    path = resolve_artifact(key, "tool_sets.json")
    return json.loads(path.read_text(encoding="utf-8")) if path else {}


def trace_format(key: str) -> str:
    return load_trace(key).get("trace_format", "unknown")


# --- decisions -------------------------------------------------------------------------------

@dataclass
class Decision:
    id: str
    seq: int | None
    step: int | None
    agent: str  # scout | preparer
    selected_by: str  # LIVE | SCRIPTED
    tool: str
    arguments: dict[str, Any]
    why: str | None
    preceding: dict[str, Any] | None  # {"origin", "seq", "summary", "raw", "derived"}
    offered: list[str] | None
    offered_source: str
    result: dict[str, Any] | None  # {"ok", "summary", "raw", "seq"}
    side_events: list[dict[str, Any]] = field(default_factory=list)
    after: dict[str, Any] | None = None  # next step: {"seq", "summary"}
    artifacts: list[str] = field(default_factory=list)
    loop: str = ""
    cost: dict[str, Any] | None = None

    @property
    def label(self) -> str:
        where = f"#{self.seq}" if self.seq is not None else f"step {self.step}"
        status = "" if self.result is None or self.result.get("ok", True) else " (refused/failed)"
        return f"{where} · {self.agent.title()} · {self.tool}{status}"


def _origin(ev: dict[str, Any]) -> str:
    kind, actor, tool = ev.get("kind"), ev.get("actor", ""), ev.get("tool")
    if kind == "model_input":
        return "scenario setup (seeded)" if "seeded" in actor else "workflow message"
    if kind in ("handoff", "return"):
        return "workflow handoff" if kind == "handoff" else "workflow return"
    if kind == "seeded_observation":
        return "scenario setup (seeded)"
    if kind == "observation":
        if tool == "render_draft" and ev.get("ok"):
            return "renderer measurement"
        if tool == "request_review" and ev.get("ok"):
            return "independent judge (validated by code)"
        if not ev.get("ok"):
            return "enforced code check"
        return "tool result"
    return actor or kind or "event"


def summarize(tool: str | None, result: Any, ok: bool = True) -> str:
    """A short, readable summary of a recorded tool result."""
    r = result if isinstance(result, dict) else {}
    if not ok:
        problems = r.get("problems") or []
        head = r.get("error", "refused")
        return head + (": " + "; ".join(problems[:3]) if problems else "") + (
            f" — reason: {r['reason']}" if r.get("reason") else "")
    if tool == "render_draft":
        return f"Rendered {r.get('version')}: {r.get('measured_pages')} page(s), limit {r.get('page_limit')}, " \
               f"{'within limit' if r.get('within_limit') else 'OVER the limit'}."
    if tool == "request_review" and r.get("status") == "invalid":
        rv = r.get("reviewed", {})
        errs = r.get("validation_errors") or r.get("validation_problems") or []
        return f"Judge review {r.get('review_id')}: INVALID for {rv.get('resume_version')} + " \
               f"{rv.get('cover_letter_version')} (output failed code validation: {'; '.join(errs)[:160]})."
    if tool == "request_review":
        b, a = len(r.get("blocking_findings", [])), len(r.get("advisory_findings", []))
        rv = r.get("reviewed", {})
        return f"Judge review {r.get('review_id')}: {str(r.get('status', '')).upper()} for " \
               f"{rv.get('resume_version')} + {rv.get('cover_letter_version')} ({b} blocking, {a} advisory)."
    if tool == "queue_for_review":
        pkg = r.get("package", {})
        docs = pkg.get("documents", {})
        return "Queued for human review: " + ", ".join(f"{d['version']} ({d['measured_pages']} p.)" for d in docs.values())
    if tool in ("save_resume_draft", "save_cover_letter_draft"):
        ch = r.get("changes_from_previous")
        return f"Saved {r.get('saved')}" + (f" ({ch['characters_before']}→{ch['characters_after']} characters)" if ch else "") + "."
    if tool == "get_candidate_evidence":
        return f"{len(r.get('records', []))} evidence records (profile {r.get('profile_version')})."
    if tool == "read_posting":
        return f"Read posting {r.get('posting_id')}: {r.get('title')} at {r.get('employer')}."
    if tool == "search_postings":
        res = r.get("results", [])
        new = r.get("not_previously_reviewed_count")
        return f"{r.get('employer')}: {len(res)} result(s)" + (f", {new} not previously reviewed" if new is not None else "") + "."
    if tool == "list_employers":
        return f"{len(r.get('employers', []))} configured employers."
    if tool == "check_history":
        db = r.get("database") or {}
        return f"History for {r.get('posting_id')}: " + (f"state {db.get('state')}" if db else f"{len(r.get('entries', []))} entries") + "."
    if tool == "get_draft":
        return f"Read draft {r.get('version')} (saved by {r.get('saved_by')})."
    if tool == "inspect_render":
        return f"Text of page {r.get('page')} of {r.get('of_pages')} for {r.get('version')}."
    if tool == "recommend_posting":
        b = r.get("brief", {})
        return f"Recommended {b.get('posting_id')} ({b.get('title')}, {b.get('employer')}); brief saved, Preparer not started."
    if tool == "skip_posting":
        return f"Skipped {r.get('skip', {}).get('posting_id')}: {r.get('skip', {}).get('reason', '')}"
    if tool == "ask_candidate":
        return f"Question recorded for {r.get('question', {}).get('posting_id')}: {r.get('question', {}).get('question', '')}"
    if tool == "finish_search":
        return f"Search finished: {r.get('search', {}).get('counts', {})}"
    if tool == "handoff_to_preparer":
        return f"Handoff accepted: brief for {r.get('brief', {}).get('posting_id')}."
    if tool == "record_rejection":
        return f"Rejection recorded: {r.get('rejection', {}).get('reason', '')}"
    if tool == "request_clarification":
        return f"Clarification requested: {r.get('clarification', {}).get('question', '')}"
    if tool == "return_to_scout":
        return f"Returned to the Scout: {r.get('return', {}).get('reason', '')}"
    return ", ".join(f"{k}: {str(v)[:60]}" for k, v in list(r.items())[:3]) or "(no details)"


def _event_summary(ev: dict[str, Any]) -> str:
    kind = ev.get("kind")
    if kind == "model_input":
        text = ev.get("content", "")
        return text[:400] + ("…" if len(text) > 400 else "")
    if kind == "observation":
        return summarize(ev.get("tool"), ev.get("result"), ev.get("ok", True))
    if kind == "handoff":
        b = ev.get("brief", {})
        return f"Handoff from the Scout: brief for {b.get('posting_id')} ({b.get('title')}, {b.get('employer')})."
    if kind == "return":
        return f"Returned by the Preparer: {ev.get('return', {}).get('reason', '')}"
    if kind == "review":
        return f"Judge {ev.get('review_id')}: {str(ev.get('status')).upper()} ({len(ev.get('findings') or [])} finding(s)); " \
               f"code validation {'passed' if (ev.get('code_validation') or {}).get('ok') else 'failed or not run'}."
    if kind == "availability_check":
        return f"Availability: {str(ev.get('result')).upper()} at {ev.get('checked_at')} — {ev.get('reason')}"
    if kind in ("terminal", "stop"):
        return f"{str(ev.get('actor', '')).title()} {ev.get('status')}: {ev.get('stop_reason')} — {ev.get('detail', '')}"
    if kind in ("seeded_brief", "seeded_draft"):
        return f"SEEDED {kind.replace('seeded_', '')}: {ev.get('label') or ev.get('note', '')}"
    if kind == "reservation":
        return f"Reservation: {ev.get('result')}"
    if kind in ("source_fetch", "source_fetch_posting"):
        return f"Provider response: {'ok' if ev.get('ok') else 'failed'} ({(ev.get('request') or {}).get('url')})"
    return f"{ev.get('actor')}: {kind}"


def _agent_of(ev: dict[str, Any]) -> str | None:
    if ev.get("kind") == "tool_call":
        return "scout" if ev.get("actor", "").startswith("scout") else "preparer"
    return ev.get("agent")


def _decisions_from_timeline(key: str | None, t: dict[str, Any], sets: dict[str, Any] | None = None) -> list[Decision]:
    events = t["timeline"]
    for i, e in enumerate(events, 1):
        e.setdefault("seq", i)
    by_seq = {e["seq"]: e for e in events}
    run_mode = "LIVE" if str(t.get("mode", "")).startswith("LIVE") else "SCRIPTED"
    sets = sets if sets is not None else tool_sets(key)
    loops = {**LOOPS, **(t.get("decision_points") or {})}
    out: list[Decision] = []
    for idx, e in enumerate(events):
        if e.get("kind") != "tool_call":
            continue
        agent = _agent_of(e)
        # Preceding observation: recorded link (v2), else the latest observation for this agent (derived).
        preceding = None
        if e.get("preceding_event") in by_seq:
            p = by_seq[e["preceding_event"]]
            preceding = {"origin": _origin(p), "seq": p["seq"], "summary": _event_summary(p), "raw": p, "derived": False}
        else:
            for p in reversed(events[:idx]):
                if (p.get("kind") == "observation" and p.get("agent") == agent) or \
                   (agent == "preparer" and p.get("kind") in ("handoff", "seeded_draft")) or \
                   (agent == "scout" and p.get("kind") == "return"):
                    preceding = {"origin": _origin(p), "seq": p["seq"], "summary": _event_summary(p), "raw": p,
                                 "derived": True}
                    break
            if preceding is None and agent == "scout" and t.get("scout_seeded_observations"):
                s = t["scout_seeded_observations"][0]
                preceding = {"origin": "scenario setup (seeded)", "seq": None, "derived": True, "raw": s,
                             "summary": f"SEEDED: {s['tool']}({json.dumps(s['arguments'])}) → " + summarize(s["tool"], s["result"])}
        # Result: the matching observation; record side events (judge, checks, provider, database) in between.
        result, side = None, []
        for nxt in events[idx + 1:]:
            if nxt.get("kind") == "tool_call":
                break
            if nxt.get("kind") == "observation" and nxt.get("agent") == agent and nxt.get("agent_step") == e.get("agent_step"):
                result = {"ok": nxt.get("ok", True), "summary": _event_summary(nxt), "raw": nxt.get("result"), "seq": nxt["seq"]}
                continue
            if result is None or nxt.get("kind") in ("terminal", "stop", "handoff", "return", "reservation"):
                side.append({"seq": nxt["seq"], "origin": _origin(nxt) if nxt.get("kind") != "review" else "independent judge",
                             "summary": _event_summary(nxt), "raw": nxt})
        after = next(({"seq": n["seq"], "summary": f"Next decision: {_agent_of(n).title()} → {n.get('tool')}"}
                      for n in events[idx + 1:] if n.get("kind") == "tool_call"), None)
        ts = e.get("tool_set")
        offered = sets.get(ts, {}).get("tool_names") if ts else None
        arts = list((by_seq.get(result["seq"]) or {}).get("artifacts") or []) if result else []
        if not arts and result and result.get("ok") and key is not None:
            arts = _conventional_artifacts(key, e.get("tool"), result.get("raw") or {})
        out.append(Decision(
            id=f"e{e['seq']}", seq=e["seq"], step=e.get("agent_step"), agent=agent,
            selected_by="LIVE" if e.get("selected_by", run_mode).startswith("LIVE") else "SCRIPTED",
            tool=e["tool"], arguments=e.get("arguments") or {}, why=e.get("why"), preceding=preceding,
            offered=offered, offered_source=f"tool_sets.json → {ts}" if offered else NOT_RECORDED,
            result=result, side_events=side, after=after, artifacts=arts, loop=loops.get(agent, ""), cost=e.get("cost")))
    return out


def _conventional_artifacts(key: str, tool: str | None, r: dict[str, Any]) -> list[str]:
    """For v1 traces (no artifact field): the files the tool is known to have written, if tracked."""
    if tool in ("save_resume_draft", "save_cover_letter_draft") and r.get("saved"):
        refs = [_join(key, f"drafts/{r['saved']}.json")]
    elif tool == "render_draft" and r.get("version"):
        refs = [_join(key, f"renders/{r['version']}.pdf")]
    elif tool == "queue_for_review":
        refs = [_join(key, f"package/{f}") for f in ("resume.pdf", "cover_letter.pdf", "evidence_brief.md", "manifest.json")]
    else:
        refs = []
    return [ref for ref in refs if resolve_artifact(key, ref) is not None]


def _decisions_from_scout_steps(key: str, t: dict[str, Any]) -> list[Decision]:
    out, prev = [], None
    seeded = t.get("seeded_observations") or []
    for s in t["steps"]:
        if "model_action" not in s:
            continue
        a = s["model_action"]
        if prev is None and seeded:
            sd = seeded[0]
            preceding = {"origin": "scenario setup (seeded)", "seq": None, "derived": False, "raw": sd,
                         "summary": f"SEEDED: {sd['tool']}({json.dumps(sd['arguments'])}) → " + summarize(sd["tool"], sd["result"])}
        elif prev is not None:
            preceding = {"origin": "tool result", "seq": None, "derived": True, "raw": prev["observation"],
                         "summary": f"step {prev['step']}: " + summarize(prev["model_action"]["tool"], prev["observation"])}
        else:
            preceding = None
        obs = s.get("observation")
        out.append(Decision(
            id=f"s{s['step']}", seq=None, step=s["step"], agent="scout",
            selected_by="LIVE" if str(t.get("mode", "")).startswith("LIVE") else "SCRIPTED",
            tool=a["tool"], arguments=a.get("arguments") or {}, why=a.get("why"), preceding=preceding,
            offered=None, offered_source=NOT_RECORDED,
            result=None if obs is None else {"ok": "error" not in obs, "summary": summarize(a["tool"], obs, "error" not in obs),
                                              "raw": obs, "seq": None},
            loop=t.get("decision_point", LOOPS["scout"]), cost=s.get("cost")))
        prev = s
    for d, n in zip(out, out[1:]):
        d.after = {"seq": None, "summary": f"Next decision: step {n.step}, Scout selected {n.tool}"}
    if out:
        term = t.get("terminal", {})
        out[-1].after = {"seq": None, "summary": f"Run ended: {term.get('status')} ({term.get('stop_reason')})"}
    return out


def decisions_for_trace(trace: dict[str, Any], sets: dict[str, Any]) -> list[Decision]:
    """Decisions for a workspace run that is not in CATALOG (artifact refs are relative to its own folders)."""
    return _decisions_from_timeline(None, json.loads(json.dumps(trace)), sets)


@lru_cache(maxsize=None)
def decisions(key: str) -> tuple[Decision, ...]:
    t = load_trace(key)
    if "timeline" in t:
        return tuple(_decisions_from_timeline(key, json.loads(json.dumps(t))))
    return tuple(_decisions_from_scout_steps(key, t))


def decision_by_seq(key: str, seq: int) -> Decision | None:
    return next((d for d in decisions(key) if d.seq == seq), None)


def run_facts(key: str) -> dict[str, Any]:
    t = load_trace(key)
    b = t.get("budget", {})
    out = t.get("outcome") or {"status": t.get("terminal", {}).get("status"), "stop_reason": t.get("terminal", {}).get("stop_reason")}
    return {"format": t.get("trace_format"), "mode": t.get("mode"), "run_id": t.get("workflow_run_id") or t.get("run_id"),
            "started_at": t.get("started_at"), "outcome": out, "requests": b.get("requests_sent"),
            "known_spend_usd": b.get("known_spend_usd") if str(t.get("mode", "")).startswith("LIVE") else 0.0,
            "models": sorted({(e.get("cost") or {}).get("api_reported_model") for e in t.get("timeline", [])
                              if (e.get("cost") or {}).get("api_reported_model")} or
                             ({t.get("model")} if t.get("model") else set()))}


# --- packages for the review queue ---------------------------------------------------------------

PACKAGE_RUNS = ["m2-live", "m1b-live", "m3-run1", "m2-scripted", "scripted-overlong"]


def _package_dir_ref(key: str) -> str:
    return _join(key, "package")


@dataclass
class QueueItem:
    key: str
    run_title: str
    mode: str
    posting_id: str
    title: str
    employer: str
    source_kind: str
    status: str
    judge: str
    availability: str | None
    files: dict[str, Path]
    manifest: dict[str, Any] | None
    held_reason: str | None = None


def _source_kind(posting: dict[str, Any]) -> str:
    jb = posting.get("job_board")
    if jb:
        return ("Fictional fixture job board (simulated provider responses)" if "SIMULATED" in jb.get("retrieval", "")
                else f"Real employer board ({jb.get('provider')}), observed {jb.get('retrieved_at')}")
    return "Fictional saved posting (synthetic fixture)"


def queue_items() -> list[QueueItem]:
    items = []
    for key in PACKAGE_RUNS:
        mpath = resolve_artifact(key, f"{_package_dir_ref(key)}/manifest.json")
        if mpath is None:
            continue
        m = json.loads(mpath.read_text(encoding="utf-8"))
        files = {n: p for n in ("resume.pdf", "cover_letter.pdf", "evidence_brief.md", "manifest.json")
                 if (p := resolve_artifact(key, f"{_package_dir_ref(key)}/{n}")) is not None}
        j = m.get("independent_judge")
        if isinstance(j, dict) and j.get("status") == "CLEAR":
            rv = j.get("reviewed", {})
            judge = f"Judge CLEAR ({j.get('review_id')}) for exactly {rv.get('resume_version')} + {rv.get('cover_letter_version')}"
        else:
            judge = "Not reviewed by the judge: this package was queued before the judge existed (M1b)"
        av = m.get("availability")
        items.append(QueueItem(
            key=key, run_title=BY_KEY[key]["title"], mode=m.get("mode", BY_KEY[key]["mode"]),
            posting_id=m["posting"]["posting_id"], title=m["posting"]["title"], employer=m["posting"]["employer"],
            source_kind=_source_kind(m["posting"]), status="Awaiting human approval (unapproved draft)", judge=judge,
            availability=None if not av else f"{av['result'].upper()} at {av['checked_at']} ({av['mode']})",
            files=files, manifest=m))
    # A held job: drafts kept, nothing queued.
    t = load_trace("m3-closed")
    check = next((e for e in t["timeline"] if e.get("kind") == "availability_check"), None)
    if check:
        brief = next(e["brief"] for e in t["timeline"] if e.get("kind") == "handoff")
        reviews = [e for e in t["timeline"] if e.get("kind") == "review"]
        last = reviews[-1] if reviews else None
        judge = (f"Judge {str(last['status']).upper()} ({last['review_id']}); the hold came from the availability check"
                 if last else "No judge review recorded")
        drafts = {n: p for n in ("resume-v1.json", "cover_letter-v1.json")
                  if (p := resolve_artifact("m3-closed", f"preparer-1/drafts/{n}")) is not None}
        items.append(QueueItem(
            key="m3-closed", run_title=BY_KEY["m3-closed"]["title"], mode="SCRIPTED", posting_id=check["identity"],
            title=brief["title"], employer=brief["employer"], source_kind=_source_kind({"job_board": brief.get("source")}),
            status="Held: not queued", judge=judge,
            availability=f"{check['result'].upper()} at {check['checked_at']} ({check['mode']})",
            files=drafts, manifest=None, held_reason=check["reason"]))
    return items


# --- M3 availability example ------------------------------------------------------------------------

def availability_example() -> dict[str, Any]:
    cap = json.loads((EVIDENCE / "sources" / "LIVE-generic-page-vs-endpoint-20261116T034124Z.json").read_text(encoding="utf-8"))
    neg = json.loads((EVIDENCE / "sources" / "LIVE-negative-control.json").read_text(encoding="utf-8"))
    closed = next(r for r in neg["results"] if r["identity"] == "greenhouse:samsara:1")
    return {"capture": cap, "check": closed,
            "source_files": ["evidence/sources/LIVE-generic-page-vs-endpoint-20261116T034124Z.json",
                             "evidence/sources/LIVE-negative-control.json"]}


def draft_passage(key: str, version: str, location: str) -> str | None:
    """Text of one résumé passage (e.g. 'summary' or 'sections[1].entries[0].bullets[0]') from a tracked draft.

    Uses the same location scheme as aiapply/judge.py::passages, without importing the model-calling code.
    """
    path = resolve_artifact(key, _join(key, f"drafts/{version}.json"))
    if path is None:
        return None
    content = json.loads(path.read_text(encoding="utf-8"))["content"]
    if location == "summary":
        return content["summary"]["text"]
    import re
    m = re.fullmatch(r"sections\[(\d+)\]\.entries\[(\d+)\]\.bullets\[(\d+)\]", location)
    if not m:
        return None
    i, j, k = map(int, m.groups())
    try:
        return content["sections"][i]["entries"][j]["bullets"][k]["text"]
    except (IndexError, KeyError):
        return None
