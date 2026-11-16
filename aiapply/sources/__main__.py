"""Read-only job-board smoke test (no model call, no account, no application).

    python -m aiapply.sources smoke --employer Flexport --employer Loadsmart --keywords "operations analyst"

For each employer: one GET for the board listing, then the release-time availability check
(at most two GETs) on one posting (the first whose title contains any keyword, else the first
listed). Writes a JSON report to runs/sources/ (gitignored) and prints a summary.
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from aiapply.evidence import REPO_ROOT
from aiapply.sources.availability import check_availability
from aiapply.sources.registry import build_registry


def smoke(employers: list[str], keywords: str) -> dict:
    reg = build_registry(employers, allow_network=True)
    words = [w.casefold() for w in keywords.split()]
    report = {"kind": "LIVE read-only source smoke test (no model call)",
              "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "keywords": keywords, "boards": []}
    for name in employers:
        fetch = reg.search(name)
        row = {"employer": name, "provider": fetch.provider, "board": fetch.board, "listing_request": fetch.request,
               "ok": fetch.ok, "error": fetch.error, "postings_observed": len(fetch.postings)}
        if fetch.ok and fetch.postings:
            pick = next((p for p in fetch.postings if any(w in p.title.casefold() for w in words)), fetch.postings[0])
            row["checked_posting"] = {k: v for k, v in pick.source_block().items()}
            row["checked_posting"]["title"] = pick.title
            row["checked_posting"]["location"] = pick.location
            row["availability"] = check_availability(reg.client_for(name), pick)
        report["boards"].append(row)
    return report


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m aiapply.sources")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sm = sub.add_parser("smoke")
    sm.add_argument("--employer", action="append", required=True)
    sm.add_argument("--keywords", default="")
    sm.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)
    report = smoke(args.employer, args.keywords)
    out = args.out or REPO_ROOT / "runs" / "sources" / f"LIVE-smoke-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    for b in report["boards"]:
        line = f"{b['employer']} [{b['provider']}:{b['board']}] ok={b['ok']} postings={b['postings_observed']}"
        if b.get("error"):
            line += f" error={b['error']}"
        print(line)
        if "availability" in b:
            a, p = b["availability"], b["checked_posting"]
            print(f"   posting {p['identity']} '{p['title']}' -> {a['result'].upper()} at {a['checked_at']}")
            print(f"   application link: {p['application_url']}")
            print(f"   reason: {a['reason']}")
    rel = out.relative_to(REPO_ROOT) if out.is_relative_to(REPO_ROOT) else out
    print(f"report: {rel}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
