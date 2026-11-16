"""Refuse a second paid run of the same scenario.

Looks for an existing LIVE trace for the scenario both in routine local output
(``runs/``, gitignored) and in tracked evidence (``evidence/``), so a fresh
clone also sees runs that were already paid for and committed.
"""

from __future__ import annotations

from pathlib import Path

from aiapply.evidence import REPO_ROOT


def existing_live_traces(scenario_id: str, extra_dirs: list[Path] | None = None) -> list[Path]:
    roots = [REPO_ROOT / "runs", REPO_ROOT / "evidence", *(extra_dirs or [])]
    found: list[Path] = []
    for root in roots:
        if root.exists():
            found += sorted(root.rglob(f"LIVE-{scenario_id}-*"))
    return found
