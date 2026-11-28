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
    return os.getenv("DATABASE_URL") or f"postgresql://clinic:{password()}@localhost:5433/clinic"
