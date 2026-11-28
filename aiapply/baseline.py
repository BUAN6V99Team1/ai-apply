"""Rule-based baseline: a résumé and cover letter with zero model calls, for comparison with the agentic Preparer.

Frozen rules ``BASELINE_VERSION`` (documented here and in README; change the version string with any rule change):

1. **Posting terms.** Words of at least three letters from the posting, minus stop words, each weighted by where it
   appears: 3 in required-qualification bullets (``requirements.posting_items``), 2 in the title, 2 in preferred
   bullets, 1.5 in duty bullets, 1 elsewhere (the highest weight wins). Terms are compared on their first six letters
   so "analysis" and "analyst" match.
2. **Evidence scores.** For each uploaded-profile record and each *active* saved answer: the sum of the weights of
   distinct posting terms it contains, times a section factor (work 1.0, project 0.9, certification 0.8, education
   0.7, skill 0.6, saved answer 0.6, other 0.3); work records also get a recency bonus (+20% for the most recent,
   +10% for the second). Ties break by evidence ID. Bullet lines are scored the same way, without factors.
3. **Selection.** Résumé: up to 4 work records (most recent first), up to 2 projects (best score first), all
   education and certification records, all skill records; each work record keeps up to 4 bullets and each project
   up to 2 (best-scoring bullets, original order kept). A record keeping all its bullets is *included*; one losing
   bullets is *condensed*; one not used is *omitted*. Dates and location lines become the entry's subheading.
4. **Wording.** Every résumé bullet is an original evidence line, copied verbatim (bullet marker removed). The summary
   and the letter use fixed template sentences around verbatim record titles, bullets and skill items; nothing is
   paraphrased or invented. A saved answer is used only if, after dropping a leading bare "Yes"/"No" token, at least
   six words remain and they share a posting term (an answer starting with "No" is never used); that remaining sentence (the candidate's own words) is used as one
   résumé line and one letter sentence. A bare "yes", the question text, and question/answer markup never appear in
   the documents. Answers that are conflicting or not active are never used. (Changed in baseline-rules-2026-11-29;
   baseline-rules-2026-11-28 quoted the question and the raw answer.)
5. **Limits.** The same renderer and page limits as the Preparer (résumé 1-2 pages, letter 1). While a document is
   over its limit, the lowest-scoring remaining bullet (never an entry's last bullet) is removed, then the
   lowest-scoring project or older job; each removal is recorded.

The baseline never sees the agent's plan, drafts, Judge findings or revisions: it is generated from the posting,
the profile version and the additional-evidence snapshot only, before the Preparer starts.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from aiapply.preparer.render import PAGE_LIMITS, RenderError

BASELINE_VERSION = "baseline-rules-2026-11-29"
BASELINE_HISTORY = ("baseline-rules-2026-11-29", "baseline-rules-2026-11-28")
DISCOVERY_RULES_VERSION = "discovery-rules-2026-11-29"
_YESNO = re.compile(r"^\s*(?:yes|no|yep|nope|correct)\b[\s.,;:!—–-]*", re.IGNORECASE)


def answer_statement(answer: str) -> str | None:
    """The candidate's own statement in a saved answer, without a leading bare yes/no; None when fewer than six words
    remain (a bare "yes" only makes sense with its question, so it is never used on its own)."""
    if re.match(r"^\s*(?:no|nope)\b", answer or "", re.IGNORECASE):
        return None  # a negative answer is not a statement to put on a résumé
    rest = _YESNO.sub("", answer or "").strip()
    if len(rest.split()) < 6:
        return None
    return rest[0].upper() + rest[1:]
LABEL = "Rule-based baseline (no model)"
_STOP = set("""the and for with you your our are will can who that this from into such including include etc other
related able ability strong years year experience demonstrated proven working work knowledge understanding skills skill
solid excellent good great deep plus least equivalent relevant similar required preferred must should like tools within
across using have has team role job about what all any more most new well per their they them its also via both each
than then when where which while not but may one two three four five six ten based help support make making across our
company position candidate candidates opportunity""".split())
SECTION_FACTOR = {"work": 1.0, "project": 0.9, "certification": 0.8, "education": 0.7, "skill": 0.6, "answer": 0.6,
                  "other": 0.3}
_META = re.compile(r"^(dates|location)\s*:", re.IGNORECASE)


def _stem(w: str) -> str:
    return w[:6]


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z][a-z+#]{2,}", (text or "").lower()) if w not in _STOP}


def posting_terms(posting: Any) -> dict[str, float]:
    from aiapply.scout.requirements import posting_items
    weight = {"required": 3.0, "preferred": 2.0, "duty": 1.5, "review": 1.5}
    terms: dict[str, float] = {}
    for t in _words(posting.text):
        terms[t] = 1.0
    for kind, _h, item in posting_items(posting.text):
        for t in _words(item):
            terms[t] = max(terms.get(t, 1.0), weight.get(kind or "", 1.0))
    for t in _words(posting.title):
        terms[t] = max(terms.get(t, 1.0), 2.0)
    return terms


def _score(text: str, terms: dict[str, float]) -> tuple[float, list[str]]:
    hit = sorted(_words(text) & set(terms))
    return round(sum(terms[t] for t in hit), 3), hit


def _lines(record_text: str) -> list[str]:
    return [l[2:].strip() for l in record_text.splitlines() if l.startswith("- ")]


def _top_level_items(text: str) -> list[str]:
    """Split a skills line on commas outside parentheses: "SQL (SQL Server, PostgreSQL), Excel" -> 2 items."""
    items, depth, cur = [], 0, ""
    for ch in text:
        depth += ch == "("
        depth -= ch == ")" and depth > 0
        if ch == "," and depth == 0:
            items.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [i for i in items + [cur.strip()] if i]


def inputs_key(profile_version: str, snapshot_sha: str, posting_text: str) -> str:
    h = hashlib.sha256(json.dumps([BASELINE_VERSION, profile_version, snapshot_sha,
                                   hashlib.sha256(posting_text.encode("utf-8")).hexdigest()]).encode()).hexdigest()
    return h[:16]


def rank_evidence(profile: Any, snapshot: Any, posting: Any) -> list[dict[str, Any]]:
    terms = posting_terms(posting)
    works = [r for r in profile.records if r.section == "work"]
    out = []
    for r in profile.records:
        raw, hit = _score(r.title + " " + r.text, terms)
        factor = SECTION_FACTOR.get(r.section, 0.3)
        bonus = 1.0
        if r.section == "work" and works:
            idx = works.index(r)
            bonus = 1.2 if idx == 0 else 1.1 if idx == 1 else 1.0
        out.append({"ref": str(profile.ref(r.evidence_id)), "section": r.section, "title": r.title,
                    "score": round(raw * factor * bonus, 3), "matched_terms": hit[:12]})
    for item in (snapshot.items if snapshot is not None else []):
        if item.get("status") != "active":
            continue
        raw, hit = _score(item["question"] + " " + item["answer"], terms)
        out.append({"ref": item["ref"], "section": "answer", "title": item["question"], "score": round(raw * 0.6, 3),
                    "matched_terms": hit[:12],
                    "usable": answer_statement(item["answer"]) is not None and bool(hit)})
    out.sort(key=lambda x: (-x["score"], x["ref"]))
    return out


def build(profile: Any, snapshot: Any, posting: Any) -> tuple[dict, dict, dict[str, Any]]:
    """(résumé content, cover-letter content, selection record) before any length fitting."""
    terms = posting_terms(posting)
    ranked = rank_evidence(profile, snapshot, posting)
    score_of = {x["ref"]: x for x in ranked}
    recs = {str(profile.ref(r.evidence_id)): r for r in profile.records}

    def entry(ref: str, keep: int) -> tuple[dict, int, int]:
        r = recs[ref]
        lines = _lines(r.text)
        meta = [l for l in lines if _META.match(l)]
        body = [l for l in lines if not _META.match(l)]
        scored = sorted(range(len(body)), key=lambda i: (-_score(body[i], terms)[0], i))[:keep]
        kept = [body[i] for i in sorted(scored)]
        return ({"heading": r.title, "subheading": " · ".join(meta), "source_ref": ref,
                 "bullets": [{"text": b, "evidence_refs": [ref]} for b in kept]}, len(kept), len(body))

    decisions: dict[str, dict[str, Any]] = {}

    def decide(ref: str, kept: int, total: int, rule: str) -> None:
        decisions[ref] = {"decision": "include" if kept >= total else "condense", "kept_lines": kept,
                          "total_lines": total, "rule": rule}

    sections = []
    works = [str(profile.ref(r.evidence_id)) for r in profile.records if r.section == "work"][:4]
    if works:
        ents = []
        for ref in works:
            e, k, t = entry(ref, 4)
            ents.append(e)
            decide(ref, k, t, "work record (most recent four), up to 4 best-scoring lines")
        sections.append({"heading": "Experience", "entries": ents})
    projects = sorted([str(profile.ref(r.evidence_id)) for r in profile.records if r.section == "project"],
                      key=lambda ref: (-score_of[ref]["score"], ref))[:2]
    if projects:
        ents = []
        for ref in projects:
            e, k, t = entry(ref, 2)
            ents.append(e)
            decide(ref, k, t, "project (two best-scoring), up to 2 best-scoring lines")
        sections.append({"heading": "Projects", "entries": ents})
    for sec, heading in (("education", "Education"), ("certification", "Certifications")):
        refs = [str(profile.ref(r.evidence_id)) for r in profile.records if r.section == sec]
        if refs:
            ents = []
            for ref in refs:
                e, k, t = entry(ref, 2)
                ents.append(e)
                decide(ref, k, t, f"{sec} (all), up to 2 lines")
            sections.append({"heading": heading, "entries": ents})
    skills = [r for r in profile.records if r.section == "skill"]
    if skills:
        ents = []
        for r in skills:
            ref = str(profile.ref(r.evidence_id))
            items = re.sub(r"^-\s+\*\*.+?:\*\*\s*", "", r.text).strip()
            ents.append({"heading": r.title, "subheading": "", "source_ref": ref,
                         "bullets": [{"text": items, "evidence_refs": [ref]}]})
            decide(ref, 1, 1, "skills (all)")
        sections.append({"heading": "Skills", "entries": ents})
    answers = [x for x in ranked if x["section"] == "answer" and x.get("usable")]
    items_by_ref = {i["ref"]: i for i in (snapshot.items if snapshot is not None else [])}
    if answers:
        ents = []
        for a in answers[:2]:
            it = items_by_ref[a["ref"]]
            ents.append({"heading": "Additional information you provided", "subheading": "", "source_ref": a["ref"],
                         "bullets": [{"text": answer_statement(it["answer"]), "evidence_refs": [a["ref"]]}]})
            decisions[a["ref"]] = {"decision": "include", "kept_lines": 1, "total_lines": 1,
                                   "rule": "saved answer whose own statement (without a bare yes/no) has six or more "
                                           "words sharing a posting term"}
        sections.append({"heading": "Additional information", "entries": ents})

    # summary: fixed template around verbatim titles and skill items
    top_work = [recs[r].title for r in works[:2]]
    skill_items = []
    for r in skills:
        for it in _top_level_items(re.sub(r"^-\s+\*\*.+?:\*\*\s*", "", r.text).rstrip(".")):
            it = it.strip()
            if it and _score(it, terms)[0] > 0 and it not in skill_items:
                skill_items.append(it)
    summary_bits = []
    if top_work:
        summary_bits.append("Experience: " + "; ".join(top_work) + ".")
    if skill_items:
        summary_bits.append("Skills matching this posting: " + ", ".join(skill_items[:8]) + ".")
    summary_refs = works[:2] + [str(profile.ref(r.evidence_id)) for r in skills
                                if any(it in r.text for it in skill_items[:8])]
    resume = {"summary": {"text": " ".join(summary_bits) or "Candidate profile.", "evidence_refs": summary_refs or works[:1]},
              "sections": sections}

    # cover letter: fixed template around verbatim lines of the two best-scoring work or project records
    best = [x for x in ranked if x["section"] in ("work", "project")][:2]
    paras = [{"text": f"I am applying for the {posting.title} position at {posting.employer}.", "evidence_refs": []}]
    for n, b in enumerate(best):
        ref = b["ref"]
        body = [l for l in _lines(recs[ref].text) if not _META.match(l)]
        top = sorted(body, key=lambda l: (-_score(l, terms)[0], body.index(l)))[:2 if n == 0 else 1]
        top = [t.rstrip(".") for t in sorted(top, key=body.index)]
        lead = "My experience includes" if n == 0 else "Related work"
        paras.append({"text": f"{lead} ({recs[ref].title}): " + "; ".join(top) + ".", "evidence_refs": [ref]})
    if answers:
        it = items_by_ref[answers[0]["ref"]]
        stmt = answer_statement(it["answer"])
        paras.append({"text": stmt if stmt.endswith((".", "!", "?")) else stmt + ".", "evidence_refs": [it["ref"]]})
    if skill_items:
        paras.append({"text": "Skills that match the posting: " + ", ".join(skill_items[:8]) + ".",
                      "evidence_refs": [str(profile.ref(r.evidence_id)) for r in skills
                                        if any(it in r.text for it in skill_items[:8])]})
    paras.append({"text": "Thank you for considering my application.", "evidence_refs": []})
    letter = {"paragraphs": paras}

    for x in ranked:
        decisions.setdefault(x["ref"], {"decision": "omit", "kept_lines": 0, "total_lines": None,
                                        "rule": "not selected by the rules above"})
    selection = {"baseline_version": BASELINE_VERSION, "posting_terms": len(terms),
                 "ranking": [{**x, **decisions[x["ref"]]} for x in ranked], "fitting": []}
    return resume, letter, selection


def _fit(document: str, content: dict, render, selection: dict, terms: dict[str, float]) -> tuple[dict, Any]:
    lo, hi = PAGE_LIMITS[document]
    out = render(document, content)
    steps = 0
    while out.pages > hi and steps < 80:
        steps += 1
        if document == "resume":
            cands = [(_score(b["text"], terms)[0], si, ei, bi) for si, s in enumerate(content["sections"])
                     for ei, e in enumerate(s["entries"]) for bi, b in enumerate(e["bullets"]) if len(e["bullets"]) > 1]
            if cands:
                sc, si, ei, bi = min(cands, key=lambda c: (c[0], -c[1], -c[2], -c[3]))
                removed = content["sections"][si]["entries"][ei]["bullets"].pop(bi)
                selection["fitting"].append({"document": document, "removed_line": removed["text"][:120],
                                             "ref": removed["evidence_refs"][0], "rule": "lowest-scoring bullet"})
            else:
                dropped = None
                for s in reversed(content["sections"]):
                    if s["heading"] in ("Projects", "Experience") and len(s["entries"]) > 1:
                        dropped = s["entries"].pop()
                        break
                if dropped is None:
                    break
                selection["fitting"].append({"document": document, "removed_entry": dropped["heading"][:120],
                                             "ref": dropped["source_ref"], "rule": "last project or oldest job"})
        else:
            paras = content["paragraphs"]
            if len(paras) <= 3:
                break
            removed = paras.pop(-2)
            selection["fitting"].append({"document": document, "removed_paragraph": removed["text"][:120],
                                         "rule": "drop the last content paragraph"})
        out = render(document, content)
    return content, out


def generate(profile: Any, snapshot: Any, posting: Any, renderer: Any, out_dir: Path, as_of: str) -> dict[str, Any]:
    """Build, fit and render the baseline pair into ``out_dir``. Returns the manifest (also written to disk)."""
    resume, letter, selection = build(profile, snapshot, posting)
    terms = posting_terms(posting)
    context = {"contact": profile.contact, "as_of": as_of,
               "posting": {"posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer}}
    out_dir.mkdir(parents=True, exist_ok=True)
    docs: dict[str, Any] = {}
    status = "completed"
    for document, content in (("resume", resume), ("cover_letter", letter)):
        try:
            content, rendered = _fit(document, content, lambda d, c: renderer.render(d, c, context), selection, terms)
        except RenderError as exc:
            status = "failed"
            docs[document] = {"error": str(exc)}
            continue
        lo, hi = PAGE_LIMITS[document]
        (out_dir / f"{document}.json").write_text(json.dumps(content, indent=2, ensure_ascii=False) + "\n",
                                                  encoding="utf-8", newline="\n")
        (out_dir / f"{document}.pdf").write_bytes(rendered.pdf_bytes)
        docs[document] = {"json": f"{document}.json", "pdf": f"{document}.pdf", "measured_pages": rendered.pages,
                          "within_limit": lo <= rendered.pages <= hi,
                          "content_hash": hashlib.sha256(json.dumps(content, sort_keys=True, ensure_ascii=False)
                                                         .encode()).hexdigest()[:16]}
        if not lo <= rendered.pages <= hi:
            status = "failed"
    # the final selection reflects what the fitted documents actually cite
    cited = set()
    for document in ("resume", "cover_letter"):
        p = out_dir / f"{document}.json"
        if p.exists():
            c = json.loads(p.read_text(encoding="utf-8"))
            if document == "resume":
                cited |= set(c["summary"]["evidence_refs"])
                cited |= {r for s in c["sections"] for e in s["entries"] for b in e["bullets"] for r in b["evidence_refs"]}
            else:
                cited |= {r for para in c["paragraphs"] for r in para["evidence_refs"]}
    for row in selection["ranking"]:
        row["cited"] = row["ref"] in cited
        if row["decision"] != "omit" and not row["cited"]:
            row["decision"], row["rule"] = "omit", row["rule"] + "; removed when fitting the page limit"
    manifest = {"label": LABEL, "baseline_version": BASELINE_VERSION, "model_calls": 0, "status": status,
                "inputs": {"profile_version": profile.version,
                           "additional_evidence_sha256": snapshot.sha256 if snapshot is not None else None,
                           "posting_id": posting.posting_id,
                           "posting_text_sha256": hashlib.sha256(posting.text.encode("utf-8")).hexdigest()[:16],
                           "inputs_key": inputs_key(profile.version, snapshot.sha256 if snapshot is not None else "",
                                                    posting.text)},
                "documents": docs, "selection": "selection.json", "as_of": as_of}
    (out_dir / "selection.json").write_text(json.dumps(selection, indent=2, ensure_ascii=False) + "\n",
                                            encoding="utf-8", newline="\n")
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                           encoding="utf-8", newline="\n")
    return manifest


def rank_postings(profile: Any, snapshots: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Zero-model discovery comparison: keyword/rule-based match of each saved posting snapshot to the profile.
    This is not a verified qualification assessment."""
    from aiapply.postings import Posting
    prof_words = _words(" ".join(r.title + " " + r.text for r in profile.records))
    out = []
    for pid, snap in snapshots.items():
        p = Posting(pid, snap.get("title", ""), snap.get("employer", ""), snap.get("location", ""), "", "", "",
                    snap.get("text", ""))
        terms = posting_terms(p)
        req = {t for t, w in terms.items() if w >= 3.0}
        hit = prof_words & set(terms)
        req_cov = len(req & prof_words) / len(req) if req else 0.0
        score = round(sum(terms[t] for t in hit) / max(1.0, sum(terms.values())) * 100, 1)
        label = "strong" if req_cov >= 0.6 else "moderate" if req_cov >= 0.4 else "weak"
        out.append({"posting_id": pid, "title": p.title, "employer": p.employer, "score": score,
                    "required_term_coverage": round(req_cov, 2), "rule_match": label,
                    "matched_required_terms": sorted(req & prof_words)[:10]})
    out.sort(key=lambda x: (-x["required_term_coverage"], -x["score"], x["posting_id"]))
    for i, x in enumerate(out, 1):
        x["rank"] = i
    return out


DISCOVERY_LABEL = ("Keyword/rule-based matching, not a verified qualification assessment.")


def rank_listings(profile: Any, listings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Listing-level ranking (discovery-rules-2026-11-29): only fields every approach could see before reading a
    posting (title, employer, location, location eligibility). Score = number of distinct profile terms (first six
    letters) in the title, + 0.5 if the location is U.S. or remote; ties by identity. No full text, no Scout output."""
    prof = _words(" ".join(r.title + " " + r.text for r in profile.records))
    out = []
    for x in listings:
        hit = sorted(_words(x.get("title", "")) & prof)
        loc = 0.5 if x.get("eligibility") in ("us", "remote_us") else 0.0
        out.append({"posting_id": x["identity"], "title": x.get("title", ""), "employer": x.get("employer", ""),
                    "score": len(hit) + loc, "title_terms": hit})
    out.sort(key=lambda r: (-r["score"], r["posting_id"]))
    for i, r in enumerate(out, 1):
        r["rank"] = i
    return out


def write_discovery_comparison(profile: Any, search_dir: Path, listings: list[dict[str, Any]] | None = None
                               ) -> dict[str, Any] | None:
    """Zero-model discovery comparison, written once when a search finishes; never regenerated while browsing.

    * ``listing_level``: the whole initial eligible listing pool this search had (when saved), ranked by listing
      fields only, independent of the Scout's selections and verdicts. The Scout's later choices are shown beside
      it only as positions in that ranking.
    * ``read_subset``: a full-text keyword check of only the postings the Scout chose to read. It cannot measure
      discovery quality, because the Scout selected that subset.
    No extra posting text is fetched for either."""
    sess = search_dir / "scout_session.json"
    snaps = json.loads(sess.read_text(encoding="utf-8")).get("posting_snapshots") or {} if sess.exists() else {}
    if not snaps and not listings:
        return None
    scout = {}
    res = search_dir / "results.json"
    if res.exists():
        for r in json.loads(res.read_text(encoding="utf-8")).get("results") or []:
            scout[r["posting_id"]] = r.get("disposition")
    out: dict[str, Any] = {"label": DISCOVERY_LABEL, "discovery_rules_version": DISCOVERY_RULES_VERSION,
                           "model_calls": 0, "profile_version": profile.version,
                           "note": ("Different recommendations do not show that either method is wrong: there are no "
                                    "labelled reference answers for these postings.")}
    if listings:
        ranked = rank_listings(profile, listings)
        read = set(snaps)
        pos = {r["posting_id"]: r["rank"] for r in ranked}
        out["listing_level"] = {
            "scope": (f"The initial eligible listing pool of this search: {len(ranked)} U.S. or unknown-location "
                      f"listings across {len({x.get('employer') for x in listings})} boards, ranked by title and "
                      "location only (fields both approaches could see before reading)."),
            "listings": len(ranked), "top": ranked[:50],
            "scout_read": [{"posting_id": p, "listing_rank": pos.get(p), "scout_disposition": scout.get(p, "read")}
                           for p in sorted(read, key=lambda p: pos.get(p, 10**9))],
            "rule_top_20_read_by_scout": sum(1 for r in ranked[:20] if r["posting_id"] in read)}
    else:
        out["listing_level"] = None
        out["listing_level_note"] = ("Not available: this search did not save its initial listing pool (searches "
                                     "before 2026-11-29), and the board cache has been refreshed since.")
    if snaps:
        sub = rank_postings(profile, snaps)
        for row in sub:
            row["scout_disposition"] = scout.get(row["posting_id"], "read, no disposition")
        out["read_subset"] = {"scope": (f"Only the {len(sub)} postings the Scout chose to read (full text). The Scout "
                                        "selected this subset, so it cannot measure discovery quality."),
                              "ranking": sub}
    (search_dir / "discovery_baseline.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                                                         encoding="utf-8", newline="\n")
    return out
