"""Saved job postings: the runtime input the Scout will read.

Each posting is ``data/jobs/<posting_id>.md``. The file has a small
frontmatter header and the posting text as its body. This module reads only
that directory. Expected outcomes live in ``evals/`` and are loaded only by
``aiapply.expectations``, so an agent that loads postings cannot see the
answer key through this path.

The frontmatter keys are a closed set. A label-like key such as
``expected_action`` fails to load instead of slipping into runtime input.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aiapply.evidence import REPO_ROOT, split_frontmatter

DEFAULT_JOBS_DIR = REPO_ROOT / "data" / "jobs"

RUNTIME_FIELDS = (
    "posting_id",
    "title",
    "employer",
    "location",
    "employment_type",
    "posted_date",
    "source",
)


class PostingFormatError(ValueError):
    """A posting file is malformed or carries non-runtime fields."""


@dataclass(frozen=True)
class Posting:
    posting_id: str
    title: str
    employer: str
    location: str
    employment_type: str
    posted_date: str
    source: str
    text: str


def parse_posting(raw: str, expected_id: str | None = None) -> Posting:
    raw = raw.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    meta, body = split_frontmatter(raw)
    if not meta:
        raise PostingFormatError("posting has no frontmatter header")
    extra = set(meta) - set(RUNTIME_FIELDS)
    missing = set(RUNTIME_FIELDS) - set(meta)
    if extra:
        raise PostingFormatError(f"non-runtime frontmatter keys: {sorted(extra)}")
    if missing:
        raise PostingFormatError(f"missing frontmatter keys: {sorted(missing)}")
    if expected_id is not None and meta["posting_id"] != expected_id:
        raise PostingFormatError(f"posting_id {meta['posting_id']!r} does not match file name {expected_id!r}")
    text = body.strip()
    if not text:
        raise PostingFormatError("posting body is empty")
    return Posting(**{key: meta[key] for key in RUNTIME_FIELDS}, text=text)


def load_posting(posting_id: str, jobs_dir: Path | str = DEFAULT_JOBS_DIR) -> Posting:
    path = Path(jobs_dir) / f"{posting_id}.md"
    return parse_posting(path.read_text(encoding="utf-8-sig"), expected_id=posting_id)


def list_posting_ids(jobs_dir: Path | str = DEFAULT_JOBS_DIR) -> list[str]:
    return sorted(p.stem for p in Path(jobs_dir).glob("*.md"))


def load_all_postings(jobs_dir: Path | str = DEFAULT_JOBS_DIR) -> list[Posting]:
    return [load_posting(pid, jobs_dir) for pid in list_posting_ids(jobs_dir)]
