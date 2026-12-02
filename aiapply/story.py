"""Plain-language stories of recorded runs, for the workspace pages.

Everything here is built from recorded trace events and saved files: no model call, no guessing. When a fact
was not recorded, the functions say so ("not recorded for this run") instead of filling it in. Internal names
(tool names, statuses, IDs) are translated for the main presentation; the pages keep the originals under
Technical details.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any, Callable

# --- vocabulary -------------------------------------------------------------------------------------------

ACTIONS = {
    # Scout
    "list_employers": "Listed the employers",
    "search_postings": "Searched an employer's postings",
    "next_candidates": "Asked for the next batch of candidates",
    "next_prospects": "Asked for the next postings (software picks them by rank)",
    "record_decisions": "Decided a batch of jobs in one request",
    "read_posting": "Read a posting",
    "get_candidate_evidence": "Reviewed your experience",
    "check_history": "Checked earlier decisions",
    "recommend_posting": "Recommended a job",
    "skip_posting": "Skipped a job",
    "ask_candidate": "Asked you a question",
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
    "queue_for_review": "Tried to save the application",
    "return_to_scout": "Sent the job back for another look",
    "request_clarification": "Asked you a question",
    "record_evidence_plan": "Chose what to include",
    "review_assessment": "Rechecked an assessment",
}

# What each tool would do, as an option offered to the model on a turn (never implies that it happened).
OPTIONS = {
    "list_employers": "List the employers",
    "search_postings": "Search an employer's postings",
    "next_candidates": "Get the next batch of postings",
    "next_prospects": "Ask for the next postings (software picks them by rank)",
    "record_decisions": "Decide the jobs shown, in one request",
    "read_posting": "Read the posting",
    "get_candidate_evidence": "Review your experience",
    "check_history": "Check earlier decisions",
    "recommend_posting": "Recommend the job",
    "skip_posting": "Skip the job",
    "ask_candidate": "Ask you a question",
    "finish_search": "End the search",
    "handoff_to_preparer": "Hand the job to the Preparer",
    "record_rejection": "Reject the job",
    "save_resume_draft": "Write or revise the résumé",
    "save_cover_letter_draft": "Write or revise the cover letter",
    "get_draft": "Reopen a draft",
    "render_draft": "Render a draft to PDF",
    "inspect_render": "Inspect a rendered page",
    "request_review": "Ask the Judge for a review",
    "queue_for_review": "Save the application (final checks run first)",
    "return_to_scout": "Send the job back to the Scout",
    "request_clarification": "Ask you a question",
    "record_evidence_plan": "Choose what to include",
    "review_assessment": "Recheck an assessment",
}

ISSUES = {
    "unsupported_claim": "Not supported by your experience",
    "inflated_responsibility": "Overstated responsibility",
    "contradiction": "Contradicts your experience",
    "missing_qualifier": "A qualifier was dropped",
    "omitted_relevant_evidence": "Relevant evidence left out",
    "requirement_not_evidenced": "A job requirement the documents don't show",
    "wording_suggestion": "Wording suggestion",
    "unsupported_employer_claim": "Statement about the employer not in the posting",
    "review_validation_failed": "The review couldn't be used",
}

REVIEW = {"blocked": "Needs revision", "clear": "Passed review", "invalid": "Review couldn't be used",
          "not_completed": "Review didn't finish"}
RECHECK = {"clear": "which passed", "blocked": "which still needs revision", "invalid": "which couldn't be used",
           "not_completed": "which didn't finish"}

REQ_STATUS = {"met": "Met", "not_established": "Not shown in your experience", "contradicted": "Contradicted",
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
    "not_completed": "Didn't finish",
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
    "screening_failure": "The search was stopped by a software safeguard: title screening again set aside several "
                         "jobs in fields your experience includes, so it stopped rather than repeat the mistake. No "
                         "spending limit was reached.",
    "model_finished_low_budget": "The Scout chose to end the search because its remaining budget looked small (an "
                                 "estimate). No request was refused.",
    "reassessed": "The Scout rechecked the job with your answer and recorded its decision.",
    "budget_limit": "The search reached its spending limit.",
    "step_limit": "The search reached its step limit.",
    "technical_failure": "A technical problem stopped the search.",
    "paid_execution_off": "Paid execution was switched off.",
    "invalid_actions": "The search stopped after repeated invalid actions.",
    "output_limit": "The assistant's response was cut short at its length limit, so the search stopped there. "
                    "That cut-off response was not used; decisions recorded earlier in the search are kept. This was "
                    "not a spending limit or a lack of suitable jobs.",
}

# The Jobs message after a search that ended this way (live 2026-12-01): what happened, what is kept, what to do next.
OUTPUT_LIMIT_STOP = ("the assistant's response was cut short at its length limit, so the search stopped there. Nothing "
                     "from that cut-off response was used; results and questions recorded earlier in the search are "
                     "kept. This was not a spending limit or a lack of suitable jobs: click Find more jobs to continue "
                     "with jobs not checked yet.")

NOT_RECORDED = "Not recorded for this run."

_BUDGET = re.compile(r"(request needs up to|would exceed|spending limit|test cap|budget|allowance|has \$[0-9.]+ left)", re.I)


def plain_stop(detail: Any, stop_reason: str | None = None) -> str:
    """A recorded stop detail in ordinary words. Budget stops get one fixed sentence; the exact reservation figures
    belong in spending details (``spending_detail``)."""
    d = str(detail or "")
    if stop_reason in ("budget_exhausted", "paid_disabled") or _BUDGET.search(d):
        if "review" in d.lower() or "judge" in d.lower():
            return "Preparation stopped before the next review because it would exceed this run's spending limit."
        return "It stopped before the next step because that step would exceed the spending limit."
    return humanize(d)


def spending_detail(detail: Any) -> str | None:
    """The exact recorded reservation figures of a budget stop (for a collapsed Spending details section)."""
    d = str(detail or "")
    m = re.search(r"request needs up to \$[0-9.]+[^.]*", d)
    return m.group(0) if m else None

# Documented Judge misses (docs/incident_log.md). Constants, so runtime code never reads the evaluation files.
# The app shows only a short "Review this claim" notice on the affected package, with "check" on demand.
# "found_by" names who found the issue after the run: no second Judge reviews the Judge.
KNOWN_JUDGE_MISSES = [
    {"incident": "INC-013", "run": "prep-20261127T010203Z-d6de3b", "document": "cover_letter-v1",
     "found_by": "Claude Code (an AI coding assistant), by manual claim checking after the run, 2026-11-27",
     "reviewer_kind": "Claude",
     "text": "Passed a cover letter saying the Tidewater role strengthened “client-facing communication”; the record "
             "shows data requests from internal managers.",
     "check": "The cover letter says the Tidewater role strengthened “client-facing communication”. The cited record "
              "describes data requests from internal managers, not clients. Reword or remove this claim."},
    {"incident": "INC-005", "run": "wf-20261116T025741Z-eb465c", "document": "resume-v2",
     "found_by": "Claude Code (an AI coding assistant), by inspection after the run, 2026-11-16",
     "reviewer_kind": "Claude",
     "text": "After a correct catch and repair, missed an unrequested edit (“a measured result” became “measured "
             "results”), which the evidence supports only in the singular.",
     "check": "The résumé summary says “measured results”; the evidence documents one measured result. Use the "
              "singular."},
]

_TOOL_RE = re.compile(r"\b(" + "|".join(sorted(ACTIONS, key=len, reverse=True)) + r")\b")
_VER_RE = re.compile(r"\b(resume|cover_letter)-v(\d+)\b")
_RUN_RE = re.compile(r"(?:run )?`?\b(?:LIVE-|SCRIPTED-)?(?:prep|search|wf)-\d{8}T\d{6}Z-[0-9a-f]{6}\b`?")
_REF_RE = re.compile(r"\bpv-[0-9a-f]{16}:([a-z]+-\d+)\b")
_MEM_RE = re.compile(r"\b(?:ae:)?(?:mem|clar)-[0-9a-f]{6,}(?:@v\d+)?\b,?\s*")
_QUOTED_MEM_RE = re.compile(r"'(?:ae:)?(?:mem|clar)-[0-9a-f]{6,}(?:@v\d+)?'")
_ANSWER_AS_RECORD_RE = re.compile(r"references \[(?:'ae:[^']*'(?:, )?)+\] belong to another profile version; the loaded "
                                  r"version is pv-[0-9a-f]{16}\. Use bare IDs such as 'job-01' or refs of this version\.")
_INDEX_RE = re.compile(r"\b([A-Za-z]+)\[(\d+)\]")
_SNAKE_RE = re.compile(r"\b[a-z]+(?:_[a-z]+)+\b")


def action(tool: str | None) -> str:
    return ACTIONS.get(tool or "", (tool or "an action").replace("_", " ").capitalize())


def did(tool: str | None, ok: bool | None = True) -> str:
    """What a chosen action did, in the past tense. Only a successful save says "Saved the application"."""
    if tool == "queue_for_review":
        return "Saved the application for your review" if ok else "Tried to save the application"
    if ok is False:
        o = option(tool)
        return "Tried to " + o[0].lower() + o[1:]
    return action(tool)


def option(tool: str | None) -> str:
    return OPTIONS.get(tool or "", (tool or "an action").replace("_", " ").capitalize())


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
    # the recorded wording of an output-limit stop before 2026-12-01: "no tool call" meant the cut-off response only
    s = re.sub(r"the response was incomplete \(max_output_tokens\); no tool call was executed",
               "the assistant's response was cut short at its length limit, so the search stopped; that response was "
               "not used, and decisions recorded earlier in the search are kept", s)
    # a saved answer asked for as if it were a profile record (2026-11-30 Samwise run): the recorded message said the
    # reference "belongs to another profile version", which misread an answer reference; no other profile was involved
    s = _ANSWER_AS_RECORD_RE.sub("a saved answer was requested as if it were a résumé record (saved answers are "
                                 "supplied separately; no other profile's data was involved)", s)
    s = _QUOTED_MEM_RE.sub("'a saved answer'", s)
    s = _RUN_RE.sub("an earlier run", s)
    s = _REF_RE.sub(lambda m: m.group(1), s)
    s = _VER_RE.sub(lambda m: ("résumé" if m.group(1) == "resume" else "cover letter") + f" v{m.group(2)}", s)
    s = _TOOL_RE.sub(lambda m: f"“{action(m.group(1)).lower()}”", s)
    for k, v in ISSUES.items():
        s = s.replace(k, v.lower())
    s = _MEM_RE.sub("", s)  # saved-answer IDs: the job title next to them stays
    s = _INDEX_RE.sub(lambda m: f"{m.group(1).rstrip('s').lower()} {int(m.group(2)) + 1}", s)
    s = _SNAKE_RE.sub(lambda m: m.group(0).replace("_", " "), s)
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
    return RUN_STATUS.get(run.get("status") or "", str(run.get("status") or "not recorded").replace("_", " ").capitalize())


def short_when(iso: str | None) -> str:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        return f"{d:%b} {d.day} {d:%H:%M}"
    except (TypeError, ValueError):
        return "time not recorded"


def run_label(run: dict[str, Any], *, with_status: bool = True) -> str:
    """Date and outcome first, so earlier attempts are told apart even when the label is cut short."""
    kind = run.get("kind") or ""
    head = short_when(run.get("started_at")) + (f" · {run_outcome(run)}" if with_status else "")
    if run.get("title"):
        return f"{head} · {run['title']} ({run.get('employer')})"
    return f"{head} · {RUN_KIND.get(kind, kind.capitalize())}"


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
            for row in r.get("results") or r.get("candidates") or r.get("postings") or []:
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


# Short plain names for the software checks that refuse a step (the exact message stays in the technical details).
_REFUSAL_KINDS = [
    (r"support passage from \S+ is \d+ characters", "Evidence quote too long"),
    (r"not an exact excerpt", "Evidence quote doesn't match the cited record"),
    (r"prospects from earlier title screens are still unread", "Saved prospects must be read first"),
    (r"rows in the current batch have no verdict", "Every listing in the batch needs a verdict first"),
    (r"posting.?alternative must be copied", "Alternative wording must be copied from the posting"),
    (r"candidate.?confirmed must cite", "A saved answer must be cited by its reference"),
    (r"recorded as candidate.?confirmed, not met", "An answer-backed item needs the 'confirmed by your answer' status"),
    (r"assessment does not cover", "Some stated requirements weren't assessed"),
    (r"unknown travel is shown", "Travel needs no question (shown as 'to confirm')"),
    (r"required item\(s\) as met", "The skip didn't match its own assessment (a credible connection)"),
    (r"legal or licensing prerequisite is unknown", "An eligibility question must be asked first"),
    (r"no recorded assessment", "No assessment to review yet"),
    (r"support does not show these qualifiers|quoted lines don.t show|passage .* not found|not quoted|"
     r"is not in the cited record|copy the passage|stitched", "Evidence quote needs correction"),
    (r"already (?:assessed|decided|recorded)|recorded_in|was decided", "Job already assessed"),
    (r"read the posting|posting has to be read|not been read", "The posting must be read first"),
    (r"entry heading only repeats a section name", "Entries need their own titles"),
    (r"needs at least one bullet", "An entry needs at least one line"),
    (r"saved answers?, not profile records|saved answer was requested as if", "Asked for a saved answer as a résumé record"),
    (r"empty evidence id", "An empty evidence reference"),
    (r"unknown evidence ids?|unknown evidence", "Unknown evidence reference"),
    (r"different profile version", "Reference to another profile version"),
    (r"target_reached needs|target reached needs", "Target not reached yet"),
    (r"budget_low is accepted only|budget low is accepted only", "The budget wasn't actually low"),
    (r"pauses only that job", "A pending question blocks only its own job"),
    (r"inconsistent with your own assessment", "Decision didn't match its own assessment"),
    (r"evidence plan|not in the plan|plan does not", "Citations must match the evidence plan"),
    (r"over the limit|page limit", "Page limit"),
    (r"no clear review|needs a clear review|review is stale|review does not cover", "Needs a passed review of these exact versions"),
    (r"held, not eligible|unresolved hard requirement", "Unresolved requirement"),
    (r"repeated", "Repeated the same refused step"),
    (r"availability check returned", "Posting availability couldn't be confirmed, so saving was stopped (earlier rule)"),
    (r"already has a queued package|another attempt queued this job first", "This job already has a saved application"),
    (r"not been rendered|has no successful render|changed after its render", "The document must be rendered first"),
]


def refusal_kind(result: Any) -> str:
    """A short plain name for why a software check refused a step (never replaces the recorded message)."""
    import re as _re
    raw = (str((result or {}).get("error") or "") + " " + " ".join(str(p) for p in (result or {}).get("problems") or [])
           if isinstance(result, dict) else str(result or ""))
    for pat, name in _REFUSAL_KINDS:
        if _re.search(pat, raw, _re.I):
            return name
    return "A software check refused this step"


_POSTING_TOOLS = ("recommend_posting", "skip_posting", "ask_candidate", "read_posting", "review_assessment",
                  "check_history")


def refusal_story(events: list[dict[str, Any]], obs: dict[str, Any], names: dict[str, str] | None = None
                  ) -> tuple[str, str]:
    """(one line, exact details) for a refused step: the job, a short specific reason, and whether the agent
    recovered later in the same run (live 2026-12-01: "A software check refused this step" named nothing)."""
    names = names or {}
    call = next((e for e in events if e.get("kind") == "tool_call" and e.get("session") == obs.get("session")
                 and e.get("agent_step") == obs.get("agent_step") and e.get("tool") == obs.get("tool")), None)
    pid = ((call or {}).get("arguments") or {}).get("posting_id") if isinstance((call or {}).get("arguments"), dict) else None
    r = obs.get("result") if isinstance(obs.get("result"), dict) else {}
    problems = [str(p) for p in r.get("problems") or []] or ([str(r.get("error"))] if r.get("error") else [])
    first = humanize(problems[0]) if problems else ""
    # "requirement 3 ('long wording ...'): problem" -> "“long wording…”: problem"
    first = re.sub(r"^requirements? \d+ \('(.{0,60})[^']*'\):\s*", lambda m: "“" + m.group(1).strip() + "…”: ", first)
    short = first[:170].rstrip() + ("…" if len(first) > 170 else "")
    later = [e for e in events if e.get("kind") == "observation" and e.get("agent") == obs.get("agent")
             and e.get("session") == obs.get("session") and (e.get("seq") or 0) > (obs.get("seq") or 0) and e.get("ok")]
    later_calls = {(e.get("session"), e.get("agent_step")): e for e in events if e.get("kind") == "tool_call"}

    def same_job(e: dict[str, Any]) -> bool:
        c = later_calls.get((e.get("session"), e.get("agent_step"))) or {}
        a = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
        return a.get("posting_id") == pid
    if pid and obs.get("tool") in _POSTING_TOOLS:
        done = [e for e in later if e.get("tool") in ("recommend_posting", "skip_posting", "ask_candidate") and same_job(e)]
        outcome = ("Recovered: the job was decided later in this run." if done else
                   "Not resolved in this run: no decision was recorded for this job after it.")
    else:
        outcome = ("Recovered: a later attempt was accepted." if any(e.get("tool") == obs.get("tool") for e in later)
                   else "Not resolved in this run.")
    job = f" for {_job(names, pid)}" if pid else ""
    text = f"Refused{job}: {refusal_kind(r)}" + (f" — {short}" if short else "") + f". {outcome}"
    return text, chr(10).join(problems)


def result_text(tool: str | None, r: Any, ok: bool = True, names: dict[str, str] | None = None) -> str:
    names = names or {}
    r = r if isinstance(r, dict) else {}
    if not ok and str(r.get("error") or "").startswith("review not completed"):
        return "The review didn't finish. " + plain_stop(r.get("error"))
    if not ok:
        return "A software check refused it: " + refusal_kind(r) + "."
    if tool == "render_draft":
        limit = str(r.get("page_limit") or "").replace("-", "–")
        return (f"{doc_version(r.get('version'))} measured {plural(r.get('measured_pages') or 0, 'page')} "
                f"(allowed: {limit} page{'s' if limit != '1' else ''}) — "
                + ("within the limit." if r.get("within_limit") else "over the limit."))
    if tool == "request_review":
        rv = r.get("reviewed") or {}
        st = r.get("status")
        if st == "invalid":
            return f"The Judge's review of {pair(rv.get('resume_version'), rv.get('cover_letter_version'))} couldn't be " \
                   "used: its output broke the review rules, so it says nothing about the documents."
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
        n_ans = len(r.get("additional_evidence") or [])
        return f"Received {plural(len(r.get('records') or []), 'entry', 'entries')} from your profile" + \
            (f" and {plural(n_ans, 'saved answer')}." if n_ans else ".")
    if tool == "read_posting":
        loc = f" ({r['location']})" if r.get("location") else ""
        return f"Read “{r.get('title')}” at {r.get('employer')}{loc}."
    if tool == "search_postings":
        n = r.get("result_count", len(r.get("results") or []))
        new = r.get("not_previously_reviewed_count")
        return f"{r.get('employer')}: {plural(n, 'matching posting')}" + (f", {new} not reviewed before" if new is not None else "") + "."
    if tool == "next_prospects":
        ps = r.get("prospects") or []
        n_gone = len(r.get("decided_and_removed") or [])
        return f"Received {plural(len(ps) + n_gone, 'posting')}, already read, ranked against your profile."
    if tool == "record_decisions":
        res = r.get("results") or []
        kinds: dict[str, int] = {}
        for x in res:
            if x.get("accepted"):
                kinds[x.get("recorded")] = kinds.get(x.get("recorded"), 0) + 1
        parts = [f"{n} {DISPOSITION.get(k, k).lower()}" for k, n in kinds.items()]
        return "Recorded: " + (", ".join(parts) or "nothing") + "."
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
        if b.get("title"):
            return f"Recommended “{b.get('title')}” at {b.get('employer')}."
        return f"Recommended {_job(names, r.get('posting_id'))}."  # compact result: the job is named from the run
    if tool == "skip_posting":
        s = r.get("skip") or {}
        if not s.get("posting_id"):
            return f"Skipped {_job(names, r.get('posting_id'))}."
        return f"Skipped {_job(names, s.get('posting_id'))}: {humanize(s.get('reason'))}"
    if tool == "ask_candidate":
        q = r.get("question") if isinstance(r.get("question"), dict) else {"question": r.get("question")}
        if not q.get("question"):
            return f"Asked you a question about {_job(names, r.get('posting_id'))}."
        return f"Asked: “{q.get('question')}”"
    if tool == "record_evidence_plan":
        auto = len((r.get("recorded_as_left_out") or {}).get("refs") or [])
        return "Recorded which parts of your experience to include." + (
            f" It gave no decision for {auto} line(s) of entries it planned line by line; the software recorded "
            "those as left out (a default, not the Preparer's choice)." if auto else "")
    if tool == "review_assessment":
        return f"Rechecked its assessment of {_job(names, r.get('posting_id'))}."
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
    if kind == "review" and e.get("status") == "not_completed":
        rv = e.get("reviewed") or {}
        return f"The review of {pair(rv.get('resume_version'), rv.get('cover_letter_version'))} didn't finish. " \
               + plain_stop(e.get("detail"), e.get("stop_reason"))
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
    if kind == "incomplete_response":
        what = (e.get("partial_tools") or [None])[0]
        cost = (e.get("cost") or {}).get("output_tokens")
        return ("The Scout's response was cut short at its length limit"
                + (f" ({cost:,} output tokens)" if isinstance(cost, int) else "")
                + (f" while it was writing “{action(what).lower()}”" if what else "")
                + "; nothing from it was used or recorded.")
    if kind == "model_input" and e.get("recovery") == "output_limit":
        return ("The Scout was told its previous response was cut off and nothing from it was used, and was given one "
                "more try with a larger length limit.")
    if kind == "model_input":
        return "Its starting instructions for this run." if e.get("actor") == "workflow" else "Starting input written for a test."
    if kind == "memory_retrieval":
        items = e.get("supplied") or []
        return f"Saved answers supplied: {plural(len(items), 'item')}." if items else "No saved answers applied."
    if kind == "seeded_draft":
        return f"A test-supplied starting draft ({doc_version(e.get('version'))})."
    if kind in ("terminal", "stop"):
        if e.get("stop_reason") in ("budget_exhausted", "paid_disabled"):
            return plain_stop(e.get("detail"), e.get("stop_reason"))
        return f"{str(e.get('actor', '')).title()} finished: {run_outcome({'status': e.get('status')})}."
    return "Recorded event (see Technical details)."


def availability_text(e: dict[str, Any]) -> str:
    res = e.get("result")
    t = when(e.get("checked_at"))
    if res == "open":
        return f"Posting availability check: open when checked ({t})."
    if res == "closed":
        return f"Posting availability check: closed when checked ({t})."
    why = ""
    for c in e.get("checks") or []:
        if c.get("finding") == "automated-traffic challenge":
            why = (" The job board lists the posting, but the careers site answered with an automated-traffic "
                   "challenge instead of the page; that isn't evidence the job closed.")
        elif c.get("finding") == "redirected to a generic page":
            why = " The job board lists the posting, but its link led to a general careers page."
        elif c.get("finding") == "error" and not why:
            why = f" The check didn't get an answer ({c.get('error') or 'HTTP ' + str(c.get('status'))})."
    return f"Posting availability check: could not be confirmed ({t}).{why}"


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
            ok = (d.result or {}).get("ok", True) if d.result else None
            out.append({"seq": seq, "kind": CHOICE, "index": by_seq[seq], "text": did(d.tool, ok) + detail})
        elif kind == "observation" and e.get("agent") == agent and not e.get("ok", True):
            text, detail = refusal_story(events, e, names)
            out.append({"seq": seq, "kind": RULE, "text": text, "detail": detail})
        elif kind == "review" and agent == "preparer":
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
        elif kind == "availability_check" and (e.get("agent") in (agent, None)) and agent == "preparer":
            out.append({"seq": seq, "kind": RULE, "text": "Final check: " + availability_text(e)[0].lower()
                        + availability_text(e)[1:]})
        elif kind == "handoff" and agent == "preparer":
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
        elif kind == "return" and agent == "preparer":
            out.append({"seq": seq, "kind": INFO, "text": event_text(e)})
        elif kind == "incomplete_response" and str(e.get("actor", "")).startswith(agent):
            out.append({"seq": seq, "kind": RULE, "text": event_text(e)})
        elif kind == "model_input" and e.get("recovery") and e.get("agent") == agent:
            out.append({"seq": seq, "kind": RULE, "text": event_text(e)})
        elif kind == "stop" and e.get("stop_reason") == "output_limit" and str(e.get("actor", "")) == agent:
            out.append({"seq": seq, "kind": RULE, "text": STOP["output_limit"]})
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
        if raw.get("kind") == "return" and d.tool == "return_to_scout":
            continue  # the same reason was just given by the tool's own result
        if raw.get("kind") in ("review", "availability_check", "return", "handoff"):
            nxt.append(event_text(raw, names))
    own = str(d.agent or "")
    if d.after:
        n = next((e for e in events if e.get("seq") == d.after.get("seq")), None)
        if n is not None and own and not str(n.get("actor", "")).startswith(own):
            other = str(n.get("actor", "")).split(" ")[0].title() or "another agent"
            nxt.append(f"This was its last decision in the run; the {other} acted next (shown on its own page).")
        elif n is not None:
            res = next((e for e in events if e.get("kind") == "observation" and e.get("tool") == n.get("tool")
                        and e.get("seq", 0) > n.get("seq", 0)), None)
            nxt.append("Next decision: " + did(n.get("tool"), (res or {}).get("ok", True) if res else None) + ".")
    elif d.result is not None:
        nxt.append("This was its last decision in the run.")
    ok = (d.result or {}).get("ok", True) if d.result else None
    recovered = None
    if ok is False:
        pid = (d.arguments or {}).get("posting_id")
        later = [e for e in events if e.get("kind") == "observation" and e.get("seq", 0) > (d.result or {}).get("seq", d.seq)
                 and e.get("agent") == d.agent and e.get("ok")
                 and (e.get("tool") == d.tool or (pid and isinstance(e.get("result"), dict)
                                                  and pid in json.dumps(e.get("result"))[:4000]
                                                  and e.get("tool") in ("recommend_posting", "skip_posting",
                                                                        "ask_candidate", "review_assessment")))]
        recovered = bool(later)
    return {"learned": learned, "recovered": recovered,
            "refusal_kind": refusal_kind((d.result or {}).get("raw")) if ok is False else None,
            "refusal_full": refusal((d.result or {}).get("raw") or {}) if ok is False else None,
            "options": [option(t) for t in d.offered] if d.offered else None,
            "chosen_option": option(d.tool),
            "chose": did(d.tool, ok) + choice_detail(d, names),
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
            milestones.append("Review couldn't be used")
        elif r.get("status") == "not_completed":
            milestones.append("Review didn't finish")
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
        parts.append("The last review couldn't be used, so it says nothing about the documents.")
    elif last is not None and last.get("status") == "not_completed":
        parts.append("The last review didn't finish.")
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
                      "text": f"{refusal_kind(e.get('result') or {})}. Its next choice: "
                              + (action(after.get("tool")).lower() + "." if after else "none (the run ended).")})
    for e in over:
        loops.append({"name": "Page length → shorter version", "events": [e["seq"]],
                      "text": result_text("render_draft", e.get("result"))})
    return {"headline": " ".join(parts) or "The Preparer has not saved any document in this run.",
            "milestones": milestones, "revisions": revs, "loops": loops, "renders": renders, "saves": saves,
            "reviews": reviews, "queued": bool(queued), "returned": returned}


def repair_explanation(story: dict[str, Any], live: bool) -> str | None:
    """One short paragraph about the repairs that actually happened (None when the Judge asked for none)."""
    real = [v for v in story["revisions"] if v["revised_version"] and not v["unchanged"]]
    if not real:
        return None
    if live:
        out = ["The model chose the repair." if len(real) == 1 else "The model chose each repair."]
    else:
        out = ["In this test run a script supplied the repair."]
    for v in real:
        excerpt = (v["finding"].get("excerpt") or "").strip().rstrip(".,;")
        if v.get("original") and v.get("revised"):
            _a, _rem, add, _z = word_diff(v["original"]["text"], v["revised"]["text"])
            change = f"changed the wording to “{add.strip().rstrip('.,;')}”" if add.strip() else "removed those words"
        elif v.get("removed"):
            change = "removed the sentence"
        else:
            change = f"wrote {doc_version(v['revised_version'])}"
        rc = v.get("recheck")
        out.append(f"After the Judge challenged “{excerpt},” the Preparer {change}"
                   + (f" and requested another review, {RECHECK.get(rc.get('status'), 'which was recorded')}." if rc
                      else "; no later review is recorded."))
    if live:
        out.append("The replacement wasn't predefined.")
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


def _hours_between(a: str | None, b: str | None) -> float | None:
    from datetime import datetime
    try:
        x = datetime.fromisoformat(str(a).replace("Z", "+00:00"))
        y = datetime.fromisoformat(str(b).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return (y - x).total_seconds() / 3600


def collection_note(outcome: dict[str, Any], started_at: str | None) -> str | None:
    """Where this search's listings came from: newly fetched, or a saved copy of the boards (and how old), read from
    the recorded board status. None when the run did not record it."""
    bs = [b for b in outcome.get("board_status") or [] if b.get("ok")]
    if not bs:
        return None
    cached = [b for b in bs if b.get("from_cache")]
    fresh = len(bs) - len(cached)
    oldest = min((b.get("fetched_at") for b in cached if b.get("fetched_at")), default=None)
    age = _hours_between(oldest, started_at) if oldest else None
    age_txt = (f"{age:.0f} hours" if age is not None and age >= 1.5 else
               "about an hour" if age is not None and age >= 0.75 else "less than an hour") if age is not None else None
    if cached and not fresh:
        return (f"All {len(bs)} boards came from a saved copy of their listings"
                + (f" made up to {age_txt} before this search" if age_txt else "")
                + "; nothing was newly downloaded. Saved copies are reused for up to 6 hours.")
    if cached:
        return (f"{fresh} boards were downloaded for this search and {len(cached)} came from a saved copy"
                + (f" made up to {age_txt} earlier" if age_txt else "") + ".")
    return f"All {len(bs)} boards were downloaded for this search."


def search_stages(outcome: dict[str, Any], started_at: str | None = None) -> list[str] | None:
    """The stages of one search as short plain lines (each a different number), or None for runs that did not record
    them. "No model charge" means the step itself sends no model request; model requests are what cost money."""
    sc = outcome.get("screening")
    if not sc:
        return None
    c = outcome.get("counts") or {}
    v = sc.get("model_verdicts") or {}
    outside = c.get("excluded_outside_us")
    lines = [f"**Collected (no model charge):** {sc['fetched']:,} listings from the employers' job boards. "
             + (collection_note(outcome, started_at) or ""),
             "**Filtered by rules (no model charge):** "
             + (f"{outside:,} outside the U.S. were set aside; " if outside else "")
             + f"location and job-title rules checked {sc['rule_screened']:,} and kept {sc['rule_passed']:,}."]
    lt = outcome.get("light")
    if lt:  # light discovery (discovery-2026-12-01): no title screening; postings are handed over already read
        lines.append(f"**Ranked against your whole profile (no model charge):** title rules plus the posting text; "
                     "the most promising were handed to the Scout already read.")
        lines.append(f"**Decided by the Scout (model requests):** {lt['shown_already_read']} postings shown, "
                     f"{lt['decided']} decided, several per request, as discovery estimates (requirements are checked "
                     "when you prepare)." + (f" {plural(lt['asked_by_software'], 'question')} came from conditions in "
                                             "a posting's required lines." if lt.get("asked_by_software") else ""))
    elif sc.get("model_screened"):
        lines.append(f"**Titles screened by the Scout (model requests):** {sc['model_screened']} titles: "
                     f"{v.get('investigate_first', 0) + v.get('investigate', 0)} to look into first, "
                     f"{v.get('potentially_relevant', 0) + v.get('possible', 0)} potentially relevant, "
                     f"{v.get('clearly_outside_scope', 0) + v.get('set_aside', 0)} clearly outside the profile.")
    else:
        lines.append("**Titles screened by the Scout:** none in this run; the postings it read came from earlier "
                     "shortlists or saved jobs.")
    if not lt:
        lines.append(f"**Read in full (model requests):** {sc['read_in_full']} postings.")
        quick = (sc.get("screening_skips") or {}).get("clear_gap", 0)
        lines.append(f"**Decided:** {sc['assessed']} jobs, {sc['full_assessments']} with a requirement-by-requirement "
                     "check" + (f" and {quick} quick skips for a clear gap" if quick else "") + ".")
    rem = outcome.get("remaining_candidates")
    if rem is not None:
        other = sc["rule_passed"] - rem
        lines.append(f"**Not reached:** {rem:,} of the {sc['rule_passed']:,} listings kept by the rules were never "
                     "shown to the Scout in this run"
                     + (f" (the other {other:,} had been decided in this or earlier searches, or were shown to it "
                        "here)" if other > 0 else "")
                     + ". Not reached isn't rejected: they stay available to later searches.")
    return lines


def screening_line(outcome: dict[str, Any]) -> str | None:
    """The screening stages of one search in plain words (each a different number), or None for older runs."""
    sc = outcome.get("screening")
    if not sc:
        return None
    v = sc.get("model_verdicts") or {}
    return (f"{sc['fetched']} listings collected from the job boards (free). Location and job-title rules checked "
            f"{sc['rule_screened']} U.S. listings and kept {sc['rule_passed']}. The Scout looked at "
            f"{sc['model_screened']} titles in batches "
            f"({v.get('investigate_first', 0) + v.get('investigate', 0)} to look into first, "
            f"{v.get('potentially_relevant', 0) + v.get('possible', 0)} potentially relevant, "
            f"{v.get('clearly_outside_scope', 0) + v.get('set_aside', 0)} clearly outside the candidate's scope), "
            f"read {sc['read_in_full']} full postings, and decided "
            f"{sc['assessed']} jobs, {sc['full_assessments']} of them with a full requirement-by-requirement check.")


def job_decision(events: list[dict[str, Any]], posting_id: str | None) -> dict[str, Any] | None:
    """The Scout's own recorded disposition for one posting (never a Preparer event)."""
    if not posting_id:
        return None
    hit = None
    for e in events:
        if e.get("kind") != "observation" or e.get("agent") != "scout" or not e.get("ok"):
            continue
        r = e.get("result") or {}
        rec = r.get("brief") or r.get("skip") or (r.get("question") if isinstance(r.get("question"), dict) else None) or {}
        if not rec.get("posting_id") and r.get("posting_id"):  # compact result: the call's own arguments say why
            call = next((c for c in reversed(events) if c.get("kind") == "tool_call" and c.get("tool") == e.get("tool")
                         and c.get("seq", 0) < e.get("seq", 0)), None)
            rec = {**((call or {}).get("arguments") or {}), "posting_id": r["posting_id"]}
        if e.get("tool") in ("recommend_posting", "skip_posting", "ask_candidate", "handoff_to_preparer") \
                and rec.get("posting_id") == posting_id:
            hit = (e, rec)
        if e.get("tool") == "record_decisions":  # light discovery: one decision among several in the request
            res = next((x for x in r.get("results") or [] if x.get("posting_id") == posting_id and x.get("accepted")), None)
            if res is not None:
                call = next((c for c in reversed(events) if c.get("kind") == "tool_call" and c.get("tool") == "record_decisions"
                             and c.get("seq", 0) < e.get("seq", 0)), None)
                d = next((x for x in ((call or {}).get("arguments") or {}).get("decisions") or []
                          if x.get("posting_id") == posting_id), {})
                hit = (e, {**d, "posting_id": posting_id, "recorded": res.get("recorded"),
                           "questions": res.get("questions"), "light": True})
        if e.get("tool") == "screen_postings" and any(x.get("posting_id") == posting_id and x.get("recorded") == "skipped"
                                                       for x in (e.get("result") or {}).get("results") or []):
            call = next((c for c in reversed(events) if c.get("kind") == "tool_call" and c.get("tool") == "screen_postings"
                         and c.get("seq", 0) < e.get("seq", 0)), None)
            d = next((x for x in ((call or {}).get("arguments") or {}).get("decisions") or []
                      if x.get("posting_id") == posting_id), {})
            hit = (e, {"posting_id": posting_id, "reason": d.get("reason"), "screening": d.get("verdict"),
                       "requirements": [{"requirement": d["requirement_quote"], "required": True,
                                         "status": d.get("evidence_status"), "evidence_refs": d.get("evidence_refs") or []}]
                       if d.get("requirement_quote") else []})
    if hit is None:
        return None
    e, rec = hit

    def read_it(x: dict[str, Any]) -> bool:
        r = x.get("result") or {}
        return r.get("posting_id") == posting_id or any(v.get("posting_id") == posting_id for v in r.get("postings") or [])
    read = next((x for x in reversed(events) if x.get("kind") == "observation" and x.get("agent") == "scout"
                 and x.get("tool") in ("read_posting", "read_postings") and x.get("ok") and x.get("seq", 0) < e["seq"]
                 and read_it(x)), None)
    if e["tool"] == "record_decisions":
        verb = {"recommended": "recommended", "skipped": "skipped", "needs_answer": "paused to ask about"}.get(
            rec.get("recorded"), "decided")
        read = read or True  # next_prospects hands the Scout each posting already read
    else:
        verb = {"recommend_posting": "recommended", "skip_posting": "skipped", "ask_candidate": "paused to ask about",
                "handoff_to_preparer": "handed over", "screen_postings": "skipped"}[e["tool"]]
    q = rec.get("question") or ((rec.get("questions") or [None])[0] if rec.get("light") else None)
    return {"event": e, "record": rec, "tool": e["tool"], "verb": verb, "read": read,
            "reason": rec.get("fit_reason") or rec.get("reason") or (q.get("question") if isinstance(q, dict) else q)}


def scout_basis(job: dict[str, Any] | None, requirements: list[dict[str, Any]]) -> str | None:
    """What the Scout's choice for one job rested on, as recorded (no comparison with other methods)."""
    if not job:
        return None
    req = [q for q in requirements if q.get("required")]
    if job["tool"] == "record_decisions":
        out = ("It read the posting's requirement and duty lines and made a discovery decision: an estimate of "
               "relevance, with requirements not checked one by one (preparing the application checks every claim).")
        rec_ = job["record"] or {}
        if rec_.get("recorded") == "needs_answer":
            out += (" It asked about a condition only you can answer." if rec_.get("decision") == "ask" else
                    " The software found a condition in the posting's required lines that no saved answer covers, so "
                    "it asked you in the posting's own words.")
        return out
    if job["tool"] == "screen_postings":
        return ("It read the posting and skipped this job at screening: one required item it quoted from the posting "
                "is not shown in your experience." if req else "It read the posting and skipped it at screening as "
                "a different kind of job from what the title suggested.")
    out = (f"It {'read the full posting and ' if job['read'] else ''}compared {plural(len(requirements), 'requirement')} "
           f"({len(req)} required) with your experience before it {job['verb']} this job.")
    if job["tool"] == "ask_candidate":
        out += " It asked because your profile didn't settle a requirement that could change whether you qualify."
    return out


# Documented problems with specific recorded runs (docs/incident_log.md). Kept for development reports;
# the run views show only the run's own recorded reason.
KNOWN_RUN_ISSUES = {
    "search-20261126T200704Z-7d3c2e": {
        "incident": "INC-009",
        "text": "Known issue (INC-009): this search stopped after 4 assessments while each employer's search results "
                "were cut off at 25 postings with no paging, so most postings were never shown to the Scout. It is a "
                "documented premature stop; paging, a shared candidate pool, and a stated target were added "
                "afterwards."},
}


def run_issue(run_id: str | None) -> dict[str, str] | None:
    return next((v for k, v in KNOWN_RUN_ISSUES.items() if run_id and k in run_id), None)


# --- requirements against the posting's own headings ------------------------------------------------------------

_PREF_WORDS = re.compile(r"\b(preferred|nice[- ]to[- ]have|a plus|bonus|desired)\b", re.I)
_STOP = {"and", "the", "with", "for", "our", "your", "you", "are", "will", "from", "that", "this", "have", "has", "who",
         "all", "any", "its", "their", "within", "into", "able", "ability", "strong", "years", "year", "experience"}
SECTION_LABEL = {"duty": "Job duty", "required": "Required", "preferred": "Preferred"}


def _words(t: str) -> set[str]:
    """Content words, crudely stemmed (first five letters) so "shipments" and "shipment" match."""
    ws = re.findall(r"[a-z][a-z0-9+#']{2,}", (t or "").lower().replace("’", "'"))
    return {w[:5] for w in ws if w not in _STOP}


def _item_preferred(line: str) -> bool:
    """The gate's rule (``requirements.item_preferred``), so the display cannot read an item differently."""
    from aiapply.scout.requirements import item_preferred
    return item_preferred(line)


def posting_sections(text: str) -> list[tuple[str | None, str, str]]:
    """(kind, heading, line) for each item of the saved posting text. The walk and the heading kinds are the ones
    preparation gating uses (``aiapply.scout.requirements.posting_items``): a neutral sub-heading such as "Hard
    Skills" keeps its section's type, and an unclear heading after a required section gives kind "review". Items
    under an unrecognised heading elsewhere are kept with kind None, so a requirement matches its own line (and
    makes no claim) instead of a weaker line in another section."""
    from aiapply.scout.requirements import posting_items
    return list(posting_items(text))


def requirement_source(requirement: str, sections: list[tuple[str, str, str]]) -> dict[str, Any]:
    """Where the posting lists a recorded requirement: its heading's kind (duty, required, preferred) and whether its
    own wording says preferred. A match needs most of the requirement's words on one line; otherwise unknown."""
    words = _words(requirement)
    best, score = None, 0.0
    for kind, heading, line in sections:
        lw = _words(line)
        common = words & lw
        if len(common) < 2 or not words:
            continue
        sc = len(common) / len(words) + 0.5 * len(common) / max(1, len(lw))  # prefer the tightest matching line
        if sc > score:
            best, score = (kind, heading, line), sc
    # clause scope (live 2026-12-01, Reddit): "(Python preferred)" inside a required ETL item marks that clause only, so
    # the item's own wording is read with the gate's rule, never by searching the whole text for "preferred"
    pref = _item_preferred(requirement or "")
    if best is None or best[0] is None or len(words & _words(best[2])) / len(words) < 0.6:
        return {"kind": "preferred" if pref else None, "heading": None, "wording_preferred": pref, "line": None}
    kind, heading, line = best
    pref = pref or _item_preferred(line)
    return {"kind": "preferred" if pref and kind != "duty" else kind, "heading": heading, "wording_preferred": pref,
            "line": line}


def requirement_review(req: dict[str, Any], source: dict[str, Any]) -> str | None:
    """A concise assessment-review note when the posting's own heading or wording disagrees with the classification
    preparation uses (``requirement_category``). None when consistent or when the posting line is unknown."""
    from aiapply.scout.requirements import requirement_category
    cat = requirement_category(req)
    heading = source.get("heading")
    if cat == "required" and source.get("wording_preferred"):
        return "The posting's wording says preferred; the assessment records it as required."
    if cat == "required" and source.get("kind") == "duty" and heading:
        return (f"Listed under “{heading}” (what the job involves); the assessment treats it as a required "
                "qualification, so it counts toward the fit assessment.")
    listed_required = source.get("kind") == "required" and heading and not _item_preferred(source.get("line") or "")
    if cat != "required" and listed_required:
        return f"Listed under “{heading}”; the assessment records it as {SECTION_LABEL[cat].lower()}."
    return None


def uncovered_lines(state: dict[str, Any] | None, posting_text: str | None) -> tuple[list[str], list[tuple[str, str]]]:
    """Posting lines the current assessment does not cover, taken from the job's current state (the one preparation
    gates on): stated hard requirements not yet assessed (they hold the job), and lines under an ambiguous heading
    after a required section, with that heading (shown for review; not counted)."""
    if not state:
        return [], []
    prefix = "not yet assessed: "
    unassessed = [u[len(prefix):] for u in state.get("unresolved_mandatory") or [] if u.startswith(prefix)]
    heads = {line: heading for kind, heading, line in posting_sections(posting_text or "") if kind == "review"}
    review = [(line, heads.get(line, "an unclassified heading")) for line in state.get("review_lines") or []]
    return unassessed, review


def group_requirements(reqs: list[dict[str, Any]], posting_text: str | None) -> dict[str, list[tuple[dict, str | None]]]:
    """Requirements in the groups preparation gates on (``requirement_category``: required, preferred, duty), each
    with its review note. The posting's headings never move an item between groups; a disagreement is a note."""
    from aiapply.scout.requirements import requirement_category
    sections = posting_sections(posting_text or "")
    groups: dict[str, list[tuple[dict, str | None]]] = {"required": [], "preferred": [], "duty": []}
    for q in reqs or []:
        note = requirement_review(q, requirement_source(q["requirement"], sections)) if sections else None
        groups[requirement_category(q)].append((q, note))
    return groups


# --- the Judge's rounds -----------------------------------------------------------------------------------------

_REF_IN_PROBLEM = re.compile(r"evidence[_ ]ref '([^']*)'|ref '([^']*)' (?:does not resolve|names)")


def invalid_review_reason(problems: list[str]) -> str:
    """Why a review couldn't be used, in plain words, from the recorded validation problems (raw text stays under
    Technical details). The most specific shared cause is named; mixed causes get the general sentence."""
    from aiapply.evidence import joined_ref_problem
    probs = [str(p) for p in problems or []]
    if not probs:
        return "The review couldn't be used because its output broke the review rules."
    kinds = set()
    for p in probs:
        m = _REF_IN_PROBLEM.search(p)
        ref = (m.group(1) or m.group(2)) if m else None
        if "names" in p and "records in one ref" in p or (ref and joined_ref_problem(ref)):
            kinds.add("format")
        elif ref is not None or "does not resolve" in p:
            kinds.add("unknown_ref")
        elif p.startswith("incomplete output"):
            kinds.add("incomplete")
        elif "does not occur" in p:
            kinds.add("quote")
        elif "coverage" in p:
            kinds.add("coverage")
        else:
            kinds.add("other")
    text = {
        "format": "The review had an incorrectly formatted evidence reference (several records joined into one), so it "
                  "couldn't be used.",
        "unknown_ref": "The review cited a record that isn't in your profile, so it couldn't be used.",
        "incomplete": "The review was cut off before it was complete, so it couldn't be used.",
        "quote": "The review quoted text that isn't word for word in the documents or your profile, so it couldn't "
                 "be used.",
        "coverage": "The review didn't assess every passage of the documents as required, so it couldn't be used.",
    }
    if len(kinds) == 1 and next(iter(kinds)) in text:
        return text[next(iter(kinds))]
    return "The review couldn't be used because its output broke the review rules in more than one way."


def judge_rounds(events: list[dict[str, Any]], revs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    reviews = [e for e in events if e.get("kind") == "review"]
    numbers = {rv.get("review_id"): n for n, rv in enumerate(reviews, 1)}
    out = []
    for n, rv in enumerate(reviews, 1):
        invalid = rv.get("status") == "invalid"
        recovery = None
        if invalid:  # the bounded correction: a later review of the same pair that names this one
            fix = next((x for x in reviews if x.get("correction_of") and x.get("correction_of") == rv.get("review_id")),
                       None)
            if fix is None:
                recovery = {"status": None, "text": "No corrected review followed in this run."}
            elif fix.get("status") in ("clear", "blocked"):
                recovery = {"status": "recovered", "n": numbers.get(fix.get("review_id")),
                            "text": f"A corrected review was requested. Recovery succeeded: Review "
                                    f"{numbers.get(fix.get('review_id'))} was a valid review of the same documents."}
            else:
                recovery = {"status": fix.get("status"), "n": numbers.get(fix.get("review_id")),
                            "text": f"A corrected review was requested (Review {numbers.get(fix.get('review_id'))}), "
                                    f"but it {'couldn' + chr(39) + 't be used either' if fix.get('status') == 'invalid' else 'didn' + chr(39) + 't finish'}."}
        response = next((e for e in events if e.get("kind") == "tool_call" and str(e.get("actor", "")).startswith("preparer")
                         and e.get("seq", 0) > rv["seq"]), None)
        items = []
        for f in ([] if invalid else rv.get("findings") or []):
            v = next((x for x in revs if x["finding"] is f), None)
            items.append({"finding": f, "revision": v})
        out.append({"n": n, "event": rv, "status": rv.get("status"), "title": f"Review {n} — {REVIEW.get(rv.get('status'), rv.get('status'))}",
                    "pair": pair((rv.get("reviewed") or {}).get("resume_version"), (rv.get("reviewed") or {}).get("cover_letter_version")),
                    "summary": (plain_stop(rv.get("detail"), rv.get("stop_reason")) if rv.get("status") == "not_completed"
                                else humanize(rv.get("summary")) if not invalid else
                                invalid_review_reason((rv.get("code_validation") or {}).get("problems") or [])
                                + " It says nothing about the documents. It is not a finding about your "
                                  "qualifications."),
                    "recovery": recovery,
                    "errors": [humanize(p) for p in (rv.get("code_validation") or {}).get("problems") or []],
                    "unaccepted": rv.get("unaccepted_findings") or (rv.get("findings") if invalid else []) or [],
                    "items": items, "response": response, "correction_of": rv.get("correction_of")})
    return out


# --- light discovery: the Scout's decisions per job, grouped by the batch requests that made them -----------------
# The Scout reads several postings per request (next_prospects) and decides them in one request (record_decisions).
# These helpers regroup the recorded events per job so each job's own information, decision and outcome can be shown.
# They read recorded events only: nothing is inferred, and a missing detail is reported as not recorded.

NOT_RECORDED_TEXT = "Not recorded in this run."
DECISION_WORD = {"recommend": "Recommend", "skip": "Skip", "ask": "Ask you first"}
RECORDED_WORD = {"recommended": "Recommended", "skipped": "Skipped", "needs_answer": "Waiting for your answer"}


def discovery_batches(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Batches of light discovery: each ``next_prospects`` request with the postings software retrieved for it, the
    ``record_decisions`` request(s) that decided them, and per job every attempt (its part of the shared arguments
    and of the shared result). A recheck has no retrieval request (the workflow supplied the saved posting)."""
    obs = {(e.get("session"), e.get("agent_step"), e.get("tool")): e for e in events
           if e.get("kind") == "observation" and e.get("agent") == "scout"}
    calls = [e for e in events if e.get("kind") == "tool_call" and e.get("actor") == "scout model"
             and e.get("tool") in ("next_prospects", "record_decisions")]
    batches: list[dict[str, Any]] = []

    def new(call=None, o=None):
        r = (o or {}).get("result") if isinstance((o or {}).get("result"), dict) else {}
        b = {"number": len(batches) + 1, "fetch_call": call, "fetch_result": o,
             "prospects": {p["posting_id"]: p for p in r.get("prospects") or []},
             "order": [p["posting_id"] for p in r.get("prospects") or []],
             "unreadable": list(r.get("could_not_be_read") or []), "decide": [], "jobs": {}}
        batches.append(b)
        return b
    for c in calls:
        o = obs.get((c.get("session"), c.get("agent_step"), c.get("tool")))
        if c["tool"] == "next_prospects":
            new(c, o)
            continue
        b = batches[-1] if batches else new()
        args = c.get("arguments") if isinstance(c.get("arguments"), dict) else {}
        decisions = [d for d in args.get("decisions") or [] if isinstance(d, dict)]
        res = (o or {}).get("result") if isinstance((o or {}).get("result"), dict) else {}
        per = {r.get("posting_id"): r for r in res.get("results") or [] if isinstance(r, dict)}
        b["decide"].append({"call": c, "result": o, "jobs": len(decisions)})
        for d in decisions:
            pid = d.get("posting_id")
            out = per.get(pid)
            if out is None:  # the whole request was refused (or no result was recorded)
                out = {"accepted": False, "problems": list(res.get("problems") or ([res["error"]] if res.get("error")
                                                                                     else [])) or None}
            job = b["jobs"].setdefault(pid, {"posting_id": pid, "attempts": []})
            job["attempts"].append({"call_seq": c.get("seq"), "result_seq": (o or {}).get("seq"),
                                    "decision": d, "outcome": out, "shared_with": len(decisions)})
            if pid not in b["order"]:
                b["order"].append(pid)
    for b in batches:
        for pid in b["order"]:
            b["jobs"].setdefault(pid, {"posting_id": pid, "attempts": []})
            b["jobs"][pid]["prospect"] = b["prospects"].get(pid)
    return batches


def batch_counts(b: dict[str, Any]) -> dict[str, int]:
    out: dict[str, int] = {}
    for job in b["jobs"].values():
        k = job_final(job)["state"]
        out[k] = out.get(k, 0) + 1
    return out


def job_final(job: dict[str, Any]) -> dict[str, Any]:
    """The job's outcome in this run, from its last recorded attempt."""
    if not job["attempts"]:
        return {"state": "undecided", "text": "Shown to the Scout, but no decision about it was recorded in this run."}
    a = job["attempts"][-1]
    out, d = a["outcome"] or {}, a["decision"]
    if out.get("accepted"):
        rec = out.get("recorded")
        return {"state": rec or "recorded", "text": RECORDED_WORD.get(rec, str(rec or "Recorded"))}
    if out.get("kept_for_later"):
        return {"state": "kept_for_later", "text": "Not recorded: the search's target was already reached, so this job "
                                                   "was kept for a later search (an automatic rule)."}
    probs = "; ".join(humanize(p) for p in out.get("problems") or []) or NOT_RECORDED_TEXT
    return {"state": "refused", "text": f"Refused by an automatic check: {probs}"}


def job_story(job: dict[str, Any]) -> dict[str, Any]:
    """Plain facts about one job's decision in a batch (recorded values only)."""
    a = job["attempts"][-1] if job["attempts"] else None
    d = (a or {}).get("decision") or {}
    out = (a or {}).get("outcome") or {}
    proposed, recorded = d.get("fit_strength"), out.get("fit_strength")
    fit_note = ""
    if proposed and recorded and proposed != recorded:
        fit_note = (f"The Scout estimated “{proposed}”; it was recorded as “{recorded}” by an automatic rule "
                    "(a strong estimate with apparent gaps is recorded as reasonable).")
    refused = [x for x in job["attempts"][:-1] if not (x["outcome"] or {}).get("accepted")]
    q_by = None
    if out.get("questions"):
        q_by = ("software" if "software" in str(out.get("note") or "") else "scout")
    return {
        "decision": DECISION_WORD.get(d.get("decision"), d.get("decision")) if a else None,
        "fit": recorded or proposed, "fit_note": fit_note,
        "reason": d.get("reason") or "", "evidence_ids": list(d.get("evidence_ids") or []),
        "gaps": list(d.get("apparent_gaps") or []), "to_confirm": list(d.get("to_confirm") or []),
        "other_blockers": list(d.get("other_blockers") or []),
        "model_question": d.get("question") if d.get("decision") == "ask" else None,
        "model_condition": d.get("condition") if d.get("decision") == "ask" else None,
        "questions": list(out.get("questions") or []), "asked_by": q_by,
        "covered_by_answers": list(out.get("conditions_covered_by_saved_answers") or []),
        "final": job_final(job),
        "earlier_refusals": [{"text": "; ".join(humanize(p) for p in (x["outcome"] or {}).get("problems") or [])
                              or NOT_RECORDED_TEXT, "seq": x["call_seq"]} for x in refused],
        "shared_with": (a or {}).get("shared_with") or 0,
    }


def batch_title(b: dict[str, Any]) -> str:
    n = len(b["order"])
    c = batch_counts(b)
    parts = [f"{c[k]} {RECORDED_WORD.get(k, k).lower()}" for k in ("recommended", "needs_answer", "skipped") if c.get(k)]
    if c.get("kept_for_later"):
        parts.append(f"{c['kept_for_later']} kept for later")
    if c.get("refused"):
        parts.append(f"{c['refused']} refused")
    if c.get("undecided"):
        parts.append(f"{c['undecided']} undecided")
    reqs = len(b["decide"])
    head = (f"Batch {b['number']}: {plural(n, 'job')}" + (" retrieved automatically" if b["fetch_call"] else
                                                           " (the job's saved posting, supplied for a recheck)"))
    return head + f" · decided in {plural(reqs, 'model request')}" + (": " + ", ".join(parts) if parts else "")


# --- Memory: how one saved answer was used, from records only (INC-022) ----------------------------------------

AGENT_NAME = {"scout": "the Scout", "preparer": "the Preparer"}
AUTO_RESULT = {"recommended": "moved into Matches", "held": "stayed on hold for another reason",
               "needs_answer": "still waits for an answer", "skipped": "was set aside"}


def usage_lines(m: dict) -> list[tuple[str, str, dict | None]]:
    """(kind, sentence, link) for each recorded use of one saved answer, most specific first. Built only from records:
    an automatic application (a correction made without a model call), an accepted decision that cites the answer, a
    current document that cites it, and the runs whose agent input included it."""
    out: list[tuple[str, str, dict | None]] = []
    for a in m.get("applied_automatically") or []:
        out.append(("auto", f"Requirement confirmed by your answer on {day(a['at'])}: {a['title']} "
                            f"{AUTO_RESULT.get(a.get('disposition'), 'was updated')}.", {"posting_id": a["posting_id"]}))
    for c in m.get("cited_jobs") or []:
        out.append(("cited", f"Cited by the Scout in its recorded decision for {c['title']}.",
                    {"posting_id": c["posting_id"]}))
    for d in m.get("document_items") or []:
        out.append(("cited", f"Cited in your prepared documents for {d['title']}.", {"identity": d["identity"]}))
    n = m.get("supplied_runs") or 0
    if n:
        who = " and ".join(AGENT_NAME.get(a, a) for a in m.get("shared_with") or []) or "an agent"
        explicit = any(k == "cited" for k, _t, _l in out)
        out.append(("shared", f"Shared with {who} in {plural(n, 'run')}."
                    + ("" if explicit else " No explicit citation recorded."), None))
    if not out:
        out.append(("available", "Saved and available for this profile; not shared with an agent yet.", None))
    return out
