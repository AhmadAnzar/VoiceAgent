"""The migration runner, tested against throwaway databases on the dev Postgres."""

import importlib.util
import os
import pathlib
import uuid

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

import conftest as shared

ROOT = pathlib.Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("migrate", ROOT / "db" / "migrate.py")
migrate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migrate)


def base_url():
    return os.getenv("DATABASE_URL") or f"postgresql://clinic:{shared._password()}@localhost:5433/clinic"


@pytest.fixture()
def scratch_db():
    """A brand-new empty database, dropped afterwards. Yields its URL."""
    name = "migtest_" + uuid.uuid4().hex[:10]
    admin = make_conninfo(base_url(), dbname="postgres")
    with psycopg.connect(admin, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')
    url = make_conninfo(base_url(), dbname=name)
    try:
        yield url
    finally:
        with psycopg.connect(admin, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


@pytest.fixture()
def mdir(tmp_path):
    return tmp_path


def write(directory, name, sql):
    (directory / name).write_text(sql, encoding="utf-8")


def tables(url):
    with psycopg.connect(url) as conn:
        return {r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}


def recorded(url):
    with psycopg.connect(url) as conn:
        return [r[0] for r in conn.execute("SELECT filename FROM schema_migrations ORDER BY filename")]


# ---- the real migrations ---------------------------------------------------------------------
def test_the_real_migrations_build_a_complete_database_from_nothing(scratch_db):
    handled = migrate.run(scratch_db)
    files = sorted(p.name for p in (ROOT / "db" / "migrations").glob("*.sql"))
    assert sorted(handled) == files
    assert {"clinics", "doctors", "appointments", "calls", "doc_chunks", "admin_actions", "schema_migrations"} <= tables(scratch_db)
    with psycopg.connect(scratch_db) as conn:
        assert conn.execute("SELECT count(*) FROM find_slots(1, now(), now() + interval '9 days', 5)").fetchone()[0] == 5
        assert conn.execute("SELECT owner_digest()").fetchone()[0].startswith("Daily summary")
        assert conn.execute("SELECT (admin_api('slots', '{}'::jsonb))->>'ok'").fetchone()[0] == "false"


def test_running_twice_changes_nothing(scratch_db):
    migrate.run(scratch_db)
    assert migrate.run(scratch_db) == []
    assert migrate.status(scratch_db)["pending"] == []


# ---- behaviour with small custom migrations --------------------------------------------------
def test_migrations_apply_in_numeric_not_alphabetical_order(scratch_db, mdir):
    write(mdir, "9_first.sql", "CREATE TABLE t (n int); INSERT INTO t VALUES (1);")
    write(mdir, "10_second.sql", "INSERT INTO t VALUES (2);")  # fails if it ran before 9_first
    assert migrate.run(scratch_db, mdir) == ["9_first.sql", "10_second.sql"]


def test_an_applied_migration_cannot_be_edited(scratch_db, mdir):
    write(mdir, "001_a.sql", "CREATE TABLE a (id int);")
    migrate.run(scratch_db, mdir)
    write(mdir, "001_a.sql", "CREATE TABLE a (id int, sneaky int);")
    with pytest.raises(SystemExit, match="edited after being applied"):
        migrate.run(scratch_db, mdir)
    assert migrate.status(scratch_db, mdir)["changed"] == ["001_a.sql"]


def test_repeatable_files_rerun_only_when_their_content_changes(scratch_db, mdir):
    write(mdir, "001_a.sql", "CREATE TABLE a (id int);")
    write(mdir, "R__f.sql", "CREATE OR REPLACE FUNCTION f() RETURNS int AS 'SELECT 1' LANGUAGE sql;")
    assert migrate.run(scratch_db, mdir) == ["001_a.sql", "R__f.sql"]
    assert migrate.run(scratch_db, mdir) == []
    write(mdir, "R__f.sql", "CREATE OR REPLACE FUNCTION f() RETURNS int AS 'SELECT 2' LANGUAGE sql;")
    assert migrate.run(scratch_db, mdir) == ["R__f.sql"]
    with psycopg.connect(scratch_db) as conn:
        assert conn.execute("SELECT f()").fetchone()[0] == 2


def test_repeatable_files_run_after_all_versioned_files(scratch_db, mdir):
    write(mdir, "R__view.sql", "CREATE OR REPLACE VIEW v AS SELECT n FROM t;")  # needs t from below
    write(mdir, "001_t.sql", "CREATE TABLE t (n int);")
    assert migrate.run(scratch_db, mdir) == ["001_t.sql", "R__view.sql"]


def test_a_failing_migration_is_rolled_back_and_not_recorded(scratch_db, mdir):
    write(mdir, "001_ok.sql", "CREATE TABLE ok (id int);")
    write(mdir, "002_bad.sql", "CREATE TABLE half_done (id int); SELECT 1/0;")
    with pytest.raises(psycopg.errors.DivisionByZero):
        migrate.run(scratch_db, mdir)
    assert "half_done" not in tables(scratch_db), "the failed migration left no partial changes"
    assert recorded(scratch_db) == ["001_ok.sql"], "only the successful one is recorded"
    write(mdir, "002_bad.sql", "CREATE TABLE fixed (id int);")  # never applied, so it may still be edited
    assert migrate.run(scratch_db, mdir) == ["002_bad.sql"]
    assert "fixed" in tables(scratch_db)


def test_baseline_records_files_without_running_them(scratch_db, mdir):
    write(mdir, "001_a.sql", "CREATE TABLE should_not_exist (id int);")
    assert migrate.run(scratch_db, mdir, baseline=True) == ["001_a.sql"]
    assert "should_not_exist" not in tables(scratch_db)
    assert recorded(scratch_db) == ["001_a.sql"]
    assert migrate.run(scratch_db, mdir) == []


def test_unrecognised_file_names_are_rejected(scratch_db, mdir):
    write(mdir, "notes.sql", "SELECT 1;")
    with pytest.raises(SystemExit, match="Unrecognised file names"):
        migrate.run(scratch_db, mdir)


def test_status_reports_pending_files(scratch_db, mdir):
    write(mdir, "001_a.sql", "CREATE TABLE a (id int);")
    write(mdir, "002_b.sql", "CREATE TABLE b (id int);")
    assert migrate.status(scratch_db, mdir)["pending"] == ["001_a.sql", "002_b.sql"]
    migrate.run(scratch_db, mdir)
    st = migrate.status(scratch_db, mdir)
    assert st["applied"] == ["001_a.sql", "002_b.sql"] and st["pending"] == []


def test_line_endings_do_not_change_the_checksum(tmp_path):
    a, b = tmp_path / "a.sql", tmp_path / "b.sql"
    a.write_bytes(b"SELECT 1;\nSELECT 2;\n")
    b.write_bytes(b"SELECT 1;\r\nSELECT 2;\r\n")
    assert migrate.checksum(a) == migrate.checksum(b)
