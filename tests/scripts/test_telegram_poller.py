"""The Telegram poller's parsing and offset handling (no network)."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("telegram_poller", ROOT / "scripts" / "telegram_poller.py")
poller = importlib.util.module_from_spec(spec)
spec.loader.exec_module(poller)


def update(update_id, text="hi", chat=5, kind="message"):
    body = {"chat": {"id": chat}}
    if text is not None:
        body["text"] = text
    return {"update_id": update_id, kind: body}


def test_plain_text_messages_are_extracted():
    assert poller.messages_from([update(7, "123456", chat=99)]) == [(7, 99, "123456")]


def test_things_that_are_not_text_messages_are_skipped():
    updates = [update(1, text=None), update(2, kind="edited_message"), {"update_id": 3}, {"message": {"text": "x", "chat": {"id": 1}}}, update(4, "ok")]
    assert poller.messages_from(updates) == [(4, 5, "ok")]


def test_hostile_shapes_do_not_crash():
    junk = [{"update_id": "1", "message": {"text": "x", "chat": {"id": 1}}}, {"update_id": 2, "message": {"text": 5, "chat": {"id": 1}}},
            {"update_id": 3, "message": {"text": "x", "chat": None}}, {"update_id": 4, "message": None}]
    assert poller.messages_from(junk) == []


def test_very_long_messages_are_cut():
    assert len(poller.messages_from([update(1, "x" * 5000)])[0][2]) == 200


def test_offset_survives_a_restart(tmp_path, monkeypatch):
    monkeypatch.setattr(poller, "OFFSET_FILE", tmp_path / "logs" / "offset.txt")
    assert poller.read_offset() == 0, "no file yet"
    poller.write_offset(42)
    assert poller.read_offset() == 42
    (tmp_path / "logs" / "offset.txt").write_text("garbage")
    assert poller.read_offset() == 0, "a damaged file starts over instead of crashing"
