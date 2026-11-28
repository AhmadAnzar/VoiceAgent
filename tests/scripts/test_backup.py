"""The backup script's pruning and naming (the dump and restore themselves are checked live)."""

import importlib.util
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("backup", ROOT / "scripts" / "backup.py")
backup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(backup)


def make(folder, *names):
    for n in names:
        (folder / n).write_bytes(b"x")


def test_names_sort_oldest_first():
    assert backup.stamp(datetime(2026, 11, 28, 9, 5, 7)) == "20261128-090507"
    assert backup.stamp(datetime(2026, 12, 1, 0, 0, 0)) > backup.stamp(datetime(2026, 11, 28, 23, 59, 59))


def test_prune_keeps_the_newest_and_deletes_the_rest(tmp_path):
    names = [f"clinic-2026112{d}-100000.sql.gz" for d in range(1, 6)]
    make(tmp_path, *names)
    gone = backup.prune(tmp_path, keep=2)
    assert [p.name for p in gone] == names[:3]
    assert [p.name for p in backup.dumps_in(tmp_path)] == names[3:]


def test_prune_never_touches_other_files(tmp_path):
    make(tmp_path, "clinic-20261101-100000.sql.gz", "notes.txt", "clinic-20261101-100000.sql", "other.sql.gz")
    backup.prune(tmp_path, keep=1)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["clinic-20261101-100000.sql", "clinic-20261101-100000.sql.gz", "notes.txt", "other.sql.gz"]


def test_prune_with_fewer_dumps_than_the_limit_deletes_nothing(tmp_path):
    make(tmp_path, "clinic-20261101-100000.sql.gz")
    assert backup.prune(tmp_path, keep=7) == []


@pytest.mark.parametrize("keep", [0, -1])
def test_prune_refuses_to_keep_nothing(tmp_path, keep):
    make(tmp_path, "clinic-20261101-100000.sql.gz")
    with pytest.raises(ValueError):
        backup.prune(tmp_path, keep)
    assert len(backup.dumps_in(tmp_path)) == 1
