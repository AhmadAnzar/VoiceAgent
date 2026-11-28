"""The access gate: who gets through, the daily call cap, and that local use is never blocked."""

import asyncio

import pytest

from voiceagent import access
from voiceagent.access import AccessGate, CallCounter, cookie_value

CODE = "correct-horse-battery"


async def ok_app(scope, receive, send):
    if scope["type"] == "websocket":
        await send({"type": "websocket.accept"})
        return
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"hello"})


def scope(path="/client/", method="POST", client="203.0.113.9", headers=(), kind="http", query=b""):
    return {
        "type": kind,
        "method": method,
        "path": path,
        "query_string": query,
        "client": (client, 5555),
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers],
    }


def call(gate, sc):
    """Run one request through the gate; return (status or websocket event type, response headers)."""
    sent = []

    async def receive():
        return {"type": "http.request", "body": b""}

    async def send(message):
        sent.append(message)

    asyncio.run(gate(sc, receive, send))
    first = sent[0]
    return first.get("status", first["type"]), dict(first.get("headers", []))


@pytest.fixture()
def gate(tmp_path):
    return AccessGate(ok_app, CODE, cap=3, counter=CallCounter(tmp_path / "c.json"))


GOOD = [("cookie", f"{access.COOKIE}={cookie_value(CODE)}")]


def enter(code):
    return scope("/enter", method="GET", query=f"code={code}".encode())


# ---- local use is never affected -------------------------------------------------------------
@pytest.mark.parametrize("client", ["127.0.0.1", "::1"])
def test_a_direct_local_request_needs_nothing(gate, client):
    assert call(gate, scope(client=client))[0] == 200
    assert call(gate, scope(client=client, kind="websocket", path="/ws"))[0] == "websocket.accept"


def test_a_local_request_is_not_counted_against_the_cap(gate):
    for _ in range(10):
        assert call(gate, scope("/api/offer", client="127.0.0.1"))[0] == 200
    assert gate.counter.count() == 0


@pytest.mark.parametrize(
    "header", ["x-forwarded-for", "cf-connecting-ip", "forwarded", "x-real-ip"]
)
def test_a_request_through_a_tunnel_is_not_treated_as_local(gate, header):
    """A tunnel connects from loopback too; the proxy headers give it away."""
    assert call(gate, scope(client="127.0.0.1", headers=[(header, "198.51.100.7")]))[0] == 401


# ---- the gate ---------------------------------------------------------------------------------
def test_a_stranger_gets_nothing(gate):
    assert call(gate, scope())[0] == 401
    assert call(gate, scope("/api/offer"))[0] == 401
    assert call(gate, scope("/start"))[0] == 401
    assert call(gate, scope(kind="websocket", path="/ws"))[0] == "websocket.close"


def test_a_wrong_cookie_gets_nothing(gate):
    assert call(gate, scope(headers=[("cookie", f"{access.COOKIE}=not-it")]))[0] == 401
    assert call(gate, scope(headers=[("cookie", f"{access.COOKIE}={CODE}")]))[0] == 401, (
        "the raw code is not the cookie"
    )


def test_the_right_cookie_gets_through(gate):
    assert call(gate, scope(headers=GOOD))[0] == 200
    assert call(gate, scope(headers=GOOD + [("x-forwarded-for", "198.51.100.7")]))[0] == 200


def test_entering_with_the_right_code_sets_a_cookie_that_works(gate):
    status, headers = call(gate, enter(CODE))
    assert status == 303 and headers[b"location"] == b"/client/"
    cookie = headers[b"set-cookie"].decode()
    assert "HttpOnly" in cookie and "SameSite=Lax" in cookie and CODE not in cookie
    assert call(gate, scope(headers=[("cookie", cookie.split(";")[0])]))[0] == 200


def test_the_cookie_is_marked_secure_behind_https(gate):
    sc = enter(CODE)
    sc["headers"].append((b"x-forwarded-proto", b"https"))
    _, headers = call(gate, sc)
    assert "Secure" in headers[b"set-cookie"].decode()


@pytest.mark.parametrize(
    "query",
    [b"", b"code=", b"code=wrong", b"code=" + CODE.encode() + b"x", b"other=" + CODE.encode()],
)
def test_entering_with_the_wrong_code_is_refused(gate, query):
    status, headers = call(gate, scope("/enter", method="GET", query=query))
    assert status == 403 and b"set-cookie" not in headers


def test_guessing_is_paused_after_too_many_wrong_codes(tmp_path):
    clock = [0.0]
    gate = AccessGate(
        ok_app, CODE, cap=3, counter=CallCounter(tmp_path / "c.json"), now=lambda: clock[0]
    )
    for _ in range(access.MAX_BAD_CODES):
        assert call(gate, enter("guess"))[0] == 403
    assert call(gate, enter(CODE))[0] == 429, "even the right code waits"
    clock[0] += access.WINDOW_SECONDS + 1
    assert call(gate, enter(CODE))[0] == 303


# ---- the daily cap ----------------------------------------------------------------------------
def test_only_new_calls_are_counted_and_the_cap_stops_them(gate):
    assert call(gate, scope("/client/", method="GET", headers=GOOD))[0] == 200
    assert call(gate, scope("/api/offer", method="PATCH", headers=GOOD))[0] == 200, (
        "renegotiating is not a new call"
    )
    assert gate.counter.count() == 0
    for _ in range(3):
        assert call(gate, scope("/api/offer", headers=GOOD))[0] == 200
    assert call(gate, scope("/api/offer", headers=GOOD))[0] == 429
    assert call(gate, scope("/sessions/abc/api/offer", headers=GOOD))[0] == 429, (
        "the per-session route counts too"
    )
    assert call(gate, scope("/client/", method="GET", headers=GOOD))[0] == 200, (
        "the page itself still loads"
    )


def test_the_count_survives_a_restart_and_resets_each_day(tmp_path):
    day = ["2026-11-28"]
    path = tmp_path / "c.json"
    first = CallCounter(path, today=lambda: day[0])
    assert first.take(2) and first.take(2) and not first.take(2)
    assert CallCounter(path, today=lambda: day[0]).count() == 2, "a new process sees the same count"
    day[0] = "2026-11-29"
    assert CallCounter(path, today=lambda: day[0]).count() == 0
    assert CallCounter(path, today=lambda: day[0]).take(2)


def test_a_damaged_counter_file_starts_over(tmp_path):
    path = tmp_path / "c.json"
    path.write_text("not json")
    assert CallCounter(path).take(1)


def test_a_cap_of_zero_accepts_no_calls(tmp_path):
    assert not CallCounter(tmp_path / "c.json").take(0)


# ---- switching it on --------------------------------------------------------------------------
class FakeApp:
    def __init__(self):
        self.added = []

    def add_middleware(self, cls, **kw):
        self.added.append((cls, kw))


def test_it_is_off_unless_a_code_is_set(monkeypatch):
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    app = FakeApp()
    assert access.install(app) is False and app.added == []


def test_it_is_installed_with_the_cap_from_the_environment(monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", CODE)
    monkeypatch.setenv("DAILY_CALL_CAP", "7")
    app = FakeApp()
    assert access.install(app) is True
    assert app.added == [(AccessGate, {"code": CODE, "cap": 7})]


def test_a_short_code_is_refused(monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "short")
    with pytest.raises(RuntimeError, match="at least 8"):
        access.install(FakeApp())
