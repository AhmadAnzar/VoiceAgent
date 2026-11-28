"""Keeps strangers off a publicly reachable bot, and caps how many calls a day it will take.

Off unless ACCESS_CODE is set, and it never affects the machine the bot runs on: a request that
arrives directly on loopback, with no proxy headers, is trusted (so local use and the evals are
unchanged). A request that arrives through a tunnel or proxy must either carry the access cookie or
visit /enter?code=... first, which sets it. The cookie is a keyed hash of the code, so it never reveals
the code. The cookie is sent only to the site that set it, so a widget on another website cannot use it;
host the website and the bot under one registrable domain (for example www.example.me and voice.example.me).

DAILY_CALL_CAP (default 50) limits new calls per day (India time) for gated traffic. New calls are
counted at POST .../api/offer; the count survives restarts in logs/call_counter.json.

Limits worth knowing: this stops casual misuse, not a determined attacker with the link and the code;
and the voice media itself flows over WebRTC, which is only set up through the gated offer request.
"""

import hashlib
import hmac
import json
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

from .config import optional

COOKIE = "vr_access"
ENTER_PATH = "/enter"
FORWARDING_HEADERS = (
    b"x-forwarded-for",
    b"forwarded",
    b"cf-connecting-ip",
    b"x-real-ip",
    b"x-forwarded-host",
)
LOOPBACK = {"127.0.0.1", "::1", "localhost"}
MAX_BAD_CODES = 20  # wrong codes in WINDOW_SECONDS, across all visitors, before /enter pauses
WINDOW_SECONDS = 600
COUNTER_FILE = Path(__file__).resolve().parents[3] / "logs" / "call_counter.json"


def cookie_value(code: str) -> str:
    return hmac.new(code.encode(), b"voiceagent-access", hashlib.sha256).hexdigest()


def is_local_direct(scope) -> bool:
    """True for a request that reached the bot directly on this machine, not via a tunnel or proxy."""
    client = scope.get("client")
    if not client or client[0] not in LOOPBACK:
        return False
    return not any(name in FORWARDING_HEADERS for name, _ in scope.get("headers", []))


def cookies_of(scope) -> dict[str, str]:
    for name, value in scope.get("headers", []):
        if name == b"cookie":
            pairs = (part.strip().partition("=") for part in value.decode("latin-1").split(";"))
            return {k: v for k, _, v in pairs if k}
    return {}


class CallCounter:
    """New calls per India-time day, kept in a small file so a restart does not reset the cap."""

    def __init__(self, path: Path = COUNTER_FILE, today=None):
        self.path = path
        self._today = today or (lambda: datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat())

    def _read(self) -> dict:
        try:
            data = json.loads(self.path.read_text())
            if data.get("day") == self._today() and isinstance(data.get("count"), int):
                return data
        except (OSError, ValueError):
            pass
        return {"day": self._today(), "count": 0}

    def count(self) -> int:
        return self._read()["count"]

    def take(self, cap: int) -> bool:
        """Count one new call if the cap allows it. A cap of 0 or less means no calls are accepted."""
        data = self._read()
        if data["count"] >= cap:
            return False
        data["count"] += 1
        try:
            self.path.parent.mkdir(exist_ok=True)
            self.path.write_text(json.dumps(data))
        except OSError:
            pass  # not being able to record it must not stop a call
        return True


class AccessGate:
    """ASGI middleware: the access code and the daily call cap for traffic that is not local."""

    def __init__(
        self, app, code: str, cap: int, counter: CallCounter | None = None, now=time.monotonic
    ):
        self.app = app
        self.code = code
        self.cookie = cookie_value(code)
        self.cap = cap
        self.counter = counter or CallCounter()
        self._now = now
        self._bad: list[float] = []

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or is_local_direct(scope):
            return await self.app(scope, receive, send)

        path = scope.get("path", "")
        if scope["type"] == "http" and path == ENTER_PATH:
            return await self._enter(scope, send)

        if not hmac.compare_digest(cookies_of(scope).get(COOKIE, ""), self.cookie):
            return await self._deny(
                scope, send, 401, "This assistant is private. Open the link you were given."
            )

        if scope["type"] == "http" and scope["method"] == "POST" and path.endswith("/api/offer"):
            if not self.counter.take(self.cap):
                return await self._deny(
                    scope,
                    send,
                    429,
                    "The assistant has reached today's call limit. Please try tomorrow.",
                )
        return await self.app(scope, receive, send)

    async def _enter(self, scope, send):
        now = self._now()
        self._bad = [t for t in self._bad if now - t < WINDOW_SECONDS]
        if len(self._bad) >= MAX_BAD_CODES:
            return await self._deny(
                scope, send, 429, "Too many wrong codes. Try again in a few minutes."
            )
        given = parse_qs(scope.get("query_string", b"").decode("latin-1")).get("code", [""])[0]
        if not hmac.compare_digest(given.encode(), self.code.encode()):
            self._bad.append(now)
            return await self._deny(scope, send, 403, "That code is not right.")
        secure = (
            "; Secure"
            if dict(scope.get("headers", [])).get(b"x-forwarded-proto") == b"https"
            else ""
        )
        cookie = f"{COOKIE}={self.cookie}; Path=/; HttpOnly; SameSite=Lax; Max-Age=86400{secure}"
        await send(
            {
                "type": "http.response.start",
                "status": 303,
                "headers": [
                    (b"location", b"/client/"),
                    (b"set-cookie", cookie.encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": b""})

    @staticmethod
    async def _deny(scope, send, status: int, message: str):
        if scope["type"] == "websocket":
            return await send({"type": "websocket.close", "code": 1008})
        body = f'<!doctype html><meta charset=utf-8><title>{status}</title><p style="font:16px system-ui;margin:2em">{message}</p>'.encode()
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"text/html; charset=utf-8"),
                    (b"content-length", str(len(body)).encode()),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def install(app) -> bool:
    """Add the gate to the runner's app when ACCESS_CODE is set. Returns whether it was added."""
    code = optional("ACCESS_CODE", "")
    if not code:
        return False
    if len(code) < 8:
        raise RuntimeError("ACCESS_CODE must be at least 8 characters")
    cap = int(optional("DAILY_CALL_CAP", "50"))
    app.add_middleware(AccessGate, code=code, cap=cap)
    return True
