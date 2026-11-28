"""Assigned accounts, server-side sessions, and application settings (one SQLite file per deployment).

Design for a small class deployment (no public registration):

* Accounts are created by the operator with ``python -m aiapply.admin add-user`` (the password is read
  with ``getpass`` or from stdin, never from a command-line argument). Passwords are hashed with
  ``argon2-cffi`` 25.1.0 ``PasswordHasher()``: Argon2id with the library's defaults, which follow
  RFC 9106's second recommended profile (``RFC_9106_LOW_MEMORY``: time_cost=3, 64 MiB, parallelism=4).
  ``check_needs_rehash`` runs after every successful sign-in. Docs read 2026-11-26:
  https://argon2-cffi.readthedocs.io/en/stable/api.html
* A successful sign-in creates a random 256-bit session token. Only its SHA-256 is stored. The token
  lives in the Streamlit server-side session state (it is never put in a URL or cookie), so there is
  no signing secret to manage. Every protected operation calls ``AppStore.authorize(token)``, which
  checks the session row (not revoked, not expired) and the account (not disabled) in the database.
  Signing out revokes the row, so a copied session object stops working at once.
* Repeated failures for a username are throttled (``MAX_FAILURES`` per ``FAILURE_WINDOW_S``). Errors
  never say whether the username exists.

Settings (``settings`` table): ``paid_enabled`` (the administrator's switch for paid execution) and
``global_allowance_usd`` (application-wide spending cap). Spending itself lives in ``aiapply/ledger.py``.

The database is ``<data root>/app.sqlite3``. The data root is ``$AIAPPLY_DATA_ROOT`` or
``runs/app`` (gitignored). Never commit it: it holds password hashes.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiapply.evidence import REPO_ROOT

SESSION_TTL_S = 12 * 3600
MAX_FAILURES = 5
FAILURE_WINDOW_S = 15 * 60
DEFAULT_ACCOUNT_ALLOWANCE_USD = 2.00
DEFAULT_GLOBAL_ALLOWANCE_USD = 8.00
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,31}$")
MIN_PASSWORD_LEN = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS accounts (
  account_id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', allowance_usd REAL NOT NULL,
  disabled INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL, password_changed_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  token_sha256 TEXT PRIMARY KEY, account_id TEXT NOT NULL, created_at REAL NOT NULL, expires_at REAL NOT NULL,
  revoked_at REAL
);
CREATE TABLE IF NOT EXISTS login_failures (id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)
"""


class AuthError(PermissionError):
    """Not signed in, session expired or revoked, or the account is disabled."""


def data_root() -> Path:
    return Path(os.environ.get("AIAPPLY_DATA_ROOT") or (REPO_ROOT / "runs" / "app"))


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _hasher():
    from argon2 import PasswordHasher
    return PasswordHasher()  # RFC_9106_LOW_MEMORY defaults (argon2-cffi >= 21.2.0)


@dataclass(frozen=True)
class Account:
    account_id: str
    username: str
    display_name: str
    role: str
    allowance_usd: float

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


class AppStore:
    def __init__(self, root: Path | str | None = None, clock: Any = None) -> None:
        self.root = Path(root) if root is not None else data_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = str(self.root / "app.sqlite3")
        self.clock = clock or time.time
        self._lock = threading.Lock()
        with self.conn() as c:
            for stmt in [s for s in SCHEMA.split(";") if s.strip()]:
                c.execute(stmt)
            from aiapply.ledger import LEDGER_SCHEMA, migrate
            for stmt in [s for s in LEDGER_SCHEMA.split(";") if s.strip()]:
                c.execute(stmt)
            migrate(c)

    def conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.row_factory = sqlite3.Row
        return _Closing(c)

    # --- accounts ----------------------------------------------------------------------------------

    def add_account(self, username: str, password: str, display_name: str, *, role: str = "user",
                    allowance_usd: float = DEFAULT_ACCOUNT_ALLOWANCE_USD) -> Account:
        username = username.strip().lower()
        if not USERNAME_RE.match(username):
            raise ValueError("username: 2-32 characters, lowercase letters, digits, '.', '_' or '-'")
        if len(password) < MIN_PASSWORD_LEN:
            raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")
        if role not in ("user", "admin"):
            raise ValueError("role must be 'user' or 'admin'")
        if not 0 <= allowance_usd <= 10:
            raise ValueError("account allowance must be between $0 and $10")
        account_id = f"acct-{uuid.uuid4().hex[:12]}"
        with self.conn() as c:
            try:
                c.execute("INSERT INTO accounts(account_id, username, display_name, password_hash, role, allowance_usd, "
                          "created_at, password_changed_at) VALUES (?,?,?,?,?,?,?,?)",
                          (account_id, username, display_name.strip() or username, _hasher().hash(password), role,
                           allowance_usd, _now_iso(), _now_iso()))
            except sqlite3.IntegrityError:
                raise ValueError(f"an account named {username!r} already exists") from None
        return self.account(account_id)

    def set_password(self, username: str, password: str) -> None:
        if len(password) < MIN_PASSWORD_LEN:
            raise ValueError(f"password must be at least {MIN_PASSWORD_LEN} characters")
        with self.conn() as c:
            row = c.execute("SELECT account_id FROM accounts WHERE username=?", (username.strip().lower(),)).fetchone()
            if row is None:
                raise ValueError(f"no account named {username!r}")
            c.execute("UPDATE accounts SET password_hash=?, password_changed_at=? WHERE account_id=?",
                      (_hasher().hash(password), _now_iso(), row["account_id"]))
            c.execute("UPDATE sessions SET revoked_at=? WHERE account_id=? AND revoked_at IS NULL",
                      (self.clock(), row["account_id"]))

    def update_account(self, username: str, *, disabled: bool | None = None, allowance_usd: float | None = None,
                       role: str | None = None) -> Account:
        with self.conn() as c:
            row = c.execute("SELECT account_id FROM accounts WHERE username=?", (username.strip().lower(),)).fetchone()
            if row is None:
                raise ValueError(f"no account named {username!r}")
            if disabled is not None:
                c.execute("UPDATE accounts SET disabled=? WHERE account_id=?", (int(disabled), row["account_id"]))
                if disabled:
                    c.execute("UPDATE sessions SET revoked_at=? WHERE account_id=? AND revoked_at IS NULL",
                              (self.clock(), row["account_id"]))
            if allowance_usd is not None:
                if not 0 <= allowance_usd <= 10:
                    raise ValueError("account allowance must be between $0 and $10")
                c.execute("UPDATE accounts SET allowance_usd=? WHERE account_id=?", (allowance_usd, row["account_id"]))
            if role is not None:
                c.execute("UPDATE accounts SET role=? WHERE account_id=?", (role, row["account_id"]))
        return self.account(row["account_id"])

    def account(self, account_id: str) -> Account:
        with self.conn() as c:
            r = c.execute("SELECT * FROM accounts WHERE account_id=?", (account_id,)).fetchone()
        if r is None:
            raise AuthError("unknown account")
        return Account(r["account_id"], r["username"], r["display_name"], r["role"], r["allowance_usd"])

    def account_by_username(self, username: str) -> Account | None:
        with self.conn() as c:
            r = c.execute("SELECT account_id FROM accounts WHERE username=?", (username.strip().lower(),)).fetchone()
        return self.account(r["account_id"]) if r else None

    def list_accounts(self) -> list[dict[str, Any]]:
        with self.conn() as c:
            return [{k: r[k] for k in ("account_id", "username", "display_name", "role", "allowance_usd", "disabled",
                                       "created_at")} for r in c.execute("SELECT * FROM accounts ORDER BY created_at")]

    # --- sign-in, sessions -------------------------------------------------------------------------

    def sign_in(self, username: str, password: str) -> tuple[str | None, str]:
        """Returns (token, "") on success, or (None, a message that does not reveal whether the user exists)."""
        from argon2.exceptions import InvalidHashError, VerificationError
        username = (username or "").strip().lower()
        t = self.clock()
        generic = "Sign-in failed. Check the username and password you were assigned."
        with self.conn() as c:
            c.execute("DELETE FROM login_failures WHERE at < ?", (t - FAILURE_WINDOW_S,))
            fails = c.execute("SELECT COUNT(*) FROM login_failures WHERE username=?", (username,)).fetchone()[0]
            if fails >= MAX_FAILURES:
                return None, "Too many failed attempts. Wait 15 minutes and try again."
            row = c.execute("SELECT * FROM accounts WHERE username=?", (username,)).fetchone()
        ok = False
        if row is not None:
            try:
                ok = _hasher().verify(row["password_hash"], password or "")
            except (VerificationError, InvalidHashError):
                ok = False
        else:
            try:  # spend comparable time for unknown usernames
                _hasher().verify(_DUMMY_HASH(), password or "")
            except Exception:
                pass
        if not ok or row["disabled"]:
            with self.conn() as c:
                c.execute("INSERT INTO login_failures(username, at) VALUES (?,?)", (username, t))
            return None, generic
        ph = _hasher()
        if ph.check_needs_rehash(row["password_hash"]):
            with self.conn() as c:
                c.execute("UPDATE accounts SET password_hash=? WHERE account_id=?", (ph.hash(password), row["account_id"]))
        token = secrets.token_urlsafe(32)
        with self.conn() as c:
            c.execute("DELETE FROM login_failures WHERE username=?", (username,))
            c.execute("INSERT INTO sessions(token_sha256, account_id, created_at, expires_at) VALUES (?,?,?,?)",
                      (_sha(token), row["account_id"], t, t + SESSION_TTL_S))
        return token, ""

    def authorize(self, token: str | None) -> Account:
        """Server-side check before every protected operation."""
        if not token:
            raise AuthError("not signed in")
        with self.conn() as c:
            s = c.execute("SELECT * FROM sessions WHERE token_sha256=?", (_sha(token),)).fetchone()
            if s is None or s["revoked_at"] is not None or s["expires_at"] <= self.clock():
                raise AuthError("your session ended; sign in again")
            a = c.execute("SELECT disabled FROM accounts WHERE account_id=?", (s["account_id"],)).fetchone()
            if a is None or a["disabled"]:
                raise AuthError("this account is disabled")
        return self.account(s["account_id"])

    def operator_session(self, username: str, ttl_s: float = 900) -> str:
        """A short-lived session for an operator command run on the server (``python -m aiapply.admin``). Not reachable
        from the web app; the caller revokes it with ``sign_out`` when done."""
        acct = self.account_by_username(username)
        if acct is None:
            raise ValueError(f"no account named {username!r}")
        token, t = secrets.token_urlsafe(32), self.clock()
        with self.conn() as c:
            c.execute("INSERT INTO sessions(token_sha256, account_id, created_at, expires_at) VALUES (?,?,?,?)",
                      (_sha(token), acct.account_id, t, t + ttl_s))
        return token

    def sign_out(self, token: str | None) -> None:
        if token:
            with self.conn() as c:
                c.execute("UPDATE sessions SET revoked_at=? WHERE token_sha256=? AND revoked_at IS NULL",
                          (self.clock(), _sha(token)))

    # --- settings ----------------------------------------------------------------------------------

    def setting(self, key: str, default: Any) -> Any:
        with self.conn() as c:
            r = c.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO settings(key, value, updated_at) VALUES (?,?,?)",
                      (key, json.dumps(value), _now_iso()))

    def paid_enabled(self) -> bool:
        return bool(self.setting("paid_enabled", False))

    def global_allowance_usd(self) -> float:
        return float(self.setting("global_allowance_usd", DEFAULT_GLOBAL_ALLOWANCE_USD))

    def meta(self, key: str) -> Any:
        with self.conn() as c:
            r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r["value"]) if r else None

    def set_meta(self, key: str, value: Any) -> None:
        with self.conn() as c:
            c.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?,?)", (key, json.dumps(value)))


class _Closing:
    """sqlite3 connection as a context manager that closes (the stdlib one only ends a transaction)."""

    def __init__(self, c: sqlite3.Connection) -> None:
        self.c = c

    def __enter__(self) -> sqlite3.Connection:
        return self.c

    def __exit__(self, *exc) -> bool:
        self.c.close()
        return False


_dummy: list[str] = []


def _DUMMY_HASH() -> str:  # noqa: N802
    if not _dummy:
        _dummy.append(_hasher().hash(secrets.token_hex(16)))
    return _dummy[0]
