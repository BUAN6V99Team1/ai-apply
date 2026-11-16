"""M3 induced experiments and the two-run walkthrough (offline: SIMULATED provider responses,
SCRIPTED model choices; real tools, renderer, judge validation, availability check, and SQLite).

    python -m tests.demo_m3 walkthrough  runs/m3/walkthrough
    python -m tests.demo_m3 closed       runs/m3/closed-during-prep
    python -m tests.demo_m3 concurrent   runs/m3/concurrent-queue
    python -m tests.demo_m3 contend      runs/m3/concurrent-reserved   (INC-008 follow-up: synchronized at reserve())

Each writes its workflow output directories, the SQLite database, and db_export.json
(a readable dump of jobs, job_events, and queue) under the given directory.
"""

import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

from aiapply import workflow as wf
from aiapply.history import HistoryStore
from aiapply.scout.agent import load_scenario
from aiapply.scout.budget import Budget
from aiapply.scout.provider import ScriptedProvider
from aiapply.sources.http import FixtureHttpClient
from aiapply.sources.registry import SourceRegistry, load_employer_config
from tests.preparer_fixtures import load_script

NW_API = "https://boards-api.greenhouse.io/v1/boards/northwind-logistics/jobs/4100001"
NW_PAGE = "https://job-boards.greenhouse.io/northwind-logistics/jobs/4100001?gh_src=newsletter"
SCENARIO = "m3-fixture-boards"


def export_db(db: Path, out: Path) -> dict:
    with closing(sqlite3.connect(db)) as c:
        c.row_factory = sqlite3.Row
        dump = {t: [dict(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY rowid")] for t in ("jobs", "job_events", "queue")}
    for e in dump["job_events"]:
        e["detail"] = json.loads(e["detail"] or "{}")
    for q in dump["queue"]:
        q["availability"] = json.loads(q["availability"]) if q["availability"] else None
        q["package_dir"] = Path(q["package_dir"]).name if Path(q["package_dir"]).is_absolute() else q["package_dir"]
    out.write_text(json.dumps(dump, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return dump


def walkthrough(root: Path) -> None:
    db = root / "history.sqlite3"
    for name, script in (("run-1", "m3_fixture_e2e.json"), ("run-2", "m3_second_run.json")):
        run = wf.run_workflow(load_scenario(SCENARIO), ScriptedProvider(load_script(script)), Budget(0.15),
                              out_dir=root / name, store=HistoryStore(db))  # new store object = new process view
        print(name, run.status, run.agent, run.stop_reason)
    export_db(db, root / "db_export.json")


def closed(root: Path) -> None:
    """INDUCED: the posting is open when the Scout reads it, then closes before the queue check."""
    routes = json.loads((wf.REPO_ROOT / "data/sources/fixtures/responses.json").read_text(encoding="utf-8"))["routes"]
    routes[NW_API] = [routes[NW_API], {"status": 404}]
    routes[NW_PAGE] = {"status": 200, "redirect_to": "https://job-boards.greenhouse.io/northwind-logistics?error=true"}
    reg = SourceRegistry([e for e in load_employer_config() if e["employer"] in load_scenario(SCENARIO)["source_employers"]],
                         fixture=FixtureHttpClient(routes))
    db = root / "history.sqlite3"
    run = wf.run_workflow(load_scenario(SCENARIO), ScriptedProvider(load_script("m3_closed_during_prep.json")), Budget(0.15),
                          out_dir=root / "run", store=HistoryStore(db), sources=reg)
    print("closed-during-prep:", run.status, run.agent, run.stop_reason, "| returns:", run.returns)
    export_db(db, root / "db_export.json")


def concurrent(root: Path) -> None:
    """INDUCED: two separate OS processes run the same workflow against one database at the same time."""
    db = root / "history.sqlite3"
    HistoryStore(db)  # create the schema before both processes start
    rel = lambda p: Path(p).resolve().relative_to(wf.REPO_ROOT).as_posix()  # no machine paths in saved output
    cmd = [sys.executable, "-m", "aiapply.workflow", "--scenario", SCENARIO,
           "--scripted", "tests/workflow_scripts/m3_fixture_e2e.json", "--db", rel(db)]
    procs = [subprocess.Popen(cmd + ["--out", rel(root / name)], cwd=wf.REPO_ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True) for name in ("proc-a", "proc-b")]
    for name, p in zip(("proc-a", "proc-b"), procs):
        out, _ = p.communicate(timeout=300)
        (root / f"{name}.stdout.txt").write_text(out, encoding="utf-8", newline="\n")
        print(name, "exit", p.returncode, "|", next((l for l in out.splitlines() if l.startswith("outcome:")), "?"))
    dump = export_db(db, root / "db_export.json")
    print("queue rows:", len(dump["queue"]), "| package dirs:", sorted(p.relative_to(root).as_posix() for p in root.glob("proc-*/preparer-1/package*")))


def _worker(name: str, root: Path) -> None:
    """One OS process: the normal workflow with a file barrier at reserve() and request counting."""
    import time
    from tests.test_reservations import CountingProvider

    class FileBarrierStore(HistoryStore):
        def reserve(self, *a, **k):
            (root / f"arrived-{name}").write_text("x", encoding="utf-8")
            deadline = time.time() + 60
            while not all((root / f"arrived-{n}").exists() for n in ("proc-a", "proc-b")):
                if time.time() > deadline:
                    raise TimeoutError("the other process never reached reserve()")
                time.sleep(0.01)
            return super().reserve(*a, **k)

    rel = lambda p: Path(p).resolve().relative_to(wf.REPO_ROOT).as_posix()
    provider = CountingProvider(load_script("m3_fixture_e2e.json"))
    run = wf.run_workflow(load_scenario(SCENARIO), provider, Budget(0.15), out_dir=Path(rel(root / name)),
                          store=FileBarrierStore(rel(root / "history.sqlite3")))
    res_events = [e for e in run.trace["timeline"] if e.get("kind") == "reservation"]
    handoff_obs = next((e["result"] for e in run.trace["timeline"]
                        if e.get("tool") == "handoff_to_preparer" and e["kind"] == "observation"), None)
    summary = {"process": name, "workflow_run_id": run.run_id, "status": run.status, "stop_reason": run.stop_reason,
               "request_attempts": provider.counts, "reservation_events": res_events,
               "handoff_observation": handoff_obs,
               "note": "Request attempts counted by tests.test_reservations.CountingProvider around a SCRIPTED provider."}
    (root / f"{name}.summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + chr(10), encoding="utf-8", newline=chr(10))


def contend(root: Path) -> None:
    """INC-008 follow-up: two OS processes, synchronized at reserve(), one shared database."""
    rel = lambda p: Path(p).resolve().relative_to(wf.REPO_ROOT).as_posix()
    HistoryStore(root / "history.sqlite3")
    procs = [subprocess.Popen([sys.executable, "-m", "tests.demo_m3", "_worker", name, rel(root)], cwd=wf.REPO_ROOT,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) for name in ("proc-a", "proc-b")]
    for name, p in zip(("proc-a", "proc-b"), procs):
        out, _ = p.communicate(timeout=300)
        if p.returncode:
            print(name, "FAILED", out[-2000:])
    dump = export_db(root / "history.sqlite3", root / "db_export.json")
    for name in ("proc-a", "proc-b"):
        s = json.loads((root / f"{name}.summary.json").read_text(encoding="utf-8"))
        acquired = [e["result"] for e in s["reservation_events"]][:1]
        print(f"{name}: {s['status']} ({s['stop_reason']}) reservation={acquired} requests={s['request_attempts']}")
    print("queue rows:", len(dump["queue"]), "| package dirs:",
          sorted(p.relative_to(root).as_posix() for p in root.glob("proc-*/preparer-1/package*")))


if __name__ == "__main__":
    which, out = sys.argv[1], Path(sys.argv[2])
    if which == "_worker":
        _worker(sys.argv[2], Path(sys.argv[3]))
        raise SystemExit(0)
    out.mkdir(parents=True, exist_ok=True)
    {"walkthrough": walkthrough, "closed": closed, "concurrent": concurrent, "contend": contend}[which](out)
