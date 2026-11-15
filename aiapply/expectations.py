"""Evaluation-only access to the expected Scout outcomes in ``evals/``.

Runtime agent code must not import this module. Scoring scripts and tests
use it to compare a saved run against the human-written answer key.
"""

from __future__ import annotations

import json
from pathlib import Path

from aiapply.evidence import REPO_ROOT

DEFAULT_EXPECTATIONS_PATH = REPO_ROOT / "evals" / "expected_outcomes.json"


def load_expectations(path: Path | str = DEFAULT_EXPECTATIONS_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))
