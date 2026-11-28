"""Offline development scan (no model call, no network): which of the LIVE Scout's saved "met" items would a
proposed support check ask the Scout to explain? Reads the two saved Renata discovery traces and the profile.

The draft check is the proposal in docs/review/unsupported_recommendation_5165121007_2026-11-28.md. It does not decide
qualification. For a required "met" item in a specific category, it reports whether the requirement's key terms
appear in any cited record. A missing term means "explain the connection", not "unmet". A term that does appear is
NOT proof of support. Years are reported but never flagged by term (dates need reading, not matching).

    python evals/assessment_support/scan_met_items.py <account runs dir for renata-okafor> [out.json]
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

CATEGORIES = {
    "named_system": re.compile(r"\b(ERP|CRM|WMS|TMS|MRP|SAP|Oracle|NetSuite|Salesforce|Coupa|Workday|Tableau|Power BI|"
                               r"Qlik\w*|Blue Yonder|JIRA|Odoo|SQL|Python|Excel)\b", re.I),
    "years": re.compile(r"\b\d+\s*\+?\s*(?:-\s*\d+\s*)?years?\b", re.I),
    "industry_environment": re.compile(r"\b(manufactur\w*|aerospace|defen[cs]e|automotive|healthcare|pharma\w*|"
                                       r"semiconductor|hardware|retail|e-?commerce|freight forward\w*|3PL|carrier|"
                                       r"production|assembl\w*)\b", re.I),
    "legal_eligibility": re.compile(r"\b(citizen\w*|U\.?S\.? person|clearance|work authori[sz]ation|ITAR|export)\b", re.I),
    "travel": re.compile(r"\btravel\w*\b", re.I),
}


def categories(text: str) -> dict[str, list[str]]:
    out = {}
    for name, rx in CATEGORIES.items():
        hits = sorted({m.group(0).lower() for m in rx.finditer(text)})
        if hits:
            out[name] = hits
    return out


def scan(runs_dir: Path) -> dict:
    items = []
    for d in sorted(runs_dir.glob("LIVE-search-*")):
        t = json.loads((d / "trace.json").read_text(encoding="utf-8"))
        ev = next((e for e in t["timeline"] if e.get("kind") == "observation" and e.get("tool") == "get_candidate_evidence"),
                  None)
        if ev is None:
            continue
        recs = {r["ref"]: r["text"] for r in ev["result"]["records"]}
        for e in t["timeline"]:
            if e.get("kind") != "tool_call" or e["tool"] not in ("recommend_posting", "skip_posting", "ask_candidate"):
                continue
            for req in e["arguments"].get("requirements", []):
                if req.get("status") != "met" or not req.get("required"):
                    continue
                cats = categories(req["requirement"])
                if not cats:
                    continue
                cited = " ".join(recs.get(r, "") for r in req.get("evidence_refs", []))
                missing = {c: [h for h in hs if c != "years" and not re.search(re.escape(h), cited, re.I)]
                           for c, hs in cats.items()}
                items.append({"run": t.get("workflow_run_id"), "seq": e["seq"], "tool": e["tool"],
                              "posting_id": e["arguments"]["posting_id"], "requirement": req["requirement"],
                              "refs": [r.split(":")[1] for r in req.get("evidence_refs", [])], "categories": cats,
                              "terms_absent_from_cited_records": {c: m for c, m in missing.items() if m},
                              "would_ask_for_explanation": any(missing.values())})
    return {"note": ("Draft check, offline. 'would_ask_for_explanation' means the Scout would be asked once to quote "
                     "and explain the connection; it is not a verdict."),
            "met_required_items_in_categories": len(items),
            "would_ask": sum(i["would_ask_for_explanation"] for i in items), "items": items}


if __name__ == "__main__":
    out = scan(Path(sys.argv[1]))
    print(json.dumps({k: v for k, v in out.items() if k != "items"}, indent=1))
    for i in out["items"]:
        print(("ASK " if i["would_ask_for_explanation"] else "ok  ") + i["posting_id"].split(":")[-1], "|",
              i["requirement"][:90], "|", i["refs"], "|", i["terms_absent_from_cited_records"])
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8",
                                     newline="\n")
