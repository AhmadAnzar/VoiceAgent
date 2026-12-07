"""Where the database tests connect. One place, so no test needs to know how the URL is built."""

import os
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / "infra" / ".env"


def password() -> str:
    if os.getenv("POSTGRES_PASSWORD"):
        return os.environ["POSTGRES_PASSWORD"]
    for line in ENV_FILE.read_text().splitlines():
        if line.startswith("POSTGRES_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("POSTGRES_PASSWORD not found: set it or create infra/.env")


def database_url() -> str:
    """$DATABASE_URL (CI), otherwise the local dev database on host port 5433."""
    # 127.0.0.1, not localhost: the container port is IPv4 only, and on Windows "localhost" waits
    # for an IPv6 attempt to time out on every connection, which makes the suite crawl.
    return os.getenv("DATABASE_URL") or f"postgresql://clinic:{password()}@127.0.0.1:5433/clinic"
