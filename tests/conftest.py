"""Shared database fixture. Every test runs in a transaction that is rolled back."""

import os
import pathlib

import psycopg
import pytest

ENV_FILE = pathlib.Path(__file__).parent.parent / "infra" / ".env"


def _password() -> str:
    if os.getenv("POSTGRES_PASSWORD"):
        return os.environ["POSTGRES_PASSWORD"]
    for line in ENV_FILE.read_text().splitlines():
        if line.startswith("POSTGRES_PASSWORD="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("POSTGRES_PASSWORD not found")


@pytest.fixture()
def cur():
    url = os.getenv("DATABASE_URL") or f"postgresql://clinic:{_password()}@localhost:5433/clinic"
    with psycopg.connect(url) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET timezone = 'Asia/Kolkata'")
            yield cursor
        conn.rollback()
