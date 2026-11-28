"""SCRIPTED offline demonstration: a second discovery session after a stop and a server restart, with and without
progress reuse. Fixture boards and a scripted Scout plan (tests/pool_fixture.py: written by a test, not chosen by a
model); real tools, ledger, history and files in a temporary account. No key, no network, no paid call.

    python evals/discovery_context/demo_reuse.py [out.json]

"Without reuse" disables aiapply/progress.py for the second session, which is what the earlier "Find jobs" did (a new
search starting over). Request counts are counted by the instrumented ScriptedProvider.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.pop("OPENAI_API_KEY", None)
os.environ.update(AIAPPLY_PROVIDER_FACTORY="tests.pool_fixture:provider", AIAPPLY_SOURCES_FACTORY="tests.pool_fixture:sources",
                  AIAPPLY_NO_DOTENV="1")
from aiapply import progress as prg  # noqa: E402
from aiapply.accounts import AppStore  # noqa: E402
from aiapply.live import Workspace  # noqa: E402
from tests import pool_fixture  # noqa: E402

PW = "demo password not secret 1234"


def session_reads(w, run_id):
    t = json.loads((w.run(run_id)[1] / "trace.json").read_text(encoding="utf-8"))
    return [e["arguments"]["posting_id"] for e in t["timeline"] if e.get("kind") == "tool_call" and e["tool"] == "read_posting"]


def run(reuse: bool) -> dict:
    root = Path(tempfile.mkdtemp(prefix="aiapply-demo-reuse-"))
    try:
        app = AppStore(root)
        app.add_account("demo", PW, "Demo")
        w = Workspace(app, app.sign_in("demo", PW)[0])
        pool_fixture.CALLS.clear()
        pool_fixture.PLAN.clear()
        pool_fixture.PLAN.update(batches=1, recommend_every=3, finish="other", read_per_batch=6, undecided_last=True)
        r1 = w.find_jobs("dana-whitcombe")
        n1 = len(pool_fixture.CALLS[-1]["provider"].requests)
        first = {r["posting_id"] for r in w.rows("dana-whitcombe")["rows"]}
        matches1 = len(w.recommendations("dana-whitcombe"))
        app2 = AppStore(root)  # restart
        w2 = Workspace(app2, app2.sign_in("demo", PW)[0])
        pool_fixture.PLAN.update(batches=1, recommend_every=1, read_per_batch=12, undecided_last=False)
        empty = prg.Progress()
        with mock.patch.object(prg, "compute", (lambda *a, **k: empty)) if not reuse else _null():
            r2 = w2.start_new_session("dana-whitcombe", request_id="demo-2", expected_journey_id=r1["journey_id"])
        n2 = len(pool_fixture.CALLS[-1]["provider"].requests)
        reads2 = session_reads(w2, r2["run_id"])
        return {"reuse": reuse, "session_1": {"requests": n1, "assessed": len(first), "eligible_matches": matches1},
                "session_2": {"requests": n2, "postings_read": len(reads2),
                              "already_assessed_postings_read_again": len(set(reads2) & first),
                              "eligible_matches_after": len(w2.recommendations("dana-whitcombe"))},
                "journeys": len(app2.conn().__enter__().execute("SELECT * FROM journeys").fetchall())}
    finally:
        shutil.rmtree(root, ignore_errors=True)


class _null:
    def __enter__(self):
        return None

    def __exit__(self, *a):
        return False


if __name__ == "__main__":
    out = {"mode": "SCRIPTED offline test double (plans written by a test; tools, ledger, files real)",
           "with_reuse": run(True), "without_reuse_as_before": run(False)}
    print(json.dumps(out, indent=1))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
