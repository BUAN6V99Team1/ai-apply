"""Plain-language stories of recorded runs, for the workspace pages.

Everything here is built from recorded trace events and saved files: no model call, no guessing. When a fact
was not recorded, the functions say so ("not recorded for this run") instead of filling it in. Internal names
(tool names, statuses, IDs) are translated for the main presentation; the pages keep the originals under
Technical details.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable

# --- vocabulary -------------------------------------------------------------------------------------------

ACTIONS = {
    # Scout
    "list_employers": "Listed the employers",
    "search_postings": "Searched an employer's postings",
    "next_candidates": "Asked for the next batch of candidates",
    "read_posting": "Read a posting",
    "get_candidate_evidence": "Reviewed the candidate's evidence",
    "check_history": "Checked earlier decisions",
    "recommend_posting": "Recommended a job",
    "skip_posting": "Skipped a job",
    "ask_candidate": "Asked the candidate a question",
    "finish_search": "Ended the search",
    "handoff_to_preparer": "Handed the job to the Preparer",
    "record_rejection": "Rejected a job",
    # Preparer
    "save_resume_draft": "Wrote a résumé draft",
    "save_cover_letter_draft": "Wrote a cover letter draft",
    "get_draft": "Reopened a draft",
    "render_draft": "Rendered a draft to PDF",
    "inspect_render": "Read a rendered page",
    "request_review": "Asked the Judge for a review",
    "queue_for_review": "Saved the application for your review",
    "return_to_scout": "Sent the job back for another look",
    "request_clarification": "Asked the candidate a question",
}

ISSUES = {
    "unsupported_claim": "Claim not supported by the evidence",
    "inflated_responsibility": "Overstated responsibility",
    "contradiction": "Contradicts the evidence",
    "missing_qualifier": "A qualifier was dropped",
    "omitted_relevant_evidence": "Relevant evidence left out",
    "requirement_not_evidenced": "Posting requirement not shown in the evidence",
    "review_validation_failed": "Review could not be validated",
}

REVIEW = {"blocked": "Changes needed", "clear": "Passed review", "invalid": "Review could not be validated"}

REQ_STATUS = {"met": "Met", "not_established": "Not established by the evidence", "contradicted": "Contradicted",
              "candidate_confirmed": "Confirmed by your answer", "accepted_by_preference": "Accepted by your preference"}

DISPOSITION = {"recommended": "Recommended", "skipped": "Skipped (not a match)", "needs_answer": "Paused for your answer",
               "held": "On hold", "rejected": "Rejected"}

RUN_KIND = {"search": "Job search", "continuation": "Search continued", "reassessment": "Reassessment after your answer",
            "preparation": "Application preparation"}

RUN_STATUS = {
    "queued": "Ready for your review",
    "returned_to_scout": "Needs another look",
    "needs_attention": "Needs another look",
    "technical_failure": "Stopped by a technical problem",
    "held": "Held when saving",
    "stopped_budget": "Stopped at the spending limit",
    "stopped": "Stopped early",
    "search_finished": "Search finished",
    "search_complete": "Search finished",
    "needs_answer": "Waiting for your answer",
    "deleted": "Deleted",
    "existing_package": "Reopened a saved application",
}

STOP = {
    "target_reached": "It reached the target of {target} matches.",
    "candidates_exhausted": "No promising candidates remained on the configured job boards.",
    "model_judged_rest_irrelevant": "The Scout judged the remaining candidates not worth reading.",
    "model_finished": "The Scout ended the search before reaching the target.",
    "budget_limit": "The search reached its spending limit.",
    "step_limit": "The search reached its step limit.",
    "technical_failure": "A technical problem stopped the search.",
    "paid_execution_off": "Paid execution was switched off.",
    "invalid_actions": "The search stopped after repeated invalid actions.",
    "output_limit": "A model response reached its length limit, so the search stopped without acting on it.",
}

NOT_RECORDED = "Not recorded for this run."

# Documented Judge misses (docs/incident_log.md). Constants, so runtime code never reads the evaluation files.
KNOWN_JUDGE_MISSES = [
    {"incident": "INC-013", "run": "prep-20261127T010203Z-d6de3b",
     "text": "Passed a cover letter saying the Tidewater role strengthened “client-facing communication”; the record "
             "shows data requests from internal managers."},
    {"incident": "INC-005", "run": "wf-20261116T025741Z-eb465c",
     "text": "After a correct catch and repair, missed an unrequested edit (“a measured result” became “measured "
             "results”), which the evidence supports only in the singular."},
]

_TOOL_RE = re.compile(r"\b(" + "|".join(sorted(ACTIONS, key=len, reverse=True)) + r")\b")
_VER_RE = re.compile(r"\b(resume|cover_letter)-v(\d+)\b")
_RUN_RE = re.compile(r"(?:run )?`?\b(?:LIVE-|SCRIPTED-)?(?:prep|search|wf)-\d{8}T\d{6}Z-[0-9a-f]{6}\b`?")
_REF_RE = re.compile(r"\bpv-[0-9a-f]{16}:([a-z]+-\d+)\b")


def action(tool: str | None) -> str:
    return ACTIONS.get(tool or "", (tool or "an action").replace("_", " ").capitalize())


def doc_version(v: str | None) -> str:
    m = _VER_RE.fullmatch(v or "")
    if not m:
        return v or "a draft"
    return ("Résumé" if m.group(1) == "resume" else "Cover letter") + f" v{m.group(2)}"


def pair(resume: str | None, letter: str | None) -> str:
    return f"{doc_version(resume)} + {doc_version(letter).lower()}"


def humanize(text: Any) -> str:
    """Tool names and version IDs in recorded text, shown in ordinary words (the original stays in the trace)."""
    s = str(text or "")
    s = _RUN_RE.sub("an earlier run", s)
    s = _REF_RE.sub(lambda m: m.group(1), s)
    s = _VER_RE.sub(lambda m: ("résumé" if m.group(1) == "resume" else "cover letter") + f" v{m.group(2)}", s)
    s = _TOOL_RE.sub(lambda m: f"“{action(m.group(1)).lower()}”", s)
    for k, v in ISSUES.items():
        s = s.replace(k, v.lower())
    return s


def when(iso: str | None) -> str:
    if not iso:
        return "time not recorded"
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return str(iso)
    return f"{d:%b} {d.day}, {d:%Y}, {d:%H:%M} UTC"


def day(iso: str | None) -> str:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return f"{d:%b} {d.day}, {d:%Y}"
    except (TypeError, ValueError):
        return "date not recorded"


def plural(n: int, word: str, many: str | None = None) -> str:
    return f"{n} {word if n == 1 else (many or word + 's')}"


def run_outcome(run: dict[str, Any]) -> str:
    return RUN_STATUS.get(run.get("status") or "", str(run.get("status") or "unknown").replace("_", " ").capitalize())


def run_label(run: dict[str, Any], *, with_status: bool = True) -> str:
    kind = run.get("kind") or ""
    what = RUN_KIND.get(kind, kind.capitalize())
    job = f" · {run['title']} at {run['employer']}" if run.get("title") else ""
    tail = f" · {run_outcome(run)}" if with_status else ""
    return f"{what}{job} · {when(run.get('started_at'))}{tail}"


def requirement_status(s: str | None) -> str:
    return REQ_STATUS.get(s or "", (s or "not recorded").replace("_", " ").capitalize())


# --- recorded results in ordinary words ---------------------------------------------------------------------

def posting_names(events: list[dict[str, Any]]) -> dict[str, str]:
    """posting_id -> "Title at Employer", from what the run actually saw."""
    out: dict[str, str] = {}
    for e in events:
        r = e.get("result") if isinstance(e.get("result"), dict) else {}
        if e.get("kind") == "observation" and e.get("ok"):
            if e.get("tool") == "read_posting" and r.get("title"):
                out[r.get("posting_id")] = f"{r['title']} at {r.get('employer')}"
            for row in r.get("results") or r.get("candidates") or []:
                if isinstance(row, dict) and row.get("posting_id") and row.get("title"):
                    out.setdefault(row["posting_id"], f"{row['title']} at {row.get('employer') or r.get('employer')}")
        if e.get("kind") == "handoff":
            b = e.get("brief") or {}
            if b.get("posting_id"):
                out.setdefault(b["posting_id"], f"{b.get('title')} at {b.get('employer')}")
    return out


def _job(names: dict[str, str], pid: str | None) -> str:
    return names.get(pid or "", "a posting") if pid else "a posting"


def refusal(result: dict[str, Any]) -> str:
    problems = [humanize(p) for p in (result.get("problems") or [])]
    if any("read the posting" in p for p in problems):
        problems = ["the posting has to be read before the application can be saved" if "read the posting" in p else p
                    for p in problems]
    head = "; ".join(problems[:3]) or humanize(result.get("error") or "refused")
    return head[:1].upper() + head[1:]


def result_text(tool: str | None, r: Any, ok: bool = True, names: dict[str, str] | None = None) -> str:
    names = names or {}
    r = r if isinstance(r, dict) else {}
    if not ok:
        return "A software check refused it: " + refusal(r) + "."
    if tool == "render_draft":
        limit = str(r.get("page_limit") or "").replace("-", "–")
        return (f"{doc_version(r.get('version'))} measured {plural(r.get('measured_pages') or 0, 'page')} "
                f"(allowed: {limit} page{'s' if limit != '1' else ''}) — "
                + ("within the limit." if r.get("within_limit") else "over the limit."))
    if tool == "request_review":
        rv = r.get("reviewed") or {}
        st = r.get("status")
        if st == "invalid":
            return f"The Judge's review of {pair(rv.get('resume_version'), rv.get('cover_letter_version'))} could not be " \
                   "validated, so it established nothing about the documents."
        b, a = r.get("blocking_findings") or [], r.get("advisory_findings") or []
        first = f" (“{b[0].get('excerpt')}”: {ISSUES.get(b[0].get('issue_type'), 'a concern').lower()})" if b else ""
        return f"Judge: {REVIEW.get(st, st)} for {pair(rv.get('resume_version'), rv.get('cover_letter_version'))}" + \
            (f" — {plural(len(b), 'claim')} to change{first}" if b else "") + \
            (f", {plural(len(a), 'suggestion')}" if a else "") + "."
    if tool == "queue_for_review":
        return "Saved as an application ready for your review. Nothing was submitted."
    if tool in ("save_resume_draft", "save_cover_letter_draft"):
        return f"Saved {doc_version(r.get('saved'))}."
    if tool == "get_candidate_evidence":
        return f"Received {plural(len(r.get('records') or []), 'evidence record')} from the profile."
    if tool == "read_posting":
        loc = f" ({r['location']})" if r.get("location") else ""
        return f"Read “{r.get('title')}” at {r.get('employer')}{loc}."
    if tool == "search_postings":
        n = r.get("result_count", len(r.get("results") or []))
        new = r.get("not_previously_reviewed_count")
        return f"{r.get('employer')}: {plural(n, 'matching posting')}" + (f", {new} not reviewed before" if new is not None else "") + "."
    if tool == "next_candidates":
        c = r.get("candidates") or []
        emps = sorted({x.get("employer") for x in c if isinstance(x, dict) and x.get("employer")})
        return f"Received {plural(len(c), 'candidate')}" + (f" from {', '.join(emps)}" if emps else "") + "."
    if tool == "list_employers":
        return f"{plural(len(r.get('employers') or []), 'employer')} available."
    if tool == "check_history":
        db = r.get("database") or {}
        return f"Earlier decisions about {_job(names, r.get('posting_id'))}: " + \
            (f"state “{str(db.get('state')).replace('_', ' ')}”." if db.get("state") else "none recorded.")
    if tool == "get_draft":
        return f"Reopened {doc_version(r.get('version'))}."
    if tool == "inspect_render":
        return f"Read page {r.get('page')} of {r.get('of_pages')} of {doc_version(r.get('version'))}."
    if tool == "recommend_posting":
        b = r.get("brief") or {}
        return f"Recommended “{b.get('title')}” at {b.get('employer')}."
    if tool == "skip_posting":
        s = r.get("skip") or {}
        return f"Skipped {_job(names, s.get('posting_id'))}: {humanize(s.get('reason'))}"
    if tool == "ask_candidate":
        q = r.get("question") or {}
        return f"Asked: “{q.get('question')}”"
    if tool == "finish_search":
        return "Ended the search."
    if tool == "return_to_scout":
        return "Sent the job back: " + humanize((r.get("return") or {}).get("reason"))
    if tool == "handoff_to_preparer":
        return f"Handed {_job(names, (r.get('brief') or {}).get('posting_id'))} to the Preparer."
    if tool == "record_rejection":
        return "Rejected: " + humanize((r.get("rejection") or {}).get("reason"))
    if tool == "request_clarification":
        return "Asked: “" + str((r.get("clarification") or {}).get("question")) + "”"
    return "Result recorded (see Technical details)."


def event_text(e: dict[str, Any], names: dict[str, str] | None = None) -> str:
    """One recorded event in ordinary words."""
    names = names or {}
    kind = e.get("kind")
    if kind == "observation":
        return result_text(e.get("tool"), e.get("result"), e.get("ok", True), names)
    if kind == "review":
        rv = e.get("reviewed") or {}
        f = [x for x in e.get("findings") or []] if e.get("status") != "invalid" else []
        blocking = [x for x in f if x.get("severity") == "blocking"]
        return f"Judge: {REVIEW.get(e.get('status'), e.get('status'))} for " \
               f"{pair(rv.get('resume_version'), rv.get('cover_letter_version'))}" + \
               (f" — {plural(len(blocking), 'claim')} to change" if blocking else "") + "."
    if kind == "availability_check":
        return availability_text(e)
    if kind == "handoff":
        b = e.get("brief") or {}
        who = "You selected" if e.get("selected_by") == "candidate" else "The Scout handed over"
        return f"{who} “{b.get('title')}” at {b.get('employer')}; the Preparer received the Scout's notes " \
               f"({plural(len(b.get('requirements') or []), 'assessed requirement')})."
    if kind == "return":
        return "The job went back for another look: " + humanize((e.get("return") or {}).get("reason"))
    if kind == "model_input":
        return "Its starting instructions for this run." if e.get("actor") == "workflow" else "Test-supplied input."
    if kind == "memory_retrieval":
        items = e.get("supplied") or []
        return f"Saved answers supplied: {plural(len(items), 'item')}." if items else "No saved answers applied."
    if kind == "seeded_draft":
        return f"A test-supplied starting draft ({doc_version(e.get('version'))})."
    if kind in ("terminal", "stop"):
        return f"{str(e.get('actor', '')).title()} finished: {RUN_STATUS.get(e.get('status'), e.get('status'))}."
    return "Recorded event (see Technical details)."


def availability_text(e: dict[str, Any]) -> str:
    res = e.get("result")
    t = when(e.get("checked_at"))
    if res == "open":
        return f"Posting availability check: open when checked ({t})."
    if res == "closed":
        return f"Posting availability check: closed when checked ({t})."
    return f"Posting availability check: could not be confirmed ({t})."


# --- timelines and decisions -------------------------------------------------------------------------------

CHOICE, INFO, RULE = "choice", "info", "rule"


def timeline(events: list[dict[str, Any]], agent: str, decisions: list[Any]) -> list[dict[str, Any]]:
    """The agent's own events in order: model choices (selectable), information returned, and software rules.

    Only events that belong to ``agent`` are included, so Scout and Preparer events are never interleaved."""
    names = posting_names(events)
    by_seq = {d.seq: i for i, d in enumerate(decisions)}
    out: list[dict[str, Any]] = []
    for e in events:
        kind, seq = e.get("kind"), e.get("seq")
        if kind == "tool_call" and str(e.get("actor", "")).startswith(agent) and seq in by_seq:
            d = decisions[by_seq[seq]]
            detail = choice_detail(d, names)
            out.append({"seq": seq, "kind": CHOICE, "index": by_seq[seq], "text": action(d.tool) + detail})
        elif kind == "observation" and e.get("agent") == agent and not e.get("ok", True):
            out.append({"seq": seq, "kind": RULE, "text": result_text(e.get("tool"), e.get("result"), False)})
        elif kind == "review" and agent == "preparer":
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
        elif kind == "availability_check" and (e.get("agent") in (agent, None)) and agent == "preparer":
            out.append({"seq": seq, "kind": RULE, "text": availability_text(e)})
        elif kind == "handoff" and agent == "preparer":
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
        elif kind == "return" and agent == "preparer":
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
        elif kind == "memory_retrieval" and e.get("agent") == agent and e.get("supplied"):
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
    return out


def choice_detail(d: Any, names: dict[str, str]) -> str:
    a = d.arguments or {}
    if d.tool in ("read_posting", "recommend_posting", "skip_posting", "ask_candidate", "check_history") and a.get("posting_id"):
        return f": {_job(names, a['posting_id'])}"
    if d.tool == "search_postings" and a.get("employer"):
        return f": {a['employer']}"
    if d.tool in ("render_draft", "get_draft", "inspect_render") and a.get("version"):
        return f": {doc_version(a['version'])}"
    if d.tool in ("save_resume_draft", "save_cover_letter_draft"):
        saved = ((d.result or {}).get("raw") or {}).get("saved")
        return f" ({doc_version(saved)})" if saved else ""
    if d.tool in ("request_review", "queue_for_review") and a.get("resume_version"):
        return f": {pair(a.get('resume_version'), a.get('cover_letter_version'))}"
    return ""


def decision_view(d: Any, events: list[dict[str, Any]]) -> dict[str, Any]:
    """The four parts of one selected decision, from the recorded events only."""
    names = posting_names(events)
    p = d.preceding
    if p is None:
        learned = NOT_RECORDED
    elif isinstance(p.get("raw"), dict) and p["raw"].get("kind"):
        learned = event_text(p["raw"], names)
    else:
        learned = humanize(p.get("summary"))
    nxt: list[str] = []
    if d.result:
        nxt.append(result_text(d.tool, d.result.get("raw"), d.result.get("ok", True), names))
    for s in d.side_events:
        raw = s.get("raw") or {}
        if raw.get("kind") in ("review", "availability_check", "return", "handoff"):
            nxt.append(event_text(raw, names))
    if d.after:
        n = next((e for e in events if e.get("seq") == d.after.get("seq")), None)
        if n is not None:
            nxt.append("Next decision: " + action(n.get("tool")) + ".")
    elif d.result is not None:
        nxt.append("This was its last decision in the run.")
    return {"learned": learned,
            "options": [action(t) for t in d.offered] if d.offered else None,
            "chose": action(d.tool) + choice_detail(d, names),
            "reason": humanize(d.why) if d.why else None,
            "next": nxt or [NOT_RECORDED]}


# --- drafts and revisions ------------------------------------------------------------------------------------

def flatten(content: dict[str, Any] | None) -> dict[str, dict[str, Any]]:
    """location path -> {"text", "refs", "where"} for every sentence-level item of a saved draft."""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(content, dict):
        return out
    s = content.get("summary")
    if isinstance(s, dict) and s.get("text"):
        out["summary"] = {"text": s["text"], "refs": s.get("evidence_refs") or [], "where": "Summary"}
    for i, sec in enumerate(content.get("sections") or []):
        for j, ent in enumerate(sec.get("entries") or []):
            for k, b in enumerate(ent.get("bullets") or []):
                out[f"sections[{i}].entries[{j}].bullets[{k}]"] = {
                    "text": b.get("text", ""), "refs": b.get("evidence_refs") or [],
                    "where": f"{sec.get('heading')} · {ent.get('heading')}"}
            if ent.get("text"):
                out[f"sections[{i}].entries[{j}]"] = {"text": ent["text"], "refs": ent.get("evidence_refs") or [],
                                                      "where": f"{sec.get('heading')} · {ent.get('heading')}"}
    for i, p in enumerate(content.get("paragraphs") or []):
        out[f"paragraphs[{i}]"] = {"text": p.get("text", ""), "refs": p.get("evidence_refs") or [],
                                   "where": f"Paragraph {i + 1}"}
    return out


def draft_contents(events: list[dict[str, Any]], load: Callable[[str], dict[str, Any] | None] | None = None
                   ) -> dict[str, dict[str, Any]]:
    """version -> content, from saved draft files when available, else from the recorded save arguments."""
    out: dict[str, dict[str, Any]] = {}
    calls = {e.get("seq"): e for e in events if e.get("kind") == "tool_call"}
    for i, e in enumerate(events):
        if e.get("kind") == "seeded_draft" and e.get("version"):
            for ref in e.get("artifacts") or []:
                c = load(ref) if load else None
                if c:
                    out[e["version"]] = c.get("content", c)
        if e.get("kind") == "observation" and e.get("ok") and e.get("tool") in ("save_resume_draft", "save_cover_letter_draft"):
            v = (e.get("result") or {}).get("saved")
            content = None
            for ref in e.get("artifacts") or []:
                c = load(ref) if load else None
                if c:
                    content = c.get("content", c)
            if content is None:
                call = next((calls[s] for s in sorted(calls, reverse=True) if s < e["seq"]
                             and calls[s].get("tool") == e.get("tool")), None)
                if call:
                    content = {k: v_ for k, v_ in (call.get("arguments") or {}).items() if k != "why"}
            if v and content:
                out[v] = content
    return out


def word_diff(a: str, b: str) -> tuple[str, str, str, str]:
    """(shared start, removed words, added words, shared end) between an original and a revised sentence."""
    x, y = (a or "").split(" "), (b or "").split(" ")
    i = 0
    while i < min(len(x), len(y)) and x[i] == y[i]:
        i += 1
    j = 0
    while j < min(len(x), len(y)) - i and x[-1 - j] == y[-1 - j]:
        j += 1
    return " ".join(x[:i]), " ".join(x[i:len(x) - j]), " ".join(y[i:len(y) - j]), " ".join(x[len(x) - j:]) if j else ""


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().casefold()


def revisions(events: list[dict[str, Any]], drafts: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Each blocking Judge finding that the Preparer then revised: the concern, the original and revised sentence,
    and the next review of the revised version. Only revisions that actually happened are returned."""
    reviews = [e for e in events if e.get("kind") == "review"]
    out = []
    for n, rv in enumerate(reviews):
        if rv.get("status") != "blocked":
            continue
        nxt_review = next((x for x in reviews[n + 1:]), None)
        stop = nxt_review["seq"] if nxt_review else 10 ** 9
        saves = [e for e in events if e.get("kind") == "observation" and e.get("ok")
                 and e.get("tool") in ("save_resume_draft", "save_cover_letter_draft") and rv["seq"] < e["seq"] < stop]
        response = next((e for e in events if e.get("kind") == "tool_call" and str(e.get("actor", "")).startswith("preparer")
                         and e.get("seq", 0) > rv["seq"]), None)
        for f in rv.get("findings") or []:
            if f.get("severity") != "blocking":
                continue
            doc = f.get("document")
            new_v = next(((s.get("result") or {}).get("saved") for s in saves
                          if str((s.get("result") or {}).get("saved", "")).startswith(doc + "-v")), None)
            old_items, new_items = flatten(drafts.get(f.get("version"))), flatten(drafts.get(new_v)) if new_v else {}
            loc = f.get("location") if f.get("location") in old_items else next(
                (k for k, it in old_items.items() if _norm(f.get("excerpt")) and _norm(f.get("excerpt")) in _norm(it["text"])), None)
            original = old_items.get(loc) if loc else None
            revised = new_items.get(loc) if loc and new_v else None
            if revised is None and original and new_v:  # moved: the closest changed item in the new version
                revised = next((it for k, it in new_items.items() if it["text"] not in {o["text"] for o in old_items.values()}
                                and it["where"] == original["where"]), None)
            later = next((x for x in reviews[n + 1:] if new_v and new_v in (
                (x.get("reviewed") or {}).get("resume_version"), (x.get("reviewed") or {}).get("cover_letter_version"))), None)
            out.append({"review": rv, "finding": f, "original": original, "revised": revised,
                        "revised_version": new_v, "removed": bool(new_v and original and revised is None),
                        "response": response, "recheck": later,
                        "unchanged": bool(original and revised and _norm(original["text"]) == _norm(revised["text"]))})
    return out


# --- the Preparer's story ------------------------------------------------------------------------------------

def preparer_story(events: list[dict[str, Any]], run_status: str | None, drafts: dict[str, dict[str, Any]]
                   ) -> dict[str, Any]:
    obs = [e for e in events if e.get("kind") == "observation" and e.get("agent") == "preparer"]
    saves = [e for e in obs if e.get("ok") and e.get("tool") in ("save_resume_draft", "save_cover_letter_draft")]
    renders = [e for e in obs if e.get("ok") and e.get("tool") == "render_draft"]
    reviews = [e for e in events if e.get("kind") == "review"]
    refused = [e for e in obs if not e.get("ok", True)]
    queued = [e for e in obs if e.get("ok") and e.get("tool") == "queue_for_review"]
    returned = next((e for e in events if e.get("kind") == "return"), None)
    revs = revisions(events, drafts)
    over = [e for e in renders if not (e.get("result") or {}).get("within_limit", True)]
    seeded = [e for e in events if e.get("kind") == "seeded_draft"]
    first_review = reviews[0]["seq"] if reviews else 10 ** 9
    initial = [e for e in saves if e["seq"] < first_review]
    docs = {str((e.get("result") or {}).get("saved", "")).split("-v")[0] for e in initial}

    milestones: list[str] = []
    if seeded:
        milestones.append("Started from supplied drafts")
    if initial:
        milestones.append("Drafted documents" if len(docs) > 1 else "Drafted a document")
    if over:
        milestones += ["Found a draft over the page limit", "Shortened it"]
    for r in reviews:
        if r.get("status") == "blocked":
            milestones.append("Received feedback")
            if any(v["review"] is r and v["revised_version"] for v in revs):
                kinds = {v["finding"].get("document") for v in revs if v["review"] is r and v["revised_version"]}
                milestones.append("Revised " + " and ".join("résumé" if k == "resume" else "cover letter" for k in sorted(kinds, reverse=True)))
        elif r.get("status") == "clear":
            milestones.append("Passed review")
        elif r.get("status") == "invalid":
            milestones.append("Review could not be validated")
    if queued:
        milestones.append("Saved application")
    elif returned:
        milestones.append("Sent back for another look")
    elif run_status == "needs_attention":
        milestones.append("Stopped: claims still unsupported")
    elif run_status:
        milestones.append(RUN_STATUS.get(run_status, run_status.replace("_", " ").capitalize()))

    parts = []
    if seeded:
        parts.append("Started from test-supplied drafts.")
    if initial:
        parts.append("Created your résumé and cover letter." if len(docs) > 1 else "Created a draft document.")
    real = [v for v in revs if v["revised_version"] and not v["unchanged"]]
    if real:
        parts.append(f"Revised {plural(len(real), 'claim')} after the Judge's feedback.")
    if over:
        parts.append("Shortened a draft that measured over the page limit.")
    last = reviews[-1] if reviews else None
    if last is not None and last.get("status") == "clear":
        parts.append("The revised documents passed review." if real else "The documents passed review.")
    elif last is not None and last.get("status") == "invalid":
        parts.append("The last review could not be validated, so it established nothing about the documents.")
    if queued:
        parts.append("Saved as an application ready for your review; nothing was submitted.")
    elif returned:
        parts.append("It sent the job back for another look: " + humanize((returned.get("return") or {}).get("reason")))
    elif run_status and run_status != "queued":
        parts.append(f"Outcome: {RUN_STATUS.get(run_status, run_status)}.")

    loops = []
    for v in real:
        loops.append({"name": "Judge feedback → revision → new review",
                      "events": [v["review"]["seq"], (v["response"] or {}).get("seq"), (v["recheck"] or {}).get("seq")],
                      "text": f"The Judge flagged “{v['finding'].get('excerpt')}”; the Preparer chose to rewrite it in "
                              f"{doc_version(v['revised_version'])}"
                              + (f" and asked for another review: {REVIEW.get(v['recheck'].get('status'))}." if v["recheck"]
                                 else "; no later review is recorded.")})
    for e in refused:
        after = next((x for x in events if x.get("kind") == "tool_call" and str(x.get("actor", "")).startswith("preparer")
                      and x.get("seq", 0) > e["seq"]), None)
        loops.append({"name": "Software check refused → model chose a fix",
                      "events": [e["seq"], (after or {}).get("seq")],
                      "text": f"{refusal(e.get('result') or {})}. Its next choice: "
                              + (action(after.get("tool")).lower() + "." if after else "none (the run ended).")})
    for e in over:
        loops.append({"name": "Page length → shorter version", "events": [e["seq"]],
                      "text": result_text("render_draft", e.get("result"))})
    return {"headline": " ".join(parts) or "The Preparer has not saved any document in this run.",
            "milestones": milestones, "revisions": revs, "loops": loops, "renders": renders, "saves": saves,
            "reviews": reviews, "queued": bool(queued), "returned": returned}


def why_preparer(story: dict[str, Any]) -> str:
    real = [v for v in story["revisions"] if v["revised_version"] and not v["unchanged"]]
    out = []
    if real:
        v = real[0]
        out.append(f"The Preparer received feedback that “{v['finding'].get('excerpt')}” was not supported by the "
                   "candidate's evidence. It chose how to rewrite the sentence"
                   + (f" (“{_short(v['revised']['text'])}”)" if v.get("revised") else "")
                   + " and then requested another review"
                   + (f", which came back “{REVIEW.get(v['recheck'].get('status'))}”" if v.get("recheck") else "")
                   + ". The replacement wording was selected by the model; no predefined replacement rule supplied it.")
    fixes = [lp for lp in story["loops"] if lp["name"].startswith("Software check")]
    if fixes:
        out.append(f"When a software check refused a step ({fixes[0]['text'].split('. Its next choice')[0].lower()}), "
                   "the Preparer chose its own next action instead of following a fixed sequence.")
    if not out:
        out.append("In this run the Preparer drafted both documents from the evidence records and the posting, measured "
                   "them, and asked for an independent review; no feedback required it to change course.")
    out.append("Whether this works better than a fixed template across many jobs is a question for the Evaluation page.")
    return " ".join(out)


def _short(s: str, n: int = 140) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


# --- the Scout's story ---------------------------------------------------------------------------------------

def search_summary(outcome: dict[str, Any], target: int, events: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    c = outcome.get("counts") or {}
    stop = STOP.get(outcome.get("stop_category") or "", "")
    finish = next((e for e in reversed(events or []) if e.get("kind") == "tool_call" and e.get("tool") == "finish_search"), None)
    said = (finish or {}).get("why") or ((finish or {}).get("arguments") or {}).get("reason")
    if said and outcome.get("stop_category") in (None, "model_finished", "model_judged_rest_irrelevant", "target_reached"):
        stop = (stop + " " if stop else "") + f"Its recorded reason: “{humanize(said)}”"
    if not stop and outcome.get("stop_reason"):
        stop = "It stopped: " + humanize(str(outcome.get("stop_reason")).replace("_", " ")) + "."
    return {"assessed": c.get("assessed", 0), "matches": c.get("recommended", 0), "questions": c.get("needs_answer", 0),
            "skipped": c.get("skipped", 0), "read": c.get("read_in_full", 0), "fetched": c.get("fetched_from_boards"),
            "remaining": outcome.get("remaining_candidates"), "stop": stop.format(target=target) if stop else NOT_RECORDED}


def job_decision(events: list[dict[str, Any]], posting_id: str | None) -> dict[str, Any] | None:
    """The Scout's own recorded disposition for one posting (never a Preparer event)."""
    if not posting_id:
        return None
    hit = None
    for e in events:
        if e.get("kind") != "observation" or e.get("agent") != "scout" or not e.get("ok"):
            continue
        r = e.get("result") or {}
        rec = r.get("brief") or r.get("skip") or r.get("question") or {}
        if e.get("tool") in ("recommend_posting", "skip_posting", "ask_candidate", "handoff_to_preparer") \
                and rec.get("posting_id") == posting_id:
            hit = (e, rec)
    if hit is None:
        return None
    e, rec = hit
    read = next((x for x in reversed(events) if x.get("kind") == "observation" and x.get("agent") == "scout"
                 and x.get("tool") == "read_posting" and x.get("ok") and x.get("seq", 0) < e["seq"]
                 and (x.get("result") or {}).get("posting_id") == posting_id), None)
    verb = {"recommend_posting": "recommended", "skip_posting": "skipped", "ask_candidate": "paused to ask about",
            "handoff_to_preparer": "handed over"}[e["tool"]]
    return {"event": e, "record": rec, "tool": e["tool"], "verb": verb, "read": read,
            "reason": rec.get("fit_reason") or rec.get("reason") or rec.get("question")}


def why_scout(events: list[dict[str, Any]], summary: dict[str, Any], job: dict[str, Any] | None,
              requirements: list[dict[str, Any]]) -> str:
    out = [f"In this search the Scout read {plural(summary['read'], 'posting')} in full and assessed "
           f"{summary['assessed']}: it recommended {summary['matches']}, skipped {summary['skipped']}, and asked "
           f"{plural(summary['questions'], 'question')}. Each of those was its own choice after reading the posting."]
    if job:
        req = [q for q in requirements if q.get("required")]
        pref = [q for q in requirements if not q.get("required")]
        title = job["record"].get("title") or "this job"
        out.append(f"For {title}, it read the full posting"
                   + (" before deciding" if job["read"] else "")
                   + f" and compared {plural(len(requirements), 'requirement')} ({len(req)} required, {len(pref)} "
                   "preferred) with the candidate's evidence records, rather than matching on the job title.")
        if job["tool"] == "ask_candidate":
            out.append("It paused to ask a question because the evidence did not settle a requirement that could "
                       "change eligibility.")
    mem = [e for e in events if e.get("kind") == "memory_retrieval" and e.get("agent") == "scout" and e.get("supplied")]
    if mem:
        out.append(f"Saved answers were supplied to it {plural(len(mem), 'time')} before it decided.")
    out.append("How often these choices are right is measured on the Evaluation page, not claimed here.")
    return " ".join(out)


# --- the Judge's rounds -----------------------------------------------------------------------------------------

def judge_rounds(events: list[dict[str, Any]], revs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reviews = [e for e in events if e.get("kind") == "review"]
    out = []
    for n, rv in enumerate(reviews, 1):
        invalid = rv.get("status") == "invalid"
        response = next((e for e in events if e.get("kind") == "tool_call" and str(e.get("actor", "")).startswith("preparer")
                         and e.get("seq", 0) > rv["seq"]), None)
        items = []
        for f in ([] if invalid else rv.get("findings") or []):
            v = next((x for x in revs if x["finding"] is f), None)
            items.append({"finding": f, "revision": v})
        out.append({"n": n, "event": rv, "status": rv.get("status"), "title": f"Review {n} — {REVIEW.get(rv.get('status'), rv.get('status'))}",
                    "pair": pair((rv.get("reviewed") or {}).get("resume_version"), (rv.get("reviewed") or {}).get("cover_letter_version")),
                    "summary": humanize(rv.get("summary")) if not invalid else
                    "The reviewer's output broke the review rules, so it established nothing about the documents. "
                    "This is not a finding about the candidate's qualifications.",
                    "errors": [humanize(p) for p in (rv.get("code_validation") or {}).get("problems") or []],
                    "unaccepted": rv.get("unaccepted_findings") or (rv.get("findings") if invalid else []) or [],
                    "items": items, "response": response, "correction_of": rv.get("correction_of")})
    return out
