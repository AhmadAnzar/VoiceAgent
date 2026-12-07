"""The patient call page is served at /call/, is the front page, and ships with its safety notes."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from voiceagent import webpage


def make_client():
    app = FastAPI()
    assert webpage.install(app) is True
    return TestClient(app, follow_redirects=False)


def test_the_page_is_served_with_its_script_and_style():
    client = make_client()
    html = client.get("/call/")
    assert html.status_code == 200
    assert "text/html" in html.headers["content-type"]
    for asset in ("call.css", "call.js", "rtvi.js", "transcript.js", "util.js"):
        assert client.get(f"/call/{asset}").status_code == 200, asset


def test_the_front_page_goes_to_the_call_page():
    client = make_client()
    response = client.get("/")
    assert response.status_code in (302, 307)
    assert response.headers["location"] == "/call/"


def test_files_are_always_revalidated_and_not_sniffed():
    response = make_client().get("/call/call.js")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"


def test_the_page_keeps_the_notes_a_caller_must_see():
    html = make_client().get("/call/").text
    assert "tel:112" in html, "the emergency number must be a tap away"
    assert "AI, not a person" in html, "callers are told it is an AI"
    assert "may be recorded" in html, "callers are told calls may be recorded"


def test_the_page_forbids_inline_code():
    html = make_client().get("/call/").text
    assert "Content-Security-Policy" in html
    assert "script-src 'self'" in html and "unsafe-inline" not in html
    assert "<script>" not in html.replace('<script type="module" src="call.js"></script>', "")


def test_a_missing_page_folder_is_not_an_error(monkeypatch, tmp_path):
    monkeypatch.setattr(webpage, "WEB_DIR", tmp_path / "nope")
    assert webpage.install(FastAPI()) is False
