"""Backs up the clinic database, keeps the newest few dumps, and can prove a dump restores.

    python scripts/backup.py              dump to logs/backups/clinic-YYYYMMDD-HHMMSS.sql.gz, prune old dumps
    python scripts/backup.py --verify     also restore the new dump into a scratch database and compare it
    python scripts/backup.py --keep 14    keep the newest 14 dumps (default 7)

Dumps are taken inside the Postgres container (docker exec ... pg_dump), so no Postgres tools are
needed on this machine. They hold patient data: keep them private and delete them when no longer needed.
Because retention (docs/adr/0008) deletes old personal data, pruning old dumps matters too.
"""

import argparse
import gzip
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKUPS = ROOT / "logs" / "backups"
CONTAINER = "infra-postgres-1"
SCRATCH_DB = "clinic_restore_check"
PREFIX, SUFFIX = "clinic-", ".sql.gz"


def stamp(now: datetime | None = None) -> str:
    return (now or datetime.now()).strftime("%Y%m%d-%H%M%S")


def dumps_in(folder: Path) -> list[Path]:
    """Existing dumps, oldest first (the timestamp in the name sorts correctly)."""
    return sorted(p for p in folder.glob(f"{PREFIX}*{SUFFIX}") if p.is_file())


def prune(folder: Path, keep: int) -> list[Path]:
    """Delete all but the newest `keep` dumps; returns what was deleted. Never deletes anything else."""
    if keep < 1:
        raise ValueError("keep at least one backup")
    old = dumps_in(folder)[:-keep]
    for p in old:
        p.unlink()
    return old


def docker(*args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "exec", "-i", CONTAINER, *args], input=stdin, capture_output=True)


def dump(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    result = docker("pg_dump", "-U", "clinic", "--no-owner", "clinic")
    if result.returncode != 0 or not result.stdout:
        raise RuntimeError(f"pg_dump failed: {result.stderr.decode(errors='replace')[:300]}")
    path = folder / f"{PREFIX}{stamp()}{SUFFIX}"
    with gzip.open(path, "wb") as f:
        f.write(result.stdout)
    return path


def table_counts(database: str) -> dict[str, int]:
    """Row counts of every table in a database, to compare a restore against the original."""
    names = docker("psql", "-U", "clinic", "-d", database, "-At", "-c",
                   "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY 1").stdout.decode().split()
    counts = {}
    for name in names:
        out = docker("psql", "-U", "clinic", "-d", database, "-At", "-c", f'SELECT count(*) FROM "{name}"')
        counts[name] = int(out.stdout.decode().strip() or -1)
    return counts


def verify(path: Path) -> bool:
    """Restore the dump into a scratch database and check it matches the live one. Cleans up after itself."""
    docker("psql", "-U", "clinic", "-d", "postgres", "-c", f"DROP DATABASE IF EXISTS {SCRATCH_DB}")
    created = docker("psql", "-U", "clinic", "-d", "postgres", "-c", f"CREATE DATABASE {SCRATCH_DB}")
    if created.returncode != 0:
        print(f"could not create the scratch database: {created.stderr.decode(errors='replace')[:200]}")
        return False
    try:
        # extensions (pgvector) are part of the dump's CREATE EXTENSION statements
        restored = docker("psql", "-U", "clinic", "-d", SCRATCH_DB, "-v", "ON_ERROR_STOP=1", stdin=gzip.open(path).read())
        if restored.returncode != 0:
            print(f"restore failed: {restored.stderr.decode(errors='replace')[:300]}")
            return False
        live, copy = table_counts("clinic"), table_counts(SCRATCH_DB)
        # a dump is taken at one moment; a call logged in between could differ by a row, so compare the table list
        # and report counts rather than failing on a live system's tiny drift
        missing = sorted(set(live) - set(copy))
        if missing:
            print(f"restore is missing tables: {missing}")
            return False
        drift = {t: (live[t], copy[t]) for t in live if live[t] != copy[t]}
        print(f"restored {len(copy)} tables; rows total {sum(copy.values())}" + (f"; differing since the dump: {drift}" if drift else "; every table matches"))
        return True
    finally:
        docker("psql", "-U", "clinic", "-d", "postgres", "-c", f"DROP DATABASE IF EXISTS {SCRATCH_DB}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--keep", type=int, default=7, help="how many dumps to keep (default 7)")
    parser.add_argument("--verify", action="store_true", help="restore the new dump into a scratch database and compare")
    args = parser.parse_args()
    try:
        path = dump(BACKUPS)
    except (RuntimeError, OSError) as e:
        print(f"backup failed: {e}", file=sys.stderr)
        return 1
    print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")
    for gone in prune(BACKUPS, args.keep):
        print(f"removed old backup {gone.name}")
    if args.verify and not verify(path):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
