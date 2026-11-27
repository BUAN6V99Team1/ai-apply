"""Decision / Input / Comparison explanations for the agent tabs, built deterministically from a run's events.

Nothing here calls a model. Every sentence is filled from recorded facts (event numbers, tool names, page
counts, findings). The comparison names one specific simple rule and where it would succeed or fail on
*this* run; it never claims the agent is better overall, because that is measured (or not) in Evaluation.
"""

from __future__ import annotations

import re
from typing import Any

_STOP = {"and", "the", "for", "with", "of", "a", "an", "to", "in", "ii", "i", "iii", "senior", "sr", "jr", "lead"}


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]+", (text or "").casefold()) if len(w) > 2 and w not in _STOP}


def _obs(events: list[dict[str, Any]], tool: str, pid: str | None = None) -> list[dict[str, Any]]:
    out = []
    for e in events:
        if e.get("kind") == "observation" and e.get("tool") == tool and e.get("ok"):
            r = e.get("result") or {}
            if pid is None or r.get("posting_id") == pid or (r.get("brief") or {}).get("posting_id") == pid \
                    or (r.get("skip") or {}).get("posting_id") == pid or (r.get("question") or {}).get("posting_id") == pid:
                out.append(e)
    return out


def scout(events: list[dict[str, Any]], posting_id: str | None, role_focus: str) -> dict[str, str] | None:
    if not posting_id:
        return None
    disp = None
    for tool in ("recommend_posting", "skip_posting", "ask_candidate", "handoff_to_preparer", "record_rejection"):
        hits = _obs(events, tool, posting_id)
        if hits:
            disp = (tool, hits[-1])
    if disp is None:
        return None
    tool, ev = disp
    r = ev["result"]
    rec = r.get("brief") or r.get("skip") or r.get("question") or {}
    reads = _obs(events, "read_posting", posting_id)
    read = reads[-1] if reads else None
    mem = [e for e in events if e.get("kind") == "memory_retrieval" and e.get("posting_id") in (posting_id, None)
           and e.get("seq", 0) < ev.get("seq", 0)]
    verb = {"recommend_posting": "recommended", "handoff_to_preparer": "handed off", "skip_posting": "skipped",
            "record_rejection": "rejected", "ask_candidate": "paused with a question about"}[tool]
    title = (read or {}).get("result", {}).get("title") or rec.get("title") or posting_id
    reqs = rec.get("requirements") or []
    hard_unmet = [q["requirement"] for q in reqs if q.get("required") and q.get("status") != "met"]
    decision = (f"The Scout {verb} {title} at event #{ev.get('seq')} (tool `{tool}`), "
                + (f"after reading the posting at #{read['seq']}." if read else "without a recorded read."))
    if rec.get("fit_reason"):
        decision += f" Recorded reason: “{rec['fit_reason']}”"
    elif rec.get("reason"):
        decision += f" Recorded reason: “{rec['reason']}”"
    elif rec.get("question"):
        decision += f" Question: “{rec['question']}”"
    text_len = len((read or {}).get("result", {}).get("text", "") or "")
    inp = (f"The posting text it read ({text_len:,} characters"
           + (f", location “{read['result'].get('location')}”" if read and read["result"].get("location") else "")
           + (f", U.S. eligibility {read['result'].get('us_location_eligibility')}" if read and
              read["result"].get("us_location_eligibility") else "")
           + f"), the profile's evidence records, {len(reqs)} requirement(s) it assessed against them"
           + (f", and clarification memory supplied at event(s) {', '.join('#' + str(m['seq']) for m in mem)}"
              if mem else ", and no clarification memory") + ".")
    overlap = sorted(_words(title) & _words(role_focus))
    rule_yes = bool(overlap)
    agent_yes = tool in ("recommend_posting", "handoff_to_preparer")
    comp = (f"Simple rule: “recommend when the job title shares a word with the profile's focus ({role_focus})”. "
            f"It would have {'recommended' if rule_yes else 'skipped'} this job"
            + (f" (shared: {', '.join(overlap)})" if overlap else "") + ", "
            + ("the same outcome as the Scout. " if rule_yes == agent_yes else "a different outcome from the Scout. "))
    if hard_unmet:
        comp += (f"The rule cannot see requirements stated only in the posting body, such as “{hard_unmet[0]}”, "
                 "which the Scout assessed against the evidence. ")
    else:
        comp += "Where the title is generic, the rule would succeed or fail by chance; the Scout read the requirements. "
    comp += "Whether the Scout is more accurate across many postings is not measured yet (see Evaluation)."
    return {"Decision": decision, "Input": inp, "Comparison": comp}


def preparer(events: list[dict[str, Any]]) -> dict[str, str] | None:
    calls = [e for e in events if e.get("kind") == "tool_call" and e.get("actor") == "preparer model"]
    if not calls:
        return None
    renders = _obs(events, "render_draft")
    reviews = [e for e in events if e.get("kind") == "review"]
    queued = _obs(events, "queue_for_review")
    term = next((e for e in reversed(events) if e.get("agent") == "preparer" and e.get("kind") in ("terminal", "stop")), None)
    if queued:
        d = queued[-1]["result"]["package"]["documents"]
        decision = (f"The Preparer queued {d['resume']['version']} + {d['cover_letter']['version']} at event "
                    f"#{queued[-1]['seq']} after {len(calls)} model step(s); the package is an unapproved draft.")
    else:
        decision = (f"The Preparer did not queue a package: {term.get('status')} ({term.get('stop_reason')}) at event "
                    f"#{term.get('seq')}." if term else "The Preparer has not finished.")
    pages = ", ".join(f"{e['result']['version']} {e['result']['measured_pages']} p" for e in renders) or "none"
    handoff = next((e for e in events if e.get("kind") == "handoff"), None)
    nreq = len(((handoff or {}).get("brief") or {}).get("requirements") or [])
    inp = (f"The Scout's saved brief ({nreq} assessed requirement(s)), the posting snapshot, the profile's evidence "
           f"records, the renderer's measured pages ({pages}), and {len(reviews)} judge review(s)"
           + (" with findings" if any(r.get("findings") for r in reviews) else "") + ".")
    over = [e for e in renders if not e["result"]["within_limit"]]
    comp = ("Simple rule: “fill a fixed template with every evidence record”. ")
    if over:
        comp += (f"In this run the first render of {over[0]['result']['version']} measured "
                 f"{over[0]['result']['measured_pages']} pages, over the limit; a fixed template has no step that chooses "
                 "what to cut, while the Preparer saved a shorter version. ")
    else:
        comp += ("It would always cite real records, and here every render fit its page limit, so it might also have "
                 "produced an acceptable length; it would not tailor the letter to this posting's requirements. ")
    if any(r.get("findings") for r in reviews):
        comp += "It also could not respond to the judge's findings. "
    comp += "No measured comparison exists yet (see Evaluation)."
    return {"Decision": decision, "Input": inp, "Comparison": comp}


def judge(review: dict[str, Any]) -> dict[str, str]:
    rv = review.get("reviewed") or {}
    invalid = review.get("status") == "invalid"
    f = [] if invalid else (review.get("findings") or [])
    errs = (review.get("code_validation") or {}).get("problems") or []
    decision = (f"The judge returned {str(review.get('status')).upper()} for {rv.get('resume_version')} + "
                f"{rv.get('cover_letter_version')} at event #{review.get('seq')}"
                + (f": its output failed code validation ({'; '.join(errs)}), so it established nothing and its text "
                   "is not treated as findings" if invalid else (f", with {len(f)} finding(s)" if f else ", with no findings"))
                + ". It selects no tools; it returns a review that code validates before the Preparer sees it.")
    inp = (f"The posting text (hash {str(rv.get('posting_text_sha256'))[:12]}…), the evidence records of profile "
           f"version {rv.get('profile_version')}, and the exact passages of both documents (hashes "
           f"{rv.get('resume_hash')} / {rv.get('cover_letter_hash')}); "
           + (f"plus, as a correction request for {review['correction_of']}, its previous output and validation errors."
              if review.get("correction_of") else "no earlier conversation."))
    if f:
        x = f[0]
        comp = (f"Simple rule: “flag any passage whose words do not appear verbatim in a cited record”. On “{x['excerpt']}” "
                f"it {'might also flag' if x['issue_type'] == 'unsupported_claim' else 'could miss'} the problem: "
                f"{x['issue_type'].replace('_', ' ')} is about meaning, not wording. ")
    else:
        comp = ("Simple rule: “flag any passage whose words do not appear verbatim in a cited record”. It would pass "
                "verbatim lines and over-flag fair paraphrases; it cannot judge meaning such as “led” versus "
                "“contributed to”. ")
    comp += "Agreement with independent human labels is not measured yet (see Evaluation)."
    return {"Decision": decision, "Input": inp, "Comparison": comp}
