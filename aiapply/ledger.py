"""Server-side spending ledger: one reservation/reconciliation path for every model request.

Every paid request (Scout step, Preparer step, nested judge review) goes through
``aiapply.agentcore.call_model``, which calls ``Budget.authorize(estimate)`` before sending. A
``LedgerBudget`` turns that into an atomic reservation in ``app.sqlite3`` (``BEGIN IMMEDIATE``):

* the request's worst-case cost (``estimate_request``: whole input + tools + max_output_tokens) is
  reserved before sending, and only if it fits **all** of these at once:
  - the journey cap ($0.50 for a search plus its first selected package; see below);
  - the phase cap (discovery may use at most $0.25 of a journey, so a package stays fundable);
  - the account allowance (``accounts.allowance_usd``);
  - the application-wide allowance (``settings.global_allowance_usd``);
  - the administrator's paid-execution switch (``settings.paid_enabled``);
* after the response, the reservation is reconciled to the cost computed from ``usage`` (``known``);
* if the request may have been billed but its cost is unknown (timeout, missing usage), the full
  upper bound stays charged (``uncertain``); if it was certainly never sent, it is ``released``;
* a reservation left by a crashed process stays charged at its upper bound (conservative).

**Isolated experiments.** An operator may authorize one bounded experiment (``authorize_experiment``): a journey
of kind ``experiment`` with its own cap, a list of allowed models, a purpose and an expiry. Only reservations on that
journey may proceed while the paid-execution switch is off; every other balance (account, application) still
applies, and app journeys (search, preparation) are never affected. The switch itself is not changed.

Because the check and the insert happen in one immediate transaction, two browser sessions of the same
account (or two accounts near the global cap) can never both spend the same remaining balance.

**Journeys.** "Find jobs" opens a journey with a $0.50 cap covering that search and preparation of
the selected job until one package from it is queued. Preparing a *further* job from the same search
opens a new ``additional_preparation`` journey with its own $0.25 cap; it never recharges or resets the
search, and it still needs account and global balance. A Scout reassessment after the candidate
answers a question is a discovery phase of the search's own journey. Spending rows are never deleted
(deleting an application refunds nothing).

**Closing a discovery session.** An idle search's discovery phase can be closed explicitly (``close_discovery``;
``discovery_closures``), which records its requests, known and uncertain charges, the unused part of its discovery
allowance and the reason. Closing writes no spending row: unused allowance is not spending, so account and
application balances are unchanged, and nothing moves to another journey. It is refused while any reservation of the
journey is unresolved. Afterwards discovery reservations on that journey are refused; its preparation phase (and any
package already prepared from it) is untouched.

SCRIPTED test providers are charged $0 and the ledger records them with ``mode='scripted'``.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from aiapply.scout.budget import RUN_CEILING_USD, Budget, Estimate

JOURNEY_CAP_USD = 0.50
DISCOVERY_SHARE_USD = 0.25
ADDITIONAL_PREPARATION_CAP_USD = 0.25
STALE_RESERVATION_S = 30 * 60

LEDGER_SCHEMA = """
CREATE TABLE IF NOT EXISTS journeys (
  journey_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, profile_id TEXT NOT NULL, kind TEXT NOT NULL,
  cap_usd REAL NOT NULL, search_run_id TEXT, created_at TEXT NOT NULL, note TEXT
);
CREATE TABLE IF NOT EXISTS spend_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT, account_id TEXT NOT NULL, journey_id TEXT NOT NULL, run_id TEXT,
  phase TEXT NOT NULL, mode TEXT NOT NULL, model TEXT, status TEXT NOT NULL, reserved_usd REAL NOT NULL,
  actual_usd REAL, at TEXT NOT NULL, settled_at TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS experiment_authorizations (
  journey_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, models TEXT NOT NULL, cap_usd REAL NOT NULL,
  purpose TEXT NOT NULL, authorized_by TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS discovery_closures (
  journey_id TEXT PRIMARY KEY, account_id TEXT NOT NULL, profile_id TEXT NOT NULL, closed_at TEXT NOT NULL,
  reason TEXT NOT NULL, closed_by TEXT NOT NULL, discovery_requests INTEGER NOT NULL,
  discovery_known_usd REAL NOT NULL, discovery_uncertain_usd REAL NOT NULL, discovery_cap_usd REAL NOT NULL,
  unused_allowance_usd REAL NOT NULL, last_stop TEXT, request_id TEXT
)
"""

def migrate(c) -> None:
    """Columns added after a table first shipped (older databases upgrade in place on open)."""
    cols = {r[1] for r in c.execute("PRAGMA table_info(experiment_authorizations)")}
    for col in ("revoked_at", "revoked_by", "revoke_reason"):
        if col not in cols:
            c.execute(f"ALTER TABLE experiment_authorizations ADD COLUMN {col} TEXT")


# What a row counts against the balances.
_CHARGE = ("CASE status WHEN 'known' THEN actual_usd WHEN 'released' THEN 0 ELSE reserved_usd END")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Ledger:
    def __init__(self, app: Any) -> None:
        self.app = app  # aiapply.accounts.AppStore

    # --- journeys -----------------------------------------------------------------------------------

    def open_journey(self, account_id: str, profile_id: str, kind: str, *, cap_usd: float = JOURNEY_CAP_USD,
                     search_run_id: str | None = None, note: str = "") -> str:
        if not 0 < cap_usd <= RUN_CEILING_USD:
            raise ValueError(f"journey cap must be in (0, {RUN_CEILING_USD}]")
        jid = f"jrn-{uuid.uuid4().hex[:12]}"
        with self.app.conn() as c:
            c.execute("INSERT INTO journeys(journey_id, account_id, profile_id, kind, cap_usd, search_run_id, created_at, "
                      "note) VALUES (?,?,?,?,?,?,?,?)", (jid, account_id, profile_id, kind, cap_usd, search_run_id,
                                                        _now(), note))
        return jid

    def authorize_experiment(self, account_id: str, profile_id: str, *, cap_usd: float, models: list[str],
                             purpose: str, authorized_by: str, hours: float = 2.0) -> str:
        """Open one experiment journey that may spend up to ``cap_usd`` on ``models`` until it expires, even while
        the paid-execution switch is off. Account and application allowances still apply."""
        import json
        from datetime import timedelta
        from aiapply.scout.budget import rates_for
        if not 0 < cap_usd <= RUN_CEILING_USD:
            raise ValueError(f"an experiment cap must be in (0, {RUN_CEILING_USD}]")
        if not 0 < hours <= 6:
            raise ValueError("an experiment authorization lasts at most 6 hours")
        if not models or not purpose.strip():
            raise ValueError("name the allowed models and the purpose")
        for m in models:
            rates_for(m)  # only models with verified pricing
        jid = self.open_journey(account_id, profile_id, "experiment", cap_usd=cap_usd, note=purpose)
        expires = (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")
        with self.app.conn() as c:
            c.execute("INSERT INTO experiment_authorizations(journey_id, account_id, models, cap_usd, purpose, "
                      "authorized_by, created_at, expires_at) VALUES (?,?,?,?,?,?,?,?)",
                      (jid, account_id, json.dumps(sorted(models)), cap_usd, purpose, authorized_by, _now(), expires))
        return jid

    def revoke_experiment(self, journey_id: str, *, revoked_by: str, reason: str) -> dict[str, Any]:
        """End an experiment authorization now (before its expiry). Recorded, never deleted; spending rows are
        unchanged. Refused while any reservation of the journey is unresolved."""
        if not reason.strip():
            raise ValueError("a revocation needs a reason")
        with self.app.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                a = c.execute("SELECT * FROM experiment_authorizations WHERE journey_id=?", (journey_id,)).fetchone()
                if a is None:
                    raise LookupError("no experiment authorization for this journey")
                if c.execute("SELECT COUNT(*) FROM spend_ledger WHERE journey_id=? AND status='reserved'",
                             (journey_id,)).fetchone()[0]:
                    raise RuntimeError("a request of this experiment is still unresolved; revoke after it settles")
                if a["revoked_at"] is None:
                    now = _now()
                    c.execute("UPDATE experiment_authorizations SET revoked_at=?, revoked_by=?, revoke_reason=?, "
                              "expires_at=MIN(expires_at, ?) WHERE journey_id=?",
                              (now, revoked_by, reason.strip(), now, journey_id))
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return self.experiment(journey_id)

    def experiment(self, journey_id: str) -> dict[str, Any] | None:
        with self.app.conn() as c:
            r = c.execute("SELECT * FROM experiment_authorizations WHERE journey_id=?", (journey_id,)).fetchone()
        return dict(r) if r else None

    def attach_search(self, journey_id: str, search_run_id: str) -> None:
        with self.app.conn() as c:
            c.execute("UPDATE journeys SET search_run_id=? WHERE journey_id=?", (search_run_id, journey_id))

    def journey(self, journey_id: str) -> dict[str, Any] | None:
        with self.app.conn() as c:
            r = c.execute("SELECT * FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()
        return dict(r) if r else None

    def latest_search_journey(self, account_id: str, profile_id: str) -> dict[str, Any] | None:
        """The profile's most recently opened discovery session (a ``search`` journey), with or without a search."""
        with self.app.conn() as c:
            r = c.execute("SELECT * FROM journeys WHERE account_id=? AND profile_id=? AND kind='search' "
                          "ORDER BY created_at DESC, rowid DESC LIMIT 1", (account_id, profile_id)).fetchone()
        return dict(r) if r else None

    def search_journey(self, account_id: str, search_run_id: str) -> dict[str, Any] | None:
        with self.app.conn() as c:
            r = c.execute("SELECT * FROM journeys WHERE account_id=? AND search_run_id=? AND kind='search'",
                          (account_id, search_run_id)).fetchone()
        return dict(r) if r else None

    # --- balances ------------------------------------------------------------------------------------

    @staticmethod
    def _sum(c, where: str, args: tuple) -> float:
        return float(c.execute(f"SELECT COALESCE(SUM({_CHARGE}), 0) FROM spend_ledger WHERE {where}", args).fetchone()[0])

    def _balances(self, c, account_id: str, journey_id: str, phase: str, phase_cap: float | None) -> dict[str, Any]:
        j = c.execute("SELECT * FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()
        if j is None or j["account_id"] != account_id:
            raise PermissionError("this spending journey belongs to another account")
        acct = c.execute("SELECT allowance_usd FROM accounts WHERE account_id=?", (account_id,)).fetchone()
        g = c.execute("SELECT value FROM settings WHERE key='global_allowance_usd'").fetchone()
        from aiapply.accounts import DEFAULT_GLOBAL_ALLOWANCE_USD
        import json
        global_cap = float(json.loads(g["value"])) if g else DEFAULT_GLOBAL_ALLOWANCE_USD
        out = {
            "journey": round(j["cap_usd"] - self._sum(c, "journey_id=?", (journey_id,)), 6),
            "account": round((acct["allowance_usd"] if acct else 0) - self._sum(c, "account_id=?", (account_id,)), 6),
            "application": round(global_cap - self._sum(c, "1=1", ()), 6),
        }
        if phase_cap is not None:
            out["phase"] = round(phase_cap - self._sum(c, "journey_id=? AND phase=?", (journey_id, phase)), 6)
        out["available"] = round(max(0.0, min(out.values())), 6)
        out["journey_cap"] = j["cap_usd"]
        if phase == "discovery" and self._closure(c, journey_id) is not None:
            out["discovery_closed"] = True  # the remainder is recorded as unused, not spendable
            out["available"] = 0.0
        return out

    # --- closing a discovery session ---------------------------------------------------------------------

    @staticmethod
    def _closure(c, journey_id: str):
        r = c.execute("SELECT * FROM discovery_closures WHERE journey_id=?", (journey_id,)).fetchone()
        return dict(r) if r else None

    def discovery_closure(self, journey_id: str) -> dict[str, Any] | None:
        with self.app.conn() as c:
            return self._closure(c, journey_id)

    def _discovery_figures(self, c, journey_id: str, phase_cap: float) -> dict[str, Any]:
        r = c.execute("SELECT "
                      "COALESCE(SUM(CASE status WHEN 'known' THEN actual_usd ELSE 0 END),0) k, "
                      "COALESCE(SUM(CASE WHEN status IN ('uncertain','reserved') THEN reserved_usd ELSE 0 END),0) u, "
                      "COALESCE(SUM(CASE WHEN mode='live' AND status!='released' THEN 1 ELSE 0 END),0) sent "
                      "FROM spend_ledger WHERE journey_id=? AND phase='discovery'", (journey_id,)).fetchone()
        j = c.execute("SELECT cap_usd FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()
        journey_left = j["cap_usd"] - self._sum(c, "journey_id=?", (journey_id,))
        phase_left = phase_cap - self._sum(c, "journey_id=? AND phase='discovery'", (journey_id,))
        open_any = c.execute("SELECT COUNT(*) FROM spend_ledger WHERE journey_id=? AND status='reserved'",
                             (journey_id,)).fetchone()[0]
        return {"requests": int(r["sent"]), "known_usd": round(r["k"], 6), "uncertain_usd": round(r["u"], 6),
                "charged_usd": round(r["k"] + r["u"], 6), "discovery_cap_usd": phase_cap,
                "unused_allowance_usd": round(max(0.0, min(phase_left, journey_left)), 6),
                "open_reservations": int(open_any)}

    def discovery_session(self, account_id: str, journey_id: str, phase_cap: float) -> dict[str, Any]:
        """The figures shown before a discovery session is closed (no write)."""
        with self.app.conn() as c:
            j = c.execute("SELECT * FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()
            if j is None or j["account_id"] != account_id:
                raise PermissionError("this spending journey belongs to another account")
            return {"journey_id": journey_id, **self._discovery_figures(c, journey_id, phase_cap),
                    "closed": self._closure(c, journey_id)}

    def close_discovery(self, account_id: str, journey_id: str, *, phase_cap: float, reason: str, closed_by: str,
                        last_stop: str = "", request_id: str | None = None) -> tuple[dict[str, Any] | None, str]:
        """Close an idle search's discovery phase, atomically. Writes one ``discovery_closures`` row and no spending
        row; refused when already closed, when the journey is not a search, or while any reservation is open."""
        if not reason.strip():
            raise ValueError("a closure needs a reason")
        with self.app.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                j = c.execute("SELECT * FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()
                if j is None or j["account_id"] != account_id:
                    raise PermissionError("this spending journey belongs to another account")
                why = ""
                if j["kind"] != "search":
                    why = "only a search's discovery session can be closed"
                elif self._closure(c, journey_id) is not None:
                    why = "this discovery session is already closed"
                f = self._discovery_figures(c, journey_id, phase_cap)
                if not why and f["open_reservations"]:
                    why = (f"{f['open_reservations']} request(s) of this search are still unresolved; a session cannot "
                           "be closed while a request may be in flight")
                if why:
                    c.execute("COMMIT")
                    return None, why
                c.execute("INSERT INTO discovery_closures(journey_id, account_id, profile_id, closed_at, reason, "
                          "closed_by, discovery_requests, discovery_known_usd, discovery_uncertain_usd, "
                          "discovery_cap_usd, unused_allowance_usd, last_stop, request_id) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (journey_id, account_id, j["profile_id"], _now(), reason.strip(), closed_by, f["requests"],
                           f["known_usd"], f["uncertain_usd"], phase_cap, f["unused_allowance_usd"], last_stop or None,
                           request_id))
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return self.discovery_closure(journey_id), ""

    def available(self, account_id: str, journey_id: str, phase: str = "preparation",
                  phase_cap: float | None = None) -> dict[str, Any]:
        with self.app.conn() as c:
            return self._balances(c, account_id, journey_id, phase, phase_cap)

    def preview(self, account_id: str, *, journey_cap: float, phase_cap: float | None = None) -> dict[str, Any]:
        """What a new journey could spend right now (shown before a paid action)."""
        with self.app.conn() as c:
            acct = c.execute("SELECT allowance_usd FROM accounts WHERE account_id=?", (account_id,)).fetchone()
            account = round((acct["allowance_usd"] if acct else 0) - self._sum(c, "account_id=?", (account_id,)), 6)
        application = round(self.app.global_allowance_usd() - self.total()["charged_usd"], 6)
        caps = [journey_cap, account, application] + ([phase_cap] if phase_cap is not None else [])
        return {"journey_cap": journey_cap, "phase_cap": phase_cap, "account": account, "application": application,
                "available": round(max(0.0, min(caps)), 6), "paid_enabled": self.app.paid_enabled()}

    # --- reservation and reconciliation ---------------------------------------------------------

    def reserve(self, account_id: str, journey_id: str, run_id: str | None, phase: str, usd: float, *,
                phase_cap: float | None, model: str | None, mode: str = "live") -> tuple[int | None, str]:
        with self.app.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                if phase == "discovery" and self._closure(c, journey_id) is not None:
                    c.execute("COMMIT")
                    return None, ("this search's discovery session was closed; its unused allowance is recorded and "
                                  "cannot be spent")
                if mode == "live":
                    p = c.execute("SELECT value FROM settings WHERE key='paid_enabled'").fetchone()
                    if p is None or p["value"] != "true":
                        why = self._experiment_refusal(c, account_id, journey_id, model)
                        if why is not None:
                            c.execute("COMMIT")
                            return None, "paid execution is switched off by the administrator" + why
                b = self._balances(c, account_id, journey_id, phase, phase_cap)
                charge = usd if mode == "live" else 0.0
                if charge > b["available"]:
                    limiting = min((k for k in ("phase", "journey", "account", "application") if k in b),
                                   key=lambda k: b[k])
                    c.execute("COMMIT")
                    return None, (f"request needs up to ${charge:.4f}; the {limiting} balance has ${max(b[limiting], 0):.4f} "
                                  "left")
                cur = c.execute("INSERT INTO spend_ledger(account_id, journey_id, run_id, phase, mode, model, status, "
                                "reserved_usd, at) VALUES (?,?,?,?,?,?,?,?,?)",
                                (account_id, journey_id, run_id, phase, mode, model, "reserved", charge, _now()))
                c.execute("COMMIT")
                return cur.lastrowid, ""
            except Exception:
                c.execute("ROLLBACK")
                raise

    @staticmethod
    def _experiment_refusal(c, account_id: str, journey_id: str, model: str | None) -> str | None:
        """None when an unexpired experiment authorization covers this journey and model, else why not ("" when the
        journey is not an experiment at all)."""
        import json
        j = c.execute("SELECT kind FROM journeys WHERE journey_id=?", (journey_id,)).fetchone()
        if j is None or j["kind"] != "experiment":
            return ""
        a = c.execute("SELECT * FROM experiment_authorizations WHERE journey_id=? AND account_id=?",
                      (journey_id, account_id)).fetchone()
        if a is None:
            return " (this experiment has no authorization)"
        if a["revoked_at"] is not None:
            return " (the experiment authorization was revoked)"
        if a["expires_at"] <= _now():
            return " (the experiment authorization has expired)"
        if model not in json.loads(a["models"]):
            return f" (the experiment authorization does not cover model {model!r})"
        return None

    def settle(self, row_id: int, status: str, actual_usd: float | None, reason: str = "") -> None:
        assert status in ("known", "uncertain", "released")
        with self.app.conn() as c:
            c.execute("UPDATE spend_ledger SET status=?, actual_usd=?, settled_at=?, reason=? WHERE id=? AND "
                      "status='reserved'", (status, actual_usd, _now(), reason, row_id))

    # --- reports ---------------------------------------------------------------------------------------

    def total(self, account_id: str | None = None) -> dict[str, Any]:
        where, args = ("account_id=?", (account_id,)) if account_id else ("1=1", ())
        with self.app.conn() as c:
            r = c.execute(f"SELECT COUNT(*) n, COALESCE(SUM({_CHARGE}),0) ch, "
                          "COALESCE(SUM(CASE status WHEN 'known' THEN actual_usd ELSE 0 END),0) k, "
                          "COALESCE(SUM(CASE WHEN status IN ('uncertain','reserved') THEN reserved_usd ELSE 0 END),0) u, "
                          f"COALESCE(SUM(CASE WHEN mode='live' AND status!='released' THEN 1 ELSE 0 END),0) live "
                          f"FROM spend_ledger WHERE {where}", args).fetchone()
        return {"requests": r["n"], "live_requests": r["live"], "charged_usd": round(r["ch"], 6),
                "known_usd": round(r["k"], 6), "uncertain_usd": round(r["u"], 6)}

    def journey_summary(self, journey_id: str) -> dict[str, Any]:
        with self.app.conn() as c:
            rows = [dict(r) for r in c.execute(
                f"SELECT phase, mode, COUNT(*) n, COALESCE(SUM({_CHARGE}),0) ch, "
                "COALESCE(SUM(CASE WHEN status IN ('uncertain','reserved') THEN reserved_usd ELSE 0 END),0) u "
                "FROM spend_ledger WHERE journey_id=? GROUP BY phase, mode", (journey_id,))]
        return {"journey": self.journey(journey_id), "phases": [
            {"phase": r["phase"], "mode": r["mode"], "requests": r["n"], "charged_usd": round(r["ch"], 6),
             "uncertain_usd": round(r["u"], 6)} for r in rows]}

    def stale_reservations(self) -> list[dict[str, Any]]:
        with self.app.conn() as c:
            return [dict(r) for r in c.execute("SELECT * FROM spend_ledger WHERE status='reserved' ORDER BY id")]


@dataclass
class LedgerBudget(Budget):
    """A ``Budget`` whose every authorization is an atomic ledger reservation (see module docstring)."""

    ledger: Any = None
    account_id: str = ""
    journey_id: str = ""
    run_id: str | None = None
    phase: str = "preparation"
    phase_cap: float | None = None
    mode: str = "live"
    model: str | None = None
    refusal: str = ""
    limit_source: str = ""  # which balance sized this run's limit (run_cap, phase, journey, account, application)
    limit_label: str = ""
    _pending: list[int] = field(default_factory=list)

    def authorize(self, estimate: Estimate) -> bool:
        if not super().authorize(estimate):
            self.refusal = (f"request needs up to ${estimate.usd_upper:.4f}; {self.limit_label or 'this run' + chr(39) + 's limit'} "
                            f"has ${self.remaining_usd:.4f} left")
            return False
        row, why = self.ledger.reserve(self.account_id, self.journey_id, self.run_id, self.phase, estimate.usd_upper,
                                       phase_cap=self.phase_cap, model=self.model, mode=self.mode)
        if row is None:
            self.refusal = why
            return False
        self._pending.append(row)
        return True

    def record_usage(self, model: str, usage, estimate: Estimate) -> float:
        cost = super().record_usage(model, usage, estimate)
        if self.mode != "live":
            cost_charged = 0.0
        else:
            cost_charged = cost
        if self._pending:
            self.ledger.settle(self._pending.pop(0), "known", cost_charged)
        return cost

    def record_uncertain(self, estimate: Estimate, reason: str) -> None:
        super().record_uncertain(estimate, reason)
        if self._pending:
            self.ledger.settle(self._pending.pop(0), "uncertain", estimate.usd_upper if self.mode == "live" else 0.0,
                               reason)

    def release(self, estimate: Estimate, reason: str) -> None:
        if self._pending:
            self.ledger.settle(self._pending.pop(0), "released", 0.0, reason)


LIMIT_LABELS = {
    "run_cap": "this run's own test cap (${cap:.2f} additional)",
    "phase": "the search's discovery share (${cap:.2f} per search)",
    "journey": "the search-plus-one-package allowance (${cap:.2f})",
    "account": "your account allowance",
    "application": "the application-wide allowance",
}


def make_budget(ledger: Ledger, *, account_id: str, journey_id: str, run_id: str | None, phase: str,
                phase_cap: float | None, mode: str, model: str, run_cap: float | None = None) -> LedgerBudget | None:
    """A budget for one phase, sized to what is available now (None if nothing is). ``run_cap`` is an optional
    narrower cap for this run only (a smoke test); it never widens any ledger balance."""
    b = ledger.available(account_id, journey_id, phase, phase_cap)
    if b.get("discovery_closed"):
        return None
    caps = {k: b[k] for k in ("phase", "journey", "account", "application") if k in b}
    if mode != "live":
        caps = {"journey": b["journey"]}
    if run_cap is not None:
        caps["run_cap"] = run_cap
    source = min(caps, key=lambda k: caps[k])
    limit = min(caps[source], RUN_CEILING_USD)
    if limit <= 0:
        return None
    cap_value = {"run_cap": run_cap, "phase": phase_cap, "journey": b.get("journey_cap")}.get(source) or 0
    return LedgerBudget(limit_usd=limit, ledger=ledger, account_id=account_id, journey_id=journey_id, run_id=run_id,
                        phase=phase, phase_cap=phase_cap, mode=mode, model=model, limit_source=source,
                        limit_label=LIMIT_LABELS[source].format(cap=cap_value))
