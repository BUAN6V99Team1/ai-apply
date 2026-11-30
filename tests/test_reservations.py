"""Preparation reservations (INC-008 follow-up). Real SQLite files, a controlled clock, SCRIPTED model
choices over SIMULATED fixture boards, and a provider wrapper that counts every request attempt per agent.
"""

import json
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path

from aiapply import workflow as wf
from aiapply.history import HistoryStore
from aiapply.scout.agent import load_scenario
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from tests.preparer_fixtures import load_script

NW = "greenhouse:northwind-logistics:4100001"
TTL = 900.0


class Clock:
    def __init__(self, t=2_000_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def agent_of(request):
    head = request.get("instructions", "")[:80]
    return "scout" if "Opportunity Scout" in head else "preparer" if "Application Preparer" in head else "judge"


class CountingProvider:
    """Wraps a scripted provider and counts every request attempt by agent (including failed ones)."""

    mode = "scripted"

    def __init__(self, steps, on_request=None):
        self.inner = ScriptedProvider(steps)
        self.counts = {"scout": 0, "preparer": 0, "judge": 0}
        self.on_request = on_request

    def create(self, request):
        who = agent_of(request)
        self.counts[who] += 1
        if self.on_request:
            self.on_request(who, self.counts)
        return self.inner.create(request)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "h.sqlite3"
        self.clock = Clock()

    def tearDown(self):
        self.tmp.cleanup()

    def store(self, cls=HistoryStore):
        return cls(self.db, clock=self.clock)

    def run_wf(self, provider, name, store=None, scenario="m3-fixture-boards"):
        return wf.run_workflow(load_scenario(scenario), provider, Budget(0.15), out_dir=Path(self.tmp.name) / name,
                               store=store or self.store(), reservation_ttl_s=TTL)


class TestStoreReservations(Base):
    def test_acquire_then_other_run_sees_in_progress(self):
        st = self.store()
        status, mine = st.reserve(NW, "run-a", TTL)
        self.assertEqual(status, "acquired")
        status, other = self.store().reserve(NW, "run-b", TTL)
        self.assertEqual((status, other["run_id"]), ("in_progress", "run-a"))
        self.assertNotIn("token", other)
        self.assertEqual(self.store().reserve("greenhouse:northwind-logistics:4100002", "run-b", TTL)[0], "acquired")

    def test_expiry_takeover_and_stale_owner_is_powerless(self):
        st = self.store()
        _, stale = st.reserve(NW, "run-a", TTL)
        self.clock.t += TTL + 1  # run-a crashed or stalled
        status, fresh = self.store().reserve(NW, "run-b", TTL)
        self.assertEqual(status, "acquired")
        self.assertFalse(st.renew(stale, TTL))                 # cannot extend
        self.assertFalse(st.release(stale, "late"))            # cannot clear the new owner's reservation
        self.assertEqual(self.store().reservation(NW)["run_id"], "run-b")
        pkg = Path(self.tmp.name) / "pkg"
        pkg.mkdir()
        (pkg / "manifest.json").write_text("{}", encoding="utf-8")
        status, cur = st.try_queue(NW, run_id="run-a", package_dir=pkg, resume_version="resume-v1",
                                   cover_letter_version="cover_letter-v1", availability=None, reservation=stale)
        self.assertEqual((status, cur["run_id"]), ("reservation_lost", "run-b"))
        self.assertIsNone(self.store().queue_entry(NW))
        kinds = [e["kind"] for e in self.store().history(NW)["events_newest_first"]]
        self.assertIn("reservation_taken_over", kinds)
        self.assertIn("queue_refused_reservation_lost", kinds)

    def test_renewal_keeps_a_healthy_owner(self):
        st = self.store()
        _, res = st.reserve(NW, "run-a", TTL)
        for _ in range(5):  # 5 x 0.6 TTL > TTL in total, but renewed each time
            self.clock.t += 0.6 * TTL
            self.assertTrue(st.renew(res, TTL))
        self.assertEqual(self.store().reserve(NW, "run-b", TTL)[0], "in_progress")

    def test_queued_job_returns_existing_reference(self):
        st = self.store()
        _, res = st.reserve(NW, "run-a", TTL)
        pkg = Path(self.tmp.name) / "pkg"
        pkg.mkdir()
        (pkg / "manifest.json").write_text("{}", encoding="utf-8")
        self.assertEqual(st.try_queue(NW, run_id="run-a", package_dir=pkg, resume_version="v", cover_letter_version="v",
                                      availability=None, reservation=res)[0], "queued")
        self.assertIsNone(st.reservation(NW))  # removed in the same transaction
        status, entry = self.store().reserve(NW, "run-b", TTL)
        self.assertEqual((status, entry["run_id"], entry["package_usable"]), ("queued", "run-a", True))

    def test_pre_reservation_database_upgrades_in_place(self):
        with closing(sqlite3.connect(self.db)) as c:  # the M3 schema before this change, with a queued job
            c.executescript("""
                CREATE TABLE jobs (identity TEXT PRIMARY KEY, provider TEXT, board TEXT, source_posting_id TEXT, employer TEXT,
                  title TEXT, location TEXT, posting_url TEXT, application_url TEXT, first_seen_at TEXT, last_seen_at TEXT,
                  state TEXT NOT NULL DEFAULT 'discovered', state_reason TEXT, state_at TEXT, state_run_id TEXT);
                CREATE TABLE job_events (id INTEGER PRIMARY KEY AUTOINCREMENT, identity TEXT NOT NULL, at TEXT NOT NULL,
                  run_id TEXT, kind TEXT NOT NULL, detail TEXT);
                CREATE TABLE queue (identity TEXT PRIMARY KEY, run_id TEXT NOT NULL, package_dir TEXT NOT NULL,
                  manifest_sha256 TEXT NOT NULL, resume_version TEXT, cover_letter_version TEXT, queued_at TEXT NOT NULL,
                  availability TEXT);
                INSERT INTO jobs(identity, state) VALUES ('old:job:1', 'awaiting_review');
                INSERT INTO queue VALUES ('old:job:1', 'old-run', 'nowhere/package', 'abc', 'resume-v1', 'cover_letter-v1',
                  '2026-11-01T00:00:00+00:00', NULL);""")
            c.commit()
        st = self.store()  # opening adds the reservations table
        status, entry = st.reserve("old:job:1", "run-new", TTL)
        self.assertEqual((status, entry["run_id"]), ("queued", "old-run"))
        self.assertEqual(st.job("old:job:1")["state"], "awaiting_review")
        self.assertEqual(st.reserve("old:job:2", "run-new", TTL)[0], "acquired")


class BarrierStore(HistoryStore):
    """Test instrumentation. Both runs call reserve() together (first barrier), and neither may continue until both
    reserve() calls have returned (second barrier). Without the second barrier a descheduled loser could reach
    reserve() only after the winner had already prepared and queued, and would then see the (equally safe) "already
    queued" refusal instead of "in progress": a test-ordering race, not a reservation defect."""

    barrier: threading.Barrier = None
    done: threading.Barrier = None
    outcomes: list = None

    def reserve(self, *a, **k):
        self.barrier.wait(timeout=120)
        try:
            status, info = super().reserve(*a, **k)
            self.outcomes.append(status)
            return status, info
        finally:
            self.done.wait(timeout=120)


class TestTwoRunsContend(Base):
    def test_loser_makes_zero_preparer_and_judge_requests(self):
        BarrierStore.barrier, BarrierStore.done, BarrierStore.outcomes = threading.Barrier(2), threading.Barrier(2), []
        providers, runs = {}, {}

        def go(name):
            providers[name] = CountingProvider(load_script("m3_fixture_e2e.json"))
            runs[name] = self.run_wf(providers[name], name, store=self.store(BarrierStore))

        threads = [threading.Thread(target=go, args=(n,)) for n in ("a", "b")]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sorted(BarrierStore.outcomes), ["acquired", "in_progress"])  # exactly one claim
        winner = next(n for n in runs if runs[n].status == "queued")
        loser = "b" if winner == "a" else "a"
        self.assertGreater(providers[winner].counts["preparer"], 0)
        self.assertEqual(providers[winner].counts["judge"], 1)
        self.assertEqual((providers[loser].counts["preparer"], providers[loser].counts["judge"]), (0, 0))
        refused = next(e for e in runs[loser].trace["timeline"]
                       if e.get("tool") == "handoff_to_preparer" and e["kind"] == "observation")
        self.assertIn(f"preparation in progress: run {runs[winner].run_id}", json.dumps(refused["result"]))
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM queue").fetchone()[0], 1)
        self.assertEqual(len(list(Path(self.tmp.name).glob("*/preparer-1/package*"))), 1)


class TestSimultaneousClaims(Base):
    def test_only_one_of_many_simultaneous_reservations_succeeds(self):
        self.store()  # the schema exists before the race: only the claims compete, not eight first-time setups
        gate, results, errors = threading.Barrier(8), [], []

        def claim(i):
            try:
                st = self.store()
                gate.wait(timeout=120)
                results.append(st.reserve(NW, f"run-{i}", TTL))
            except Exception as exc:  # recorded, so a failure names its cause instead of looking like "0 winners"
                errors.append(f"{type(exc).__name__}: {exc}")

        ts = [threading.Thread(target=claim, args=(i,)) for i in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        winners = [r for s, r in results if s == "acquired"]
        self.assertEqual(len(winners), 1)
        self.assertEqual({s for s, _ in results}, {"acquired", "in_progress"})
        self.assertTrue(all(r["run_id"] == winners[0].run_id for s, r in results if s == "in_progress"))
        self.assertEqual(self.store().reservation(NW)["run_id"], winners[0].run_id)


class TestRecoveryAndRelease(Base):
    def test_abandoned_reservation_blocks_until_expiry_then_takeover(self):
        self.store().reserve(NW, "crashed-run", TTL)  # a process that died after reserving
        p1 = CountingProvider(load_script("m3_fixture_e2e.json"))
        r1 = self.run_wf(p1, "early")
        self.assertEqual((p1.counts["preparer"], p1.counts["judge"]), (0, 0))
        refused = next(e for e in r1.trace["timeline"] if e.get("tool") == "handoff_to_preparer" and e["kind"] == "observation")
        self.assertIn("preparation in progress: run crashed-run", json.dumps(refused["result"]))
        self.clock.t += TTL + 1
        p2 = CountingProvider(load_script("m3_fixture_e2e.json"))
        r2 = self.run_wf(p2, "later")
        self.assertEqual(r2.status, "queued")
        kinds = [e["kind"] for e in self.store().history(NW)["events_newest_first"]]
        self.assertIn("reservation_taken_over", kinds)

    def test_stale_owner_stops_before_next_paid_call(self):
        st = self.store()

        def takeover_after_two(who, counts):
            if who == "preparer" and counts["preparer"] == 2:
                self.clock.t += TTL + 1
                self.assertEqual(self.store().reserve(NW, "run-b", TTL)[0], "acquired")

        p = CountingProvider(load_script("m3_fixture_e2e.json"), on_request=takeover_after_two)
        run = self.run_wf(p, "stale", store=st)
        self.assertEqual((run.status, run.stop_reason), ("stopped", "reservation_lost"))
        self.assertEqual((p.counts["preparer"], p.counts["judge"]), (2, 0))  # nothing after the takeover
        self.assertEqual(self.store().reservation(NW)["run_id"], "run-b")  # A did not clear B's reservation
        self.assertIsNone(self.store().queue_entry(NW))

    def test_takeover_during_review_request_blocks_the_judge_call(self):
        st = self.store()
        review_at = [i for i, x in enumerate(load_script("m3_fixture_e2e.json")) if x.get("call") == "request_review"][0]
        prep_index = sum(1 for x in load_script("m3_fixture_e2e.json")[:review_at + 1] if x.get("agent") == "preparer")

        def takeover(who, counts):
            if who == "preparer" and counts["preparer"] == prep_index:  # the request that selects request_review
                self.clock.t += TTL + 1
                self.store().reserve(NW, "run-b", TTL)

        p = CountingProvider(load_script("m3_fixture_e2e.json"), on_request=takeover)
        run = self.run_wf(p, "judge-guard", store=st)
        self.assertEqual((run.stop_reason, p.counts["judge"]), ("reservation_lost", 0))
        self.assertEqual(self.store().reservation(NW)["run_id"], "run-b")

    def test_return_and_provider_failure_release_without_erasing_history(self):
        run = self.run_wf(CountingProvider(load_script("return_path.json")), "ret", scenario="fresh")
        self.assertEqual(run.returns, 1)
        h = self.store().history("jp-2026-0342")
        self.assertIsNone(h["reservation"])
        kinds = [e["kind"] for e in h["events_newest_first"]]
        for k in ("reserved", "reservation_released", "returned_by_preparer", "rejected"):
            self.assertIn(k, kinds)
        fail = load_script("m3_fixture_e2e.json")[:5] + [{"agent": "preparer", "raise": "HTTP 500 simulated"}]
        run2 = self.run_wf(CountingProvider(fail), "fail")
        self.assertEqual(run2.stop_reason, "provider_error")
        self.assertIsNone(self.store().reservation(NW))
        self.assertEqual(self.store().job(NW)["state"], "handed_off")  # not stranded, not erased
        # A later run can prepare it again.
        self.assertEqual(self.run_wf(CountingProvider(load_script("m3_fixture_e2e.json")), "again").status, "queued")

    def test_budget_stop_releases(self):
        steps = load_script("m3_fixture_e2e.json")
        for s in steps[:5]:
            s["usage"] = {"input_tokens": 35_000, "output_tokens": 1_000}
        run = self.run_wf(CountingProvider(steps), "budget")
        self.assertEqual((run.agent, run.stop_reason), ("preparer", "budget_exhausted"))
        self.assertIsNone(self.store().reservation(NW))


if __name__ == "__main__":
    unittest.main()
