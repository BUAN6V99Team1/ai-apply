"""Plain-language activity lines built only from recorded timeline events.

``lines(events)`` returns one short line per observable step ("Scout searched Flexport", "Renderer measured
resume-v1: 2 pages"). Events that are plumbing (model inputs, raw tool selections, database lookups) are left
out of the summary but stay in the full trace. Nothing is inferred: a line exists only if its event does.
"""

from __future__ import annotations

from typing import Any

SECTION_WORDS = {"work": "work", "project": "project", "education": "education", "skill": "skills",
                 "certification": "certification"}
ISSUE_WORDS = {"inflated_responsibility": "overstated responsibility (for example, team leadership)",
               "unsupported_claim": "a claim no evidence supports", "contradiction": "a contradiction with the evidence",
               "missing_qualifier": "a dropped qualifier", "omitted_relevant_evidence": "relevant evidence left out"}


def _postings(events: list[dict[str, Any]]) -> dict[str, tuple[str, str]]:
    out = {}
    for e in events:
        r = e.get("result") if isinstance(e.get("result"), dict) else {}
        if e.get("kind") == "observation" and e.get("tool") == "read_posting" and e.get("ok"):
            out[r.get("posting_id")] = (r.get("title"), r.get("employer"))
        for row in (r.get("results") or []) if e.get("tool") == "search_postings" else []:
            out.setdefault(row.get("posting_id"), (row.get("title"), r.get("employer")))
    return out


def _job(postings: dict, pid: str | None) -> str:
    t = postings.get(pid)
    return f"{t[0]} at {t[1]}" if t and t[0] else (pid or "a posting")


def describe(e: dict[str, Any], postings: dict[str, tuple[str, str]]) -> tuple[str, str] | None:
    """(actor, text) for one event, or None when the event is not shown as its own step."""
    kind, tool, agent = e.get("kind"), e.get("tool"), e.get("agent")
    r = e.get("result") if isinstance(e.get("result"), dict) else {}
    who = "Scout" if agent == "scout" else "Preparer"
    if kind == "observation":
        if not e.get("ok"):
            if tool == "request_review":
                return "Judge", "Review could not be completed: " + str(r.get("error", ""))[:120]
            if tool == "queue_for_review" and r.get("package_status", "").startswith("on hold"):
                return "Availability check", f"Package held: {r.get('reason', r.get('error', ''))}"[:200]
            first = (r.get("problems") or [r.get("error", "refused")])[0]
            return "Code check", f"{who}'s {tool} was refused: {first}"[:220]
        if tool == "list_employers":
            return who, f"{who} listed {len(r.get('employers', []))} configured employers"
        if tool == "search_postings":
            return who, f"{who} searched {r.get('employer')}: {r.get('result_count', 0)} posting(s)"
        if tool == "read_posting":
            return who, f"{who} read the posting: {r.get('title')} at {r.get('employer')}"
        if tool == "get_candidate_evidence":
            recs = r.get("records", [])
            secs = sorted({SECTION_WORDS.get(x.get("section"), x.get("section")) for x in recs})
            if len(secs) == 1:
                return who, f"{who} checked your {secs[0]} experience ({len(recs)} record(s))"
            return who, f"{who} checked your profile evidence ({len(recs)} records)"
        if tool == "check_history":
            return who, f"{who} checked earlier decisions about {_job(postings, r.get('posting_id'))}"
        if tool == "recommend_posting":
            b = r.get("brief", {})
            return who, f"Scout recommended {b.get('title')} at {b.get('employer')}"
        if tool == "skip_posting":
            s = r.get("skip", {})
            return who, f"Scout skipped {_job(postings, s.get('posting_id'))}: {s.get('reason')}"[:220]
        if tool == "ask_candidate":
            q = r.get("question", {})
            return who, f"Scout asked you a question about {q.get('title')} at {q.get('employer')}"
        if tool == "finish_search":
            return who, "Scout finished the search"
        if tool == "save_resume_draft":
            return who, f"Preparer saved the résumé ({r.get('saved')})"
        if tool == "save_cover_letter_draft":
            return who, f"Preparer saved the cover letter ({r.get('saved')})"
        if tool == "get_draft":
            return who, f"Preparer reread {r.get('version')}"
        if tool == "render_draft":
            return "Renderer", (f"Renderer measured {r.get('version')}: {r.get('measured_pages')} page(s), limit "
                                f"{r.get('page_limit')}" + ("" if r.get("within_limit") else " (over the limit)"))
        if tool == "inspect_render":
            return who, f"Preparer read page {r.get('page')} of {r.get('version')}"
        if tool == "request_review":
            return None  # shown through the judge's own review event
        if tool == "queue_for_review":
            return who, "Package queued for your review (an unapproved draft; nothing was submitted)"
        if tool == "return_to_scout":
            return who, f"Preparer returned the job to the Scout: {r.get('return', {}).get('reason', '')}"[:220]
        if tool in ("request_clarification", "handoff_to_preparer", "record_rejection"):
            return who, f"{who}: {tool.replace('_', ' ')}"
        return who, f"{who} used {tool}"
    if kind == "review":
        rv = e.get("reviewed") or {}
        pair = f"{rv.get('resume_version')} + {rv.get('cover_letter_version')}"
        blocking = [f for f in e.get("findings") or [] if f.get("severity") == "blocking"]
        if e.get("status") == "blocked" and blocking:
            f = blocking[0]
            return "Judge", f"Judge flagged {ISSUE_WORDS.get(f.get('issue_type'), f.get('issue_type'))}: “{f.get('excerpt', '')[:70]}”"
        if e.get("status") == "clear":
            adv = len(e.get("findings") or [])
            return "Judge", f"Judge found no blocking problem in {pair}" + (f" ({adv} advisory note(s))" if adv else "")
        return "Judge", f"Judge output for {pair} failed code validation ({e.get('status')})"
    if kind == "handoff":
        b = e.get("brief", {})
        lead = "You selected" if e.get("selected_by") == "candidate" else "Scout handed off"
        return "Workflow", f"{lead} {b.get('title')} at {b.get('employer')}; the Preparer received the Scout's brief"
    if kind == "return":
        return "Workflow", "The job went back to the Scout with the Preparer's reason"
    if kind == "availability_check":
        return "Availability check", f"Availability check: {str(e.get('result')).upper()} at {e.get('checked_at')}"
    if kind == "reservation" and e.get("result") == "acquired":
        return "Workflow", "Reserved this job for one preparation run (a duplicate run cannot start)"
    if kind in ("terminal", "stop") and e.get("actor") in ("scout", "preparer"):
        if kind == "stop":
            return e["actor"].title(), f"{e['actor'].title()} stopped: {e.get('stop_reason')} ({e.get('detail', '')})"[:200]
        return None
    if kind == "seeded_draft":
        return "Test setup", f"SEEDED starting draft {e.get('version')} (test-supplied)"
    if kind == "seeded_brief":
        return "Test setup", "SEEDED Scout brief (test-supplied; the Scout did not run)"
    return None


def lines(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    postings = _postings(events)
    out = []
    for e in events:
        d = describe(e, postings)
        if d:
            out.append({"seq": e.get("seq"), "actor": d[0], "text": d[1], "event": e})
    return out
