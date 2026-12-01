"""Deterministic date facts for one run (INC-021, 2026-12-01).

Live 2026-12-01 (Priya Raman, Sila Nanotechnologies): the Judge and the comparison received no run date, so
"June 2020 – Present" could not be turned into a duration and a supported "six years" was challenged. These helpers
compute elapsed time from the profile's own date lines against one explicit as-of date that the Preparer, the Judge
and the comparison all receive:

* "Present", "Current" and "Now" resolve to the run's as-of date.
* Precision is kept: a month-and-year date stays at month precision, a year-only date at year precision (the earliest
  possible month for a start, the latest for an end, and the range is marked approximate). No day is invented.
* Overlapping roles are merged for the total, so concurrent jobs are never double-counted.
* Only work records count as professional experience; coursework, projects and education never do.
* Degrees are labelled completed or expected from their own wording ("expected", "anticipated", "in progress").

Nothing here judges occupational scope: whether a role is "continuous improvement" experience is the reviewers'
judgement. The facts say how much time the dated work records cover.
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov",
                                       "dec"), 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_POINT = rf"(?:{_MON}\s+(?:\d{{1,2}}(?:st|nd|rd|th)?,?\s+)?((?:19|20)\d\d)|(\d{{1,2}})/((?:19|20)\d\d)|((?:19|20)\d\d))"
_END = rf"(?:{_POINT}|(present|current|now|today))"
_RANGE = re.compile(rf"{_POINT}\s*(?:[-–—]|to|until)\s*{_END}", re.IGNORECASE)


def _point(groups: tuple, start: bool) -> tuple[int, int, bool] | None:
    """(year, month, approximate) from one matched date. Year-only: January for a start, December for an end."""
    mon, y1, mm, y2, y3 = groups
    if y1:
        return int(y1), _MONTHS[mon.lower()[:3]], False
    if y2:
        return int(y2), max(1, min(12, int(mm))), False
    if y3:
        return int(y3), 1 if start else 12, True
    return None


def parse_range(text: str, as_of: date) -> dict[str, Any] | None:
    """The first date range in ``text`` with month precision, or None."""
    m = _RANGE.search(text or "")
    if not m:
        return None
    g = m.groups()
    s = _point(g[0:5], True)
    if g[10]:  # present / current / now
        e, open_ended = (as_of.year, as_of.month, False), True
    else:
        e, open_ended = _point(g[5:10], False), False
    if s is None or e is None:
        return None
    start, end = (s[0], s[1]), (e[0], e[1])
    if end < start:
        return None
    return {"start": f"{start[0]:04d}-{start[1]:02d}", "end": f"{end[0]:04d}-{end[1]:02d}", "open_ended": open_ended,
            "approximate": s[2] or e[2], "text": m.group(0)}


def _months(start: str, end: str, open_ended: bool = False) -> int:
    """Whole months from the start month to the end month. A closed range counts both months as worked
    (June 2020 – June 2020 = 1); an open one ("– Present") counts only months completed by the as-of month."""
    sy, sm = map(int, start.split("-"))
    ey, em = map(int, end.split("-"))
    return (ey - sy) * 12 + (em - sm) + (0 if open_ended else 1)


def _span(months: int) -> str:
    y, m = divmod(months, 12)
    parts = ([f"{y} year{'s' if y != 1 else ''}"] if y else []) + ([f"{m} month{'s' if m != 1 else ''}"] if m else [])
    return " ".join(parts) or "less than a month"


def experience_facts(profile: Any, as_of: date | str) -> dict[str, Any]:
    """Dated work records, the merged total of professional time, and degree status, as of the run date."""
    if isinstance(as_of, str):
        as_of = date.fromisoformat(as_of[:10])
    roles = []
    for r in profile.records:
        if r.section != "work":
            continue
        rng = None
        for line in [r.title] + r.text.splitlines():
            rng = parse_range(line, as_of)
            if rng:
                break
        roles.append({"ref": str(profile.ref(r.evidence_id)), "title": r.title,
                      **({"range": rng, "months": _months(rng["start"], rng["end"], rng["open_ended"])} if rng else
                         {"range": None, "months": None, "note": "no date range recorded"})})
    dated = sorted((x["range"]["start"], x["range"]["end"], x["range"]["open_ended"]) for x in roles if x["range"])
    merged: list[list] = []
    for s, e, o in dated:  # merge overlapping or adjacent periods so concurrent roles are not double-counted
        if merged and _months(merged[-1][1], s) <= 2:
            if (e, o) > (merged[-1][1], merged[-1][2]):
                merged[-1][1], merged[-1][2] = e, o
        else:
            merged.append([s, e, o])
    total = sum(_months(s, e, o) for s, e, o in merged)
    overlap = sum(x["months"] for x in roles if x["months"]) - total
    degrees = []
    for r in profile.records:
        if r.section != "education":
            continue
        t = (r.title + " " + r.text).lower()
        status = ("expected" if re.search(r"\b(expected|anticipated|in progress|candidate|pursuing)\b", t) else
                  "completed" if re.search(r"\b(19|20)\d\d\b|\bcompleted\b|\bgraduated\b", t) else "status not stated")
        degrees.append({"ref": str(profile.ref(r.evidence_id)), "title": r.title, "status": status})
    approx = any(x["range"] and x["range"]["approximate"] for x in roles)
    statement = (f"As of {as_of.isoformat()}: the dated work records cover {_span(total)} of professional time"
                 + (" (approximate: some dates give only a year)" if approx else "")
                 + (f", counting {_span(overlap)} of overlapping roles once" if overlap > 0 else "")
                 + (f" ({total // 12} complete years)" if total >= 12 else "") + ". Coursework, projects and degrees "
                   "are not professional experience. Whether a role counts toward a particular specialty is a "
                   "judgement about its content, not its dates.") if roles else "No dated work records."
    return {"as_of": as_of.isoformat(), "roles": roles, "total_professional_months": total,
            "total_professional": _span(total) if roles else None, "complete_years": total // 12,
            "overlap_months": max(overlap, 0), "approximate": approx, "degrees": degrees, "statement": statement}
