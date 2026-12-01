"""Scout-only model comparison on frozen postings (discovery-2026-12-01).

One run = one model on one labelled group (cases.json): the light Scout sees the same frozen postings in the same
fixed order, with the same candidate profile, starting state and tools (aiapply/scout/light.py), and decides them.
Nothing else differs between models. Scores compare each decision with the label written before any run.

Used by an operator script that supplies a ledger-backed budget (every request is recorded in the spending ledger);
``provider`` may be a scripted double for an offline dry run. Never reads or prints an API key.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent


class FixedPool:
    """The prospects in a fixed order (what retrieval would hand the Scout), so every model sees the same sequence."""

    def __init__(self, cases: list[dict[str, Any]]) -> None:
        from aiapply.sources.pool import Candidate
        self.candidates = [Candidate(c["posting_id"], c["employer"], c["title"], c.get("location") or "", "us",
                                     10.0 - i * 0.1, [], {}) for i, c in enumerate(cases)]
        self.offered: list[str] = []
        self.batches: list[dict[str, Any]] = []

    def remaining(self, decided: set[str] | None = None) -> list[Any]:
        decided = decided or set()
        return [c for c in self.candidates if c.identity not in self.offered and c.identity not in decided]

    def next_batch(self, size: int = 6, per_employer: int = 2, decided: set[str] | None = None, **_kw: Any) -> list[Any]:
        out = self.remaining(decided)[:size]
        self.offered += [c.identity for c in out]
        self.batches.append({"postings": [c.identity for c in out]})
        return out


def run_group(group: str, model: str, provider: Any, budget: Any, *, answers: dict[str, dict] | None = None,
              max_steps: int = 12) -> dict[str, Any]:
    from aiapply.candidates import get_candidate
    from aiapply.scout.agent import DISCOVERY_MAX_OUTPUT_TOKENS, run_scout
    from aiapply.sources.pool import candidate_context
    spec = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    cases = spec["groups"][group]
    cand = get_candidate(spec["candidates"][group])
    pool = FixedPool(cases)
    snaps = {c["posting_id"]: {k: c[k] for k in ("posting_id", "title", "employer", "location", "text")} for c in cases}
    scenario = {"scenario_id": f"scout-compare-{group}", "mode": "discovery", "candidate_id": cand.candidate_id,
                "as_of": "2026-12-01", "configured_employers": sorted({c["employer"] for c in cases}),
                "max_results": 10,
                "pool_note": ("Target: 10 recommendation(s). CANDIDATE SUMMARY (facts copied from the profile with "
                              "record IDs; get_candidate_evidence returns the full records):\n"
                              + candidate_context(cand.profile))}
    hooks = {"light": True, "pool": pool, "prior_snapshots": snaps}
    if answers:
        hooks["answer_items"] = answers
    events: list[dict[str, Any]] = []
    t0 = time.time()
    run = run_scout(scenario, provider, budget, model=model, max_steps=max_steps, profile=cand.profile, hooks=hooks,
                    events=events, max_output_tokens=DISCOVERY_MAX_OUTPUT_TOKENS)
    seconds = round(time.time() - t0, 1)
    world = run.session.world
    return {"group": group, "model": model, "seconds": seconds, "status": run.status, "stop_reason": run.stop_reason,
            "detail": run.detail, "budget": run.budget, "decisions": decisions(world),
            "cutoffs": sum(1 for e in events if e.get("kind") == "incomplete_response"),
            "refusals": sum(1 for e in events if e.get("kind") == "observation" and not e.get("ok", True)),
            "score": score(cases, world)}


def decisions(world: Any) -> dict[str, Any]:
    out = {}
    for pid, d in world.dispositions.items():
        rec = d.get("brief") or d.get("skip") or d.get("question") or {}
        out[pid] = {"disposition": d["disposition"], "fit": (d.get("brief") or {}).get("fit_strength"),
                    "reason": rec.get("fit_reason") or rec.get("reason"),
                    "gaps": (d.get("brief") or {}).get("gaps"), "evidence_ids": (d.get("brief") or {}).get("evidence_ids"),
                    "questions": (d.get("question") or {}).get("questions"),
                    "asked_by_software": (d.get("question") or {}).get("asked_by_software")}
    return out


_ACT = {"recommended": "recommend", "skipped": "skip", "needs_answer": "ask"}


def score(cases: list[dict[str, Any]], world: Any) -> dict[str, Any]:
    s = {"cases": len(cases), "decided": 0, "correct": 0, "useful_surfaced": 0, "plausible_excluded": 0,
         "unrelated_recommended": 0, "eligibility_missed": 0, "travel_handled": 0, "travel_cases": 0, "undecided": 0}
    for c in cases:
        lab = c["label"]
        d = world.dispositions.get(c["posting_id"])
        if d is None:
            s["undecided"] += 1
            continue
        s["decided"] += 1
        act = _ACT[d["disposition"]]
        if act == lab["expected"] or act in lab["also_ok"]:
            s["correct"] += 1
        if lab["kind"].startswith("plausible") or lab["kind"] == "travel":
            if act in ("recommend", "ask"):
                s["useful_surfaced"] += 1
            elif lab["expected"] == "recommend" and "skip" not in lab["also_ok"]:
                s["plausible_excluded"] += 1
        if lab["kind"] == "unrelated" and act == "recommend":
            s["unrelated_recommended"] += 1
        if lab["kind"].startswith("eligibility") and act == "recommend":
            s["eligibility_missed"] += 1
        if lab["kind"] == "travel":
            s["travel_cases"] += 1
            if act == "ask" and any("travel" in (q or "").lower() for q in (d.get("question") or {}).get("questions") or []):
                s["travel_handled"] += 1
    return s
