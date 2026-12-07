"""Serves the patient call page (bot/web/call) and makes it the front page of the bot.

Pipecat's runner already serves its own developer client at /client/. That one stays, as a fallback for
debugging, but visitors land on /call/, which is made for patients: a clear call screen, live captions,
and plain messages when something goes wrong. The page is static files with no build step.
"""

from pathlib import Path

from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

WEB_DIR = Path(__file__).resolve().parents[2] / "web" / "call"
CALL_PATH = "/call"


class CallPageFiles(StaticFiles):
    """Static files that are always revalidated, so an edit shows up on the next load."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response


def install(app) -> bool:
    """Mount the call page and point / at it. Returns whether the page was found."""
    if not WEB_DIR.is_dir():
        return False
    app.mount(CALL_PATH, CallPageFiles(directory=WEB_DIR, html=True), name="call-page")

    # Registered before the runner adds its own "/" route (which goes to /client/), so this one wins.
    @app.get("/", include_in_schema=False)
    async def front_page():
        return RedirectResponse(url=f"{CALL_PATH}/")

    return True
