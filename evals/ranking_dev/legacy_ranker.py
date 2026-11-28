"""Frozen copy of the title ranker as it ran in the live Renata search (aiapply/sources/pool.py before
ranking-2026-11-28), kept only so the development comparison can be rerun. Evaluation code; not imported at runtime."""
import re
from datetime import datetime, timezone

_STOP = {"and", "the", "for", "with", "of", "a", "an", "to", "in", "on", "at", "by", "or", "ii", "iii", "i", "iv", "sr",
         "jr", "senior", "junior", "lead", "staff", "principal", "associate", "assistant", "manager", "specialist", "head",
         "director", "vp", "intern", "remote", "hybrid", "team", "new", "us", "u", "s", "based", "level", "phase",
         "using", "use", "used", "from", "into", "about", "years", "year", "work", "role", "full", "time", "per", "via",
         "support", "program", "programs", "general", "group", "global", "safety", "services", "service", "business",
         "customer", "experience", "systems", "system", "tools", "power", "early", "career"}
ROLE_NOUNS = {"analyst", "engineer", "scientist", "programmer", "manager", "specialist", "associate", "coordinator",
              "technician", "developer", "designer", "representative", "executive", "accountant", "planner",
              "administrator", "consultant", "supervisor", "operator", "researcher", "statistician", "architect"}
_SENIOR = re.compile(r"\b(senior|sr\.?|lead|staff|manager)\b", re.IGNORECASE)
_ENTRY = re.compile(r"\b(intern|internship|early career|new grad|graduate program|apprentice)\b", re.IGNORECASE)
_VERY_SENIOR = re.compile(r"\b(principal|director|head|vp|vice president|chief)\b", re.IGNORECASE)


def words(text):
    return {w for w in re.findall(r"[a-z][a-z0-9+#]*", (text or "").casefold()) if len(w) > 2 and w not in _STOP}


def stems(text):
    return {w[:5] for w in words(text)}


def _experience_years(profile, end_year=2026):
    years = []
    for r in profile.records:
        if r.section != "work":
            continue
        found = [int(y) for y in re.findall(r"(?:19|20)\d\d", r.text)]
        if found:
            years.append(min(found))
    return max(0, end_year - min(years)) if years else 0


def profile_terms(profile, role_focus=""):
    core = stems(role_focus)
    support = set()
    roles = {w for w in re.findall(r"[a-z]+", role_focus.lower()) if w in ROLE_NOUNS}
    for r in profile.records:
        if r.section == "work":
            title = r.title.split("—")[-1] if "—" in r.title else r.title
            core |= stems(title)
            roles |= {w for w in re.findall(r"[a-z]+", title.lower()) if w in ROLE_NOUNS}
        elif r.section in ("project", "certification", "skill"):
            support |= stems(r.title + " " + (r.text if r.section == "skill" else ""))
    return core, support - core, roles, _experience_years(profile)


def score_title(title, terms):
    core, support, roles, years = terms
    t = stems(title)
    c, s = sorted(t & core), sorted(t & support)
    if not c and len(s) < 2:
        return 0
    score = 3 * min(len(c), 2) + min(len(s), 2)
    if years >= 2 and _ENTRY.search(title):
        score -= 3
    if years < 6 and _VERY_SENIOR.search(title):
        score -= 5
    elif years < 6 and _SENIOR.search(title):
        score -= 3
    title_roles = {w for w in re.findall(r"[a-z]+", title.lower()) if w in ROLE_NOUNS}
    if roles and title_roles and not (title_roles & roles):
        score -= 2
    return max(score, 1)


def batch_order(listings, profile, role_focus, batches=9, size=12, per_employer=3):
    """The order the Scout would have been shown: the old sort (score, then U.S. before unknown, then employer NAME),
    then batches of 12 with at most 3 per employer first."""
    terms = profile_terms(profile, role_focus)
    cands = [(score_title(x["title"], terms), x) for x in listings]
    cands = [(s, x) for s, x in cands if s]
    cands.sort(key=lambda r: (-r[0], r[1]["eligibility"] == "unknown", r[1]["employer"], r[1]["title"], r[1]["identity"]))
    rest = [x for s, x in cands]
    out = []
    for _ in range(batches):
        batch, per = [], {}
        for x in rest:
            if len(batch) >= size:
                break
            if per.get(x["employer"], 0) < per_employer:
                batch.append(x)
                per[x["employer"]] = per.get(x["employer"], 0) + 1
        for x in rest:
            if len(batch) >= size:
                break
            if x not in batch:
                batch.append(x)
        ids = {b["identity"] for b in batch}
        rest = [x for x in rest if x["identity"] not in ids]
        out += batch
    return out, len(cands)
