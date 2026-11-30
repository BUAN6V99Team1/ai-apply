"""Operator commands (run on the server; nothing here is reachable from the web app).

    python -m aiapply.admin add-user USERNAME --name "Display Name" [--admin] [--allowance 2.00]
    python -m aiapply.admin set-password USERNAME
    python -m aiapply.admin disable USERNAME | enable USERNAME
    python -m aiapply.admin allowance USERNAME 1.50
    python -m aiapply.admin list
    python -m aiapply.admin paid on|off|status
    python -m aiapply.admin global-allowance 8.00
    python -m aiapply.admin spend
    python -m aiapply.admin migrate-legacy --owner USERNAME

Passwords are read with ``getpass`` (not echoed, not stored in shell history). For scripted setup,
``--password-stdin`` reads one line from standard input. Passwords and hashes are never printed.
The data root is ``$AIAPPLY_DATA_ROOT`` or ``runs/app``.
"""

from __future__ import annotations

import argparse
import getpass
import json
import sys

from aiapply.accounts import AppStore
from aiapply.ledger import Ledger


def _password(args) -> str:
    if args.password_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    p1 = getpass.getpass("New password: ")
    p2 = getpass.getpass("Repeat password: ")
    if p1 != p2:
        raise SystemExit("The passwords do not match; nothing was changed.")
    return p1


def main(argv: list[str] | None = None) -> int:
    from aiapply.envfile import load_local_env
    load_local_env()  # <repo>/.env; variables already in the environment take precedence
    ap = argparse.ArgumentParser(prog="python -m aiapply.admin", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add-user"); a.add_argument("username"); a.add_argument("--name", default="")
    a.add_argument("--admin", action="store_true"); a.add_argument("--allowance", type=float, default=2.00)
    a.add_argument("--password-stdin", action="store_true")
    s = sub.add_parser("set-password"); s.add_argument("username"); s.add_argument("--password-stdin", action="store_true")
    for name in ("disable", "enable"):
        sub.add_parser(name).add_argument("username")
    al = sub.add_parser("allowance"); al.add_argument("username"); al.add_argument("usd", type=float)
    sub.add_parser("list")
    p = sub.add_parser("paid"); p.add_argument("state", choices=["on", "off", "status"])
    g = sub.add_parser("global-allowance"); g.add_argument("usd", type=float)
    sub.add_parser("spend")
    ex = sub.add_parser("authorize-experiment", help="authorize one bounded, isolated experiment journey (the app's "
                                                     "paid switch is not changed)")
    ex.add_argument("--owner", required=True); ex.add_argument("--profile", required=True)
    ex.add_argument("--cap", type=float, required=True); ex.add_argument("--models", required=True)
    ex.add_argument("--purpose", required=True); ex.add_argument("--authorized-by", required=True)
    ex.add_argument("--hours", type=float, default=2.0)
    m = sub.add_parser("migrate-legacy"); m.add_argument("--owner", required=True)
    rf = sub.add_parser("review-flag", help="flag an unresolved mandatory qualification on an assessed job")
    rf.add_argument("--owner", required=True); rf.add_argument("--profile", required=True)
    rf.add_argument("--posting", required=True); rf.add_argument("--requirement", required=True)
    rf.add_argument("--note", required=True); rf.add_argument("--source", default="operator review")
    ca = sub.add_parser("correct-assessment", help="record a job's current requirement status or disposition (the "
                                                   "original assessment is kept)")
    ca.add_argument("--owner", required=True); ca.add_argument("--profile", required=True)
    ca.add_argument("--posting", required=True); ca.add_argument("--note", required=True)
    ca.add_argument("--source", default="operator review")
    ca.add_argument("--requirement")
    ca.add_argument("--status", choices=["met", "not_established", "contradicted", "accepted_by_preference"])
    kind_arg = ca.add_mutually_exclusive_group()
    kind_arg.add_argument("--preferred", action="store_true", help="the requirement is preferred, not required")
    kind_arg.add_argument("--duty", action="store_true",
                          help="the item is a job duty (listed under the posting's duties heading), not a prior "
                               "qualification; it never blocks eligibility")
    ca.add_argument("--refs", default="", help="comma-separated evidence IDs, e.g. job-01,skill-05")
    ca.add_argument("--disposition", choices=["recommended", "needs_answer", "skipped", "held"])
    ca.add_argument("--question", help="with --disposition needs_answer: the one focused question to record")
    rm = sub.add_parser("resolve-memory", help="mark a saved question as settled by the configured search preference")
    rm.add_argument("--owner", required=True); rm.add_argument("--profile", required=True)
    rm.add_argument("--id", required=True); rm.add_argument("--note", required=True)
    rm.add_argument("--status", choices=["resolved_by_preference", "superseded"], default="resolved_by_preference")
    pr = sub.add_parser("prepare", help="PAID: prepare one eligible job once through the account service")
    pr.add_argument("--owner", required=True); pr.add_argument("--profile", required=True)
    pr.add_argument("--posting", required=True)
    pr.add_argument("--max-usd", type=float, default=None, help="optional cap on this attempt's own spend")
    pr.add_argument("--regenerate", default=None, metavar="REASON",
                    help="intentionally prepare a new version although the inputs are unchanged (for example after "
                         "a defect fix); the current package is kept as an earlier version with this reason")
    cs = sub.add_parser("continue-search", help="PAID: continue the profile's latest search once (discovery only)")
    cs.add_argument("--owner", required=True); cs.add_argument("--profile", required=True)
    cs.add_argument("--max-usd", type=float, default=None,
                    help="optional narrower test cap for this run only; omitted: the search's remaining share applies")
    cl = sub.add_parser("close-discovery", help="end a profile's current idle discovery session (no model call; its "
                        "unused allowance is recorded, nothing is charged or transferred)")
    cl.add_argument("--owner", required=True); cl.add_argument("--profile", required=True)
    cl.add_argument("--journey", required=True, help="the journey shown by --show (must still be current)")
    cl.add_argument("--reason", required=True)
    ns = sub.add_parser("new-session", help="PAID: end the current discovery session (if open) and start one new "
                        "session that reuses saved progress, through the same checks as the app")
    ns.add_argument("--owner", required=True); ns.add_argument("--profile", required=True)
    ns.add_argument("--journey", default=None, help="the current journey shown by session-status (required when a "
                    "search exists)")
    ns.add_argument("--reason", default="ended by the operator to start a new session")
    ns.add_argument("--max-usd", type=float, default=None, help="optional narrower cap for the new session")
    ss_ = sub.add_parser("session-status", help="what ending the current discovery session would record (no write)")
    ss_.add_argument("--owner", required=True); ss_.add_argument("--profile", required=True)
    rx = sub.add_parser("revoke-experiment", help="end an experiment authorization now (recorded; spending unchanged)")
    rx.add_argument("--journey", required=True); rx.add_argument("--by", required=True)
    rx.add_argument("--reason", required=True)
    args = ap.parse_args(argv)
    app = AppStore()

    if args.cmd == "add-user":
        acct = app.add_account(args.username, _password(args), args.name or args.username,
                               role="admin" if args.admin else "user", allowance_usd=args.allowance)
        print(f"Created {acct.username} ({acct.role}, allowance ${acct.allowance_usd:.2f}) in {app.root}")
    elif args.cmd == "set-password":
        app.set_password(args.username, _password(args))
        print(f"Password changed for {args.username}; its open sessions were signed out.")
    elif args.cmd in ("disable", "enable"):
        app.update_account(args.username, disabled=args.cmd == "disable")
        print(f"{args.username}: {args.cmd}d")
    elif args.cmd == "allowance":
        acct = app.update_account(args.username, allowance_usd=args.usd)
        print(f"{acct.username}: allowance ${acct.allowance_usd:.2f}")
    elif args.cmd == "list":
        for r in app.list_accounts():
            print(f"{r['username']:<16} {r['role']:<6} ${r['allowance_usd']:.2f} {'DISABLED' if r['disabled'] else ''}")
    elif args.cmd == "paid":
        if args.state != "status":
            app.set_setting("paid_enabled", args.state == "on")
        print(f"Paid execution is {'ON' if app.paid_enabled() else 'OFF'}; application allowance "
              f"${app.global_allowance_usd():.2f}")
    elif args.cmd == "global-allowance":
        if not 0 <= args.usd <= 10:
            raise SystemExit("The application allowance must be between $0 and $10 (project budget).")
        app.set_setting("global_allowance_usd", args.usd)
        print(f"Application allowance ${args.usd:.2f}")
    elif args.cmd == "authorize-experiment":
        acct = app.account_by_username(args.owner)
        if acct is None:
            raise SystemExit(f"No account named {args.owner!r}.")
        models = [m.strip() for m in args.models.split(",") if m.strip()]
        jid = Ledger(app).authorize_experiment(acct.account_id, args.profile, cap_usd=args.cap, models=models,
                                               purpose=args.purpose, authorized_by=args.authorized_by, hours=args.hours)
        a = Ledger(app).experiment(jid)
        print(f"experiment journey {jid}: up to ${args.cap:.2f} on {', '.join(models)} until {a['expires_at']}; "
              f"paid execution for the app stays {'ON' if app.paid_enabled() else 'OFF'}")
    elif args.cmd == "revoke-experiment":
        print(json.dumps(Ledger(app).revoke_experiment(args.journey, revoked_by=args.by, reason=args.reason), indent=1))
    elif args.cmd == "spend":
        print(json.dumps({"application": Ledger(app).total(),
                          "accounts": {r["username"]: Ledger(app).total(r["account_id"]) for r in app.list_accounts()}},
                         indent=2))
    elif args.cmd == "review-flag":
        from aiapply.accountspace import AccountSpace
        acct = app.account_by_username(args.owner)
        if acct is None:
            raise SystemExit(f"No account named {args.owner!r}.")
        fid = AccountSpace(app, acct).add_review_flag(args.profile, args.posting, args.requirement, args.note, args.source)
        print(f"Review flag {fid} recorded for {args.posting} ({args.profile}); the assessment itself is unchanged.")
    elif args.cmd in ("correct-assessment", "resolve-memory"):
        from aiapply.accountspace import AccountSpace
        from aiapply.memory import MemoryStore
        acct = app.account_by_username(args.owner)
        if acct is None:
            raise SystemExit(f"No account named {args.owner!r}.")
        space = AccountSpace(app, acct)
        if args.cmd == "resolve-memory":
            store = MemoryStore(space)
            r = (store.supersede if args.status == "superseded" else store.resolve_by_preference)(args.id, args.profile, args.note)
            print(f"{r['clar_id']}: {r['status']} (question kept; it no longer pauses the job)")
        else:
            pv = space.profile_row(args.profile)["current_version"]
            if args.requirement:
                refs = [f"{pv}:{x.strip()}" for x in args.refs.split(",") if x.strip()]
                cid = space.add_correction(args.profile, args.posting, kind="requirement", requirement=args.requirement,
                                           required=not (args.preferred or args.duty), status=args.status,
                                           evidence_refs=refs, note=args.note, source=args.source,
                                           category="duty" if args.duty else None)
                print(f"correction {cid}: requirement status recorded")
            if args.disposition:
                cid = space.add_correction(args.profile, args.posting, kind="disposition", disposition=args.disposition,
                                           note=args.note, source=args.source)
                print(f"correction {cid}: current disposition {args.disposition}")
                if args.disposition == "needs_answer" and args.question:
                    title = employer = ""
                    for res in sorted((space.runs_root / args.profile).glob("*/results.json")):
                        for row in json.loads(res.read_text(encoding="utf-8"))["results"]:
                            if row["posting_id"] == args.posting:
                                title, employer = row.get("title") or "", row.get("employer") or ""
                    rec, why = MemoryStore(space).record_question(
                        args.profile, args.posting, requirement=args.requirement or args.note, question=args.question,
                        asked_by="review", run_id=None, profile_version=pv, title=title, employer=employer)
                    print(f"question {rec['clar_id']} recorded" if rec else f"question not recorded: {why}")
    elif args.cmd == "prepare":
        from aiapply.live import Workspace
        if args.max_usd is not None and not 0 < args.max_usd <= 0.50:
            raise SystemExit("--max-usd must be in (0, 0.50].")
        token = app.operator_session(args.owner, ttl_s=1800)
        w = Workspace(app, token)
        try:
            row = next((r for r in w.rows(args.profile)["rows"] if r["posting_id"] == args.posting), None)
            if row is None:
                raise SystemExit("That posting is not in the profile's current search.")
            r = w.prepare(args.profile, row["search_dir"], args.posting, max_additional_usd=args.max_usd,
                          regenerate_reason=args.regenerate)
            o = r.get("outcome") or {}
            print(json.dumps({"status": r["status"], "detail": r.get("detail"), "run_id": r.get("run_id"),
                              "out_dir": r.get("out_dir"), "requests": r.get("requests"), "journey_kind": r.get("journey_kind"),
                              "reviews": o.get("reviews"), "preparer_requests": o.get("preparer_requests"),
                              "judge_requests": o.get("judge_requests"), "held_reason": o.get("held_reason"),
                              "unresolved_claims": o.get("unresolved_claims"), "spent": r.get("spent")},
                             indent=1, ensure_ascii=False, default=str))
        finally:
            w.sign_out()
    elif args.cmd == "continue-search":
        from aiapply.live import Workspace
        if args.max_usd is not None and not 0 < args.max_usd <= 0.25:
            raise SystemExit("--max-usd must be in (0, 0.25].")
        token = app.operator_session(args.owner)
        w = Workspace(app, token)
        try:
            r = w.continue_search(args.profile, max_additional_usd=args.max_usd)
            print(json.dumps({k: r.get(k) for k in ("status", "run_id", "stop_reason", "stop_category", "detail",
                                                     "remaining_candidates", "target", "counts", "spent", "mode")},
                             indent=1, ensure_ascii=False, default=str))
        finally:
            w.sign_out()
    elif args.cmd in ("close-discovery", "new-session", "session-status"):
        import uuid
        from aiapply.live import Workspace
        if args.cmd == "new-session" and args.max_usd is not None and not 0 < args.max_usd <= 0.25:
            raise SystemExit("--max-usd must be in (0, 0.25].")
        w = Workspace(app, app.operator_session(args.owner, ttl_s=1800))
        try:
            if args.cmd == "session-status":
                r = w.session_summary(args.profile)
            elif args.cmd == "close-discovery":
                r = w.close_discovery_session(args.profile, request_id=f"admin-{uuid.uuid4().hex}",
                                              expected_journey_id=args.journey, reason=args.reason)
            else:
                if w.latest_search(args.profile) is not None and not args.journey:
                    raise SystemExit("Pass --journey (from session-status) to confirm which session ends.")
                r = w.start_new_session(args.profile, request_id=f"admin-{uuid.uuid4().hex}",
                                        expected_journey_id=args.journey, reason=args.reason, run_cap=args.max_usd)
            print(json.dumps(r, indent=1, ensure_ascii=False, default=str))
        finally:
            w.sign_out()
    elif args.cmd == "migrate-legacy":
        from aiapply.accountspace import AccountSpace
        from aiapply.migrate import migrate_legacy
        acct = app.account_by_username(args.owner)
        if acct is None:
            raise SystemExit(f"No account named {args.owner!r}; create it first with add-user.")
        print(json.dumps(migrate_legacy(AccountSpace(app, acct)), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
