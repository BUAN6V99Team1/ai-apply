"""Local configuration from ``<repo root>/.env`` (python-dotenv), loaded at the app's and CLIs' startup.

* ``override=False``: a variable already present in the process environment (for example, set by a host
  or typed in a terminal) always wins over the file.
* The path is resolved from this file's location, never from the current working directory.
* ``.env`` is ignored by Git; ``.env.example`` holds placeholders only. Nothing here prints a value.
* ``AIAPPLY_NO_DOTENV=1`` skips loading (the offline tests set it, so a local key never reaches them).
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"


def load_local_env(path: Path | None = None) -> bool:
    """Load the project's .env if it exists. Returns True if a file was read."""
    if os.environ.get("AIAPPLY_NO_DOTENV") == "1":
        return False
    from dotenv import load_dotenv
    p = Path(path) if path is not None else ENV_PATH
    if not p.is_file():
        return False
    load_dotenv(p, override=False)
    return True
