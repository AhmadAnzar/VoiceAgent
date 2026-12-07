"""Database migration runner.

    python db/migrate.py              apply every migration that has not been applied yet
    python db/migrate.py --status     show what is applied and what is pending
    python db/migrate.py --baseline   record the current files as applied WITHOUT running them
                                      (for a database that was set up by hand before this runner)

Files in db/migrations/:
  NNN_description.sql   versioned: applied once, in order, each in its own transaction.
  R__description.sql    repeatable: re-applied whenever their content changes, after all
                        versioned files. Use CREATE OR REPLACE inside them.

Applied files are recorded in the schema_migrations table with a checksum. Editing a versioned
file after it was applied is refused: write a new migration instead.

The connection comes from --url, then $DATABASE_URL, then (local development only) the password
in infra/.env on 127.0.0.1:5433.
"""

import argparse
import hashlib
import os
import re
import sys
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
DEFAULT_DIR = HERE / "migrations"
LOCK_ID = 727_001  # arbitrary constant for pg_advisory_lock: one runner at a time


def default_url() -> str:
    if os.getenv("DATABASE_URL"):
        return os.environ["DATABASE_URL"]
    env_file = HERE.parent / "infra" / ".env"
    if env_file.exists():
        m = re.search(r"^POSTGRES_PASSWORD=(\S+)", env_file.read_text(), re.M)
        if m:
            # 127.0.0.1, not localhost: the container port is bound to IPv4 only, and on Windows
            # "localhost" tries IPv6 first and waits for it to time out on every connection.
            return f"postgresql://clinic:{m.group(1)}@127.0.0.1:5433/clinic"
    raise SystemExit("No database connection: pass --url or set DATABASE_URL.")


def checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16]


def discover(directory: Path) -> tuple[list[Path], list[Path]]:
    """(versioned files in order, repeatable files in order)."""
    files = sorted(directory.glob("*.sql"))
    versioned = sorted((f for f in files if re.match(r"^\d+_", f.name)), key=lambda f: int(f.name.split("_", 1)[0]))
    repeatable = [f for f in files if f.name.startswith("R__")]
    stray = [f.name for f in files if f not in versioned and f not in repeatable]
    if stray:
        raise SystemExit(f"Unrecognised file names (expected NNN_name.sql or R__name.sql): {stray}")
    return versioned, repeatable


def ensure_table(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " filename text PRIMARY KEY, checksum text NOT NULL, applied_at timestamptz NOT NULL DEFAULT now())"
    )


def applied(conn) -> dict[str, str]:
    return dict(conn.execute("SELECT filename, checksum FROM schema_migrations").fetchall())


def status(url: str, directory: Path = DEFAULT_DIR) -> dict[str, list[str]]:
    versioned, repeatable = discover(directory)
    with psycopg.connect(url, autocommit=True) as conn:
        ensure_table(conn)
        done = applied(conn)
    out = {"applied": [], "pending": [], "changed": []}
    for f in versioned:
        if f.name not in done:
            out["pending"].append(f.name)
        elif done[f.name] != checksum(f):
            out["changed"].append(f.name)  # a versioned file edited after it was applied
        else:
            out["applied"].append(f.name)
    for f in repeatable:
        if f.name not in done:
            out["pending"].append(f.name)
        elif done[f.name] != checksum(f):
            out["pending"].append(f.name)  # repeatable files simply run again
        else:
            out["applied"].append(f.name)
    return out


def run(url: str, directory: Path = DEFAULT_DIR, baseline: bool = False) -> list[str]:
    """Apply (or, with baseline, just record) pending migrations. Returns the file names handled."""
    versioned, repeatable = discover(directory)
    handled: list[str] = []
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            ensure_table(conn)
            done = applied(conn)

            changed = [f.name for f in versioned if f.name in done and done[f.name] != checksum(f)]
            if changed:
                raise SystemExit(
                    "These migrations were edited after being applied: " + ", ".join(changed)
                    + ". Put the change in a new migration instead."
                )

            todo = [f for f in versioned if f.name not in done]
            todo += [f for f in repeatable if done.get(f.name) != checksum(f)]
            for f in todo:
                if not baseline:
                    with conn.transaction():
                        conn.execute(f.read_text(encoding="utf-8"))
                        conn.execute(
                            "INSERT INTO schema_migrations (filename, checksum) VALUES (%s, %s) "
                            "ON CONFLICT (filename) DO UPDATE SET checksum = EXCLUDED.checksum, applied_at = now()",
                            (f.name, checksum(f)),
                        )
                else:
                    conn.execute(
                        "INSERT INTO schema_migrations (filename, checksum) VALUES (%s, %s) "
                        "ON CONFLICT (filename) DO UPDATE SET checksum = EXCLUDED.checksum",
                        (f.name, checksum(f)),
                    )
                handled.append(f.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
    return handled


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="database URL (default: $DATABASE_URL or the local dev database)")
    ap.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="migrations directory")
    ap.add_argument("--status", action="store_true", help="show applied and pending migrations")
    ap.add_argument("--baseline", action="store_true", help="record files as applied without running them")
    args = ap.parse_args()
    url = args.url or default_url()

    if args.status:
        st = status(url, args.dir)
        for key in ("applied", "pending", "changed"):
            print(f"{key}: {len(st[key])}")
            for name in st[key]:
                print(f"  {name}")
        return 1 if st["changed"] else 0

    handled = run(url, args.dir, baseline=args.baseline)
    verb = "recorded as applied" if args.baseline else "applied"
    if handled:
        for name in handled:
            print(f"{verb}: {name}")
    else:
        print("database is up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
