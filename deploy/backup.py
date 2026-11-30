"""Consistent backup of everything under AIAPPLY_DATA_ROOT (accounts, documents, spending ledger).

    python deploy/backup.py /data/backups            # writes ai-apply-backup-<UTC stamp>.tar.gz
    python deploy/backup.py --restore FILE.tar.gz    # restores into an EMPTY data root (refuses otherwise)

SQLite files are copied with the online backup API (safe while the app runs); other files are copied as they are."""
import os, shutil, sqlite3, sys, tarfile, tempfile, time
from pathlib import Path

ROOT = Path(os.environ.get("AIAPPLY_DATA_ROOT", "/data"))


def backup(dest: Path) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "data"
        stage.mkdir()  # an empty data root still gives a valid (empty) archive
        for src in ROOT.rglob("*"):
            if not src.is_file() or "backups" in src.relative_to(ROOT).parts or src.name.endswith(("-wal", "-shm")):
                continue
            out = stage / src.relative_to(ROOT)
            out.parent.mkdir(parents=True, exist_ok=True)
            if src.suffix == ".sqlite3":
                a, b = sqlite3.connect(f"file:{src}?mode=ro", uri=True), sqlite3.connect(out)
                a.backup(b); a.close(); b.close()
            else:
                shutil.copy2(src, out)
        target = dest / f"ai-apply-backup-{stamp}.tar.gz"
        with tarfile.open(target, "w:gz") as tar:
            tar.add(stage, arcname="data")
    return target


def restore(archive: Path) -> None:
    if any(p for p in ROOT.glob("*") if p.name != "backups"):
        raise SystemExit(f"{ROOT} is not empty; restore only into an empty data root")
    with tarfile.open(archive) as tar:
        for m in tar.getmembers():
            if m.name.startswith("/") or ".." in Path(m.name).parts:
                raise SystemExit(f"unsafe path in archive: {m.name}")
        with tempfile.TemporaryDirectory() as tmp:
            tar.extractall(tmp, filter="data")  # the safe extraction filter (no links outside, no special files)
            for p in (Path(tmp) / "data").iterdir():
                shutil.move(str(p), ROOT / p.name)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--restore":
        restore(Path(sys.argv[2])); print("restored into", ROOT)
    else:
        print(backup(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "backups")))
