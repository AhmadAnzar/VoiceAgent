"""Shared database fixture. Every test runs in a transaction that is rolled back."""

import psycopg
import pytest
from dburl import database_url


@pytest.fixture()
def cur():
    with psycopg.connect(database_url()) as conn:
        with conn.cursor() as cursor:
            cursor.execute("SET timezone = 'Asia/Kolkata'")
            yield cursor
        conn.rollback()
