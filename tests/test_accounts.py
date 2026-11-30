"""Accounts, sessions, account isolation, profiles, legacy migration, and the spending ledger (offline)."""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from aiapply.accounts import AppStore, AuthError, MAX_FAILURES
from aiapply.accountspace import AccountSpace, resolve_artifact
from aiapply.evidence import REPO_ROOT
from aiapply.history import HistoryStore
from aiapply.ledger import Ledger, LedgerBudget, make_budget
from aiapply.scout.budget import Estimate

DANA = (REPO_ROOT / "data" / "candidate" / "synthetic_candidate.md").read_text(encoding="utf-8")
PW = "correct horse battery"


class Clock:
    def __init__(self, t: float = 1_800_000_000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def new_app(test: unittest.TestCase, clock=None) -> AppStore:
    d = Path(tempfile.mkdtemp(prefix="aiapply-acct-"))
    test.addCleanup(shutil.rmtree, d, True)
    return AppStore(d, clock=clock)


class TestAuthentication(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.app = new_app(self, self.clock)
        self.app.add_account("prof", PW, "Professor")

    def test_password_is_hashed_with_argon2id_and_never_stored_plainly(self):
        with self.app.conn() as c:
            h = c.execute("SELECT password_hash FROM accounts").fetchone()[0]
        self.assertTrue(h.startswith("$argon2id$"))
        self.assertNotIn(PW, Path(self.app.path).read_bytes().decode("latin-1"))

    def test_sign_in_authorize_and_sign_out(self):
        token, msg = self.app.sign_in("PROF ", PW)  # username is case-insensitive, surrounding spaces ignored
        self.assertTrue(token, msg)
        self.assertEqual(self.app.authorize(token).username, "prof")
        self.app.sign_out(token)
        with self.assertRaises(AuthError):
            self.app.authorize(token)

    def test_wrong_password_and_unknown_user_get_the_same_message(self):
        _, a = self.app.sign_in("prof", "wrong password!")
        _, b = self.app.sign_in("nobody", "wrong password!")
        self.assertEqual(a, b)

    def test_repeated_failures_are_throttled(self):
        for _ in range(MAX_FAILURES):
            self.app.sign_in("prof", "nope nope nope")
        token, msg = self.app.sign_in("prof", PW)
        self.assertIsNone(token)
        self.assertIn("Too many", msg)
        self.clock.t += 16 * 60
        self.assertTrue(self.app.sign_in("prof", PW)[0])

    def test_session_expiry_disable_and_password_change_end_access(self):
        token, _ = self.app.sign_in("prof", PW)
        self.clock.t += 13 * 3600
        with self.assertRaises(AuthError):
            self.app.authorize(token)
        token, _ = self.app.sign_in("prof", PW)
        self.app.set_password("prof", "another long password")
        with self.assertRaises(AuthError):
            self.app.authorize(token)
        token, _ = self.app.sign_in("prof", "another long password")
        self.app.update_account("prof", disabled=True)
        with self.assertRaises(AuthError):
            self.app.authorize(token)
        self.assertIsNone(self.app.sign_in("prof", "another long password")[0])

    def test_no_token_is_refused(self):
        for t in (None, "", "forged-token"):
            with self.assertRaises(AuthError):
                self.app.authorize(t)


class TestIsolationAndProfiles(unittest.TestCase):
    def setUp(self):
        self.app = new_app(self)
        self.a = AccountSpace(self.app, self.app.add_account("alice", PW, "Alice"))
        self.b = AccountSpace(self.app, self.app.add_account("bob", PW, "Bob"))

    def test_same_synthetic_profile_has_separate_workspaces(self):
        sa, sb = self.a.store("dana-whitcombe"), self.b.store("dana-whitcombe")
        sa.set_state("jp-2026-0388", "rejected", "alice skipped it", "r1")
        self.assertIsNone(sb.job("jp-2026-0388"))
        self.assertNotEqual(self.a.root, self.b.root)
        self.assertEqual({p["profile_id"] for p in self.a.profiles()}, {p["profile_id"] for p in self.b.profiles()})

    def test_one_account_cannot_open_another_accounts_profile_or_files(self):
        pid = self.a.create_profile("My profile", DANA.replace("Dana Whitcombe", "Ana Example"), "me.md")
        with self.assertRaises(PermissionError):
            self.b.candidate(pid)
        with self.assertRaises(PermissionError):
            self.b.store(pid)
        f = self.a.root / "runs" / "x.pdf"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"%PDF")
        self.assertEqual(resolve_artifact(self.a, f), f.resolve())
        with self.assertRaises(PermissionError):
            resolve_artifact(self.b, f)
        with self.assertRaises(PermissionError):
            resolve_artifact(self.a, self.a.root / ".." / ".." / "app.sqlite3")

    def test_profile_names_are_unique_ignoring_case_and_whitespace(self):
        self.a.create_profile("Ana  Example", DANA, "a.md")
        for clash in ("ana example", "  ANA EXAMPLE ", "Dana Whitcombe"):
            self.assertIsNotNone(self.a.name_available(clash), clash)
            with self.assertRaises(ValueError):
                self.a.create_profile(clash, DANA + "\n", "b.md")
        self.assertIsNone(self.b.name_available("Ana Example"))  # another account may use it

    def test_identical_upload_is_detected_regardless_of_file_name(self):
        text = DANA.replace("Dana Whitcombe", "Ana Example")
        pid = self.a.create_profile("Ana", text, "first.md")
        chk = self.a.check_upload("completely-different-name.txt", text.encode("utf-8"))
        self.assertEqual((chk.status, chk.profile_id), ("identical", pid))
        chk = self.a.check_upload("dana.md", DANA.encode("utf-8"))  # same content as the synthetic profile
        self.assertEqual((chk.status, chk.profile_id), ("identical", "dana-whitcombe"))

    def test_edited_upload_updates_with_versions_kept_and_rename_keeps_id(self):
        text = DANA.replace("Dana Whitcombe", "Ana Example")
        pid = self.a.create_profile("Ana", text, "a.md")
        v1 = self.a.profile_row(pid)["current_version"]
        edited = text.replace("Power BI", "Power BI and Tableau", 1)
        chk = self.a.check_upload("a.md", edited.encode("utf-8"))
        self.assertEqual(chk.status, "new")
        res = self.a.update_profile(pid, edited, "a.md")
        self.assertEqual(res["old_version"], v1)
        self.assertNotEqual(res["new_version"], v1)
        self.assertEqual([v["version"] for v in self.a.versions(pid)], [v1, res["new_version"]])
        self.assertEqual(self.a.candidate(pid, v1).profile.version, v1)  # old inputs reload exactly
        self.a.store(pid).set_state("jp-2026-0388", "recommended", "fits", "r1")
        self.a.rename_profile(pid, "Ana (operations)")
        self.assertEqual(self.a.profile_row(pid)["name"], "Ana (operations)")
        self.assertEqual(self.a.store(pid).job("jp-2026-0388")["state"], "recommended")

    def test_synthetic_profiles_are_read_only_and_invalid_uploads_explain_why(self):
        with self.assertRaises(PermissionError):
            self.a.update_profile("dana-whitcombe", DANA + "\n", "x.md")
        chk = self.a.check_upload("p.md", (DANA + "\n## Hobbies\n\n- Chess\n").encode("utf-8"))
        self.assertEqual(chk.status, "new")  # an unknown section is kept, visibly, as its own record
        other = [r for r in chk.profile.records if r.section == "other"]
        self.assertEqual([(r.title, r.text.splitlines()[-1]) for r in other], [("Hobbies", "- Chess")])
        self.assertTrue(any("ordinary résumé" in w for w in chk.warnings))
        self.assertEqual(self.a.check_upload("e.md", b"   \n").errors[0][:18], "The file is empty.")


def make_legacy(root: Path) -> Path:
    """A pre-account workspace like the real runs/workspace: Dana rows, a Marcus package, a question and answer."""
    legacy = root / "legacy"
    store = HistoryStore(legacy / "history.sqlite3", candidate="marcus-oyelaran")
    pkg = legacy / "marcus-oyelaran" / "SCRIPTED-search-1" / "prep-x-prep-1" / "preparer-1" / "package"
    pkg.mkdir(parents=True)
    (pkg / "manifest.json").write_text('{"m": 1}\n', encoding="utf-8")
    (pkg / "resume.pdf").write_bytes(b"%PDF-1.4 marcus")
    store.set_state("jp-2026-0342", "handed_off", "fits", "prep-1")
    res = store.reserve("jp-2026-0342", "prep-1")[1]
    store.try_queue("jp-2026-0342", run_id="prep-1", package_dir=pkg, resume_version="resume-v1",
                    cover_letter_version="cover_letter-v1", availability=None, reservation=res)
    dana = store.for_candidate("dana-whitcombe")
    dana.set_state("jp-2026-0451", "clarification_requested", "Have you earned the Tableau certification?", "s1",
                   {"blocking_requirement": "Tableau Desktop Specialist"})
    dana.record_answer("jp-2026-0451", "No, only the course.")
    dana.record_spend("s1", "discovery", "scripted", 0.0, 0.0, 9)
    (legacy / "marcus-oyelaran" / "SCRIPTED-search-1" / "trace.json").write_text(json.dumps(
        {"workflow_run_id": "search-1", "candidate_id": "marcus-oyelaran", "phase": "discovery", "mode": "SCRIPTED",
         "outcome": {"status": "search_finished"}, "timeline": [], "started_at": "2026-11-17T00:00:00+00:00"}),
        encoding="utf-8")
    return legacy


class TestLegacyMigration(unittest.TestCase):
    def test_migration_is_owner_only_backed_up_and_repeatable(self):
        from aiapply.memory import MemoryStore
        from aiapply.migrate import migrate_legacy
        app = new_app(self)
        legacy = make_legacy(app.root.parent / f"{app.root.name}-src")
        self.addCleanup(shutil.rmtree, legacy.parent, True)
        owner = AccountSpace(app, app.add_account("sathya", PW, "Sathya", role="admin"))
        other = AccountSpace(app, app.add_account("ta", PW, "TA"))
        r1 = migrate_legacy(owner, legacy)
        self.assertEqual(r1["status"], "migrated")
        self.assertTrue(Path(r1["backup"]).exists())
        self.assertEqual(sqlite3.connect(r1["backup"]).execute("PRAGMA integrity_check").fetchone()[0], "ok")
        q = owner.store("marcus-oyelaran").queue_entry("jp-2026-0342")
        self.assertTrue(q["package_usable"], q)
        self.assertTrue(owner.contains(q["package_path"]))
        mem = MemoryStore(owner).for_job("dana-whitcombe", "jp-2026-0451")
        self.assertEqual([(m["status"], m["answer"]) for m in mem], [("answered", "No, only the course.")])
        self.assertEqual([r["run_id"] for r in owner.runs()], ["search-1"])
        # not exposed to another account
        self.assertIsNone(other.store("marcus-oyelaran").queue_entry("jp-2026-0342"))
        self.assertEqual(MemoryStore(other).all("dana-whitcombe"), [])
        self.assertEqual(other.runs(), [])
        # repeatable: nothing copied twice
        counts = lambda: {t: owner.conn().__enter__().execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                          for t in ("jobs", "job_events", "queue", "spend", "clarifications", "runs")}
        before = counts()
        r2 = migrate_legacy(owner, legacy)
        self.assertEqual(r2["copied_files"], 0)
        self.assertEqual(counts(), before)
        self.assertEqual(len(app.meta("legacy_migration")), 2)


class TestLedger(unittest.TestCase):
    def setUp(self):
        self.app = new_app(self)
        self.app.set_setting("paid_enabled", True)
        self.acct = self.app.add_account("alice", PW, "Alice", allowance_usd=1.00)
        self.ledger = Ledger(self.app)

    def budget(self, journey, phase="discovery", cap=0.25):
        return make_budget(self.ledger, account_id=self.acct.account_id, journey_id=journey, run_id="r", phase=phase,
                           phase_cap=cap, mode="live", model="gpt-5.4-mini")

    def test_journey_phase_account_and_global_caps(self):
        j = self.ledger.open_journey(self.acct.account_id, "dana-whitcombe", "search")
        b = self.budget(j)
        self.assertTrue(b.authorize(Estimate(1, 1, 0.20)))
        self.assertFalse(b.authorize(Estimate(1, 1, 0.10)))  # discovery share is $0.25
        self.assertIn("balance", b.refusal)
        p = self.budget(j, "preparation", None)
        self.assertTrue(p.authorize(Estimate(1, 1, 0.30)))  # journey: 0.20 + 0.30 = 0.50
        self.assertFalse(p.authorize(Estimate(1, 1, 0.01)))
        j2 = self.ledger.open_journey(self.acct.account_id, "dana-whitcombe", "additional_preparation", cap_usd=0.25)
        self.app.set_setting("global_allowance_usd", 0.60)
        p2 = self.budget(j2, "preparation", None)
        self.assertFalse(p2.authorize(Estimate(1, 1, 0.11)))  # application-wide: 0.50 used of 0.60
        bal = self.ledger.available(self.acct.account_id, j2)
        self.assertAlmostEqual(bal["application"], 0.10)  # the application-wide balance is what binds
        self.assertAlmostEqual(bal["available"], 0.10)
        raw = LedgerBudget(limit_usd=0.25, ledger=self.ledger, account_id=self.acct.account_id, journey_id=j2,
                           phase="preparation", mode="live")
        self.assertFalse(raw.authorize(Estimate(1, 1, 0.11)))
        self.assertIn("application", raw.refusal)

    def test_two_accounts_together_cannot_exceed_the_application_allowance(self):
        # final closeout 2026-11-30: each account's own allowance can be larger than what the application has left
        bob = self.app.add_account("bob", PW, "Bob", allowance_usd=1.00)
        self.app.set_setting("global_allowance_usd", 0.30)
        ja = self.ledger.open_journey(self.acct.account_id, "p", "search")
        self.assertTrue(self.budget(ja).authorize(Estimate(1, 1, 0.20)))
        jb = self.ledger.open_journey(bob.account_id, "p", "search")
        b = make_budget(self.ledger, account_id=bob.account_id, journey_id=jb, run_id="r2", phase="discovery",
                        phase_cap=0.25, mode="live", model="gpt-5.4-mini")
        self.assertFalse(b.authorize(Estimate(1, 1, 0.11)))  # bob has $1.00 of his own, the application $0.10
        self.assertTrue(b.authorize(Estimate(1, 1, 0.10)))
        self.assertAlmostEqual(self.ledger.available(bob.account_id, jb)["application"], 0.0)

    def test_known_uncertain_and_released_reconciliation(self):
        j = self.ledger.open_journey(self.acct.account_id, "p", "search")
        b = self.budget(j)

        class U:
            input_tokens, output_tokens, input_tokens_details = 1000, 100, None
        self.assertTrue(b.authorize(Estimate(1, 1, 0.05)))
        b.record_usage("gpt-5.4-mini", U(), Estimate(1, 1, 0.05))
        self.assertTrue(b.authorize(Estimate(1, 1, 0.05)))
        b.record_uncertain(Estimate(1, 1, 0.05), "timeout")
        self.assertTrue(b.authorize(Estimate(1, 1, 0.05)))
        b.release(Estimate(1, 1, 0.05), "never sent")
        t = self.ledger.total(self.acct.account_id)
        self.assertAlmostEqual(t["known_usd"], 0.00120, places=5)
        self.assertAlmostEqual(t["uncertain_usd"], 0.05, places=6)
        self.assertAlmostEqual(t["charged_usd"], 0.0512, places=4)

    def test_paid_switch_blocks_live_requests_only(self):
        self.app.set_setting("paid_enabled", False)
        j = self.ledger.open_journey(self.acct.account_id, "p", "search")
        b = self.budget(j)
        self.assertFalse(b.authorize(Estimate(1, 1, 0.01)))
        self.assertIn("switched off", b.refusal)
        s = make_budget(self.ledger, account_id=self.acct.account_id, journey_id=j, run_id="r", phase="discovery",
                        phase_cap=0.25, mode="scripted", model="gpt-5.4-mini")
        self.assertTrue(s.authorize(Estimate(1, 1, 0.01)))

    def test_concurrent_sessions_cannot_spend_the_same_balance(self):
        self.app.update_account("alice", allowance_usd=0.30)
        journeys = [self.ledger.open_journey(self.acct.account_id, "p", "search") for _ in range(8)]
        wins = []
        gate = threading.Barrier(8)

        def go(j):
            b = LedgerBudget(limit_usd=0.5, ledger=self.ledger, account_id=self.acct.account_id, journey_id=j,
                             phase="preparation", mode="live")
            gate.wait()
            if b.authorize(Estimate(1, 1, 0.10)):
                wins.append(j)
        ts = [threading.Thread(target=go, args=(j,)) for j in journeys]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(len(wins), 3)  # 3 x $0.10 fit in $0.30; the other five were refused atomically
        self.assertAlmostEqual(self.ledger.total(self.acct.account_id)["charged_usd"], 0.30)

    def test_journey_of_another_account_is_refused(self):
        other = self.app.add_account("bob", PW, "Bob")
        j = self.ledger.open_journey(other.account_id, "p", "search")
        with self.assertRaises(PermissionError):
            self.ledger.available(self.acct.account_id, j)


if __name__ == "__main__":
    unittest.main()
