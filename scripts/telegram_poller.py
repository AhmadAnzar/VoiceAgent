"""Carries patients' Telegram messages to n8n.

Telegram delivers messages either by pushing them to a public https address or by being asked for
them (getUpdates). A laptop has no public address, so this script asks, and forwards each message
to the n8n "Patient Reminders" workflow, which decides the reply and sends it.

    cd bot && uv run python ../scripts/telegram_poller.py

Settings come from bot/.env: TELEGRAM_BOT_TOKEN, N8N_MCP_TOKEN, and optionally
N8N_TELEGRAM_URL (default http://localhost:5678/webhook/telegram-message). The position reached is
kept in logs/telegram_offset.txt so a restart does not replay old messages.
"""

import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
OFFSET_FILE = ROOT / "logs" / "telegram_offset.txt"
LONG_POLL_SECONDS = 25


def read_offset() -> int:
    try:
        return int(OFFSET_FILE.read_text().strip())
    except (OSError, ValueError):
        return 0


def write_offset(value: int) -> None:
    OFFSET_FILE.parent.mkdir(exist_ok=True)
    OFFSET_FILE.write_text(str(value))


def messages_from(updates: list[dict]) -> list[tuple[int, int, str]]:
    """(update_id, chat_id, text) for each plain text message in a getUpdates reply."""
    found = []
    for u in updates:
        msg = u.get("message") or {}
        text, chat = msg.get("text"), (msg.get("chat") or {}).get("id")
        if isinstance(u.get("update_id"), int) and isinstance(chat, int) and isinstance(text, str):
            found.append((u["update_id"], chat, text[:200]))
    return found


def main() -> int:
    load_dotenv(ROOT / "bot" / ".env")
    token, key = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("N8N_MCP_TOKEN")
    url = os.getenv("N8N_TELEGRAM_URL", "http://localhost:5678/webhook/telegram-message")
    if not token or not key:
        print("Set TELEGRAM_BOT_TOKEN and N8N_MCP_TOKEN in bot/.env", file=sys.stderr)
        return 1
    api = f"https://api.telegram.org/bot{token}"
    offset = read_offset()
    print(f"Polling Telegram (from update {offset}); forwarding to {url}. Ctrl+C to stop.", flush=True)
    with httpx.Client(timeout=LONG_POLL_SECONDS + 10) as http:
        while True:
            try:
                r = http.get(f"{api}/getUpdates", params={"offset": offset, "timeout": LONG_POLL_SECONDS, "allowed_updates": '["message"]'})
                r.raise_for_status()
                updates = r.json().get("result", [])
                for update_id, chat_id, text in messages_from(updates):
                    # the offset moves past a message only after n8n accepted it, so none is lost
                    http.post(url, json={"chat_id": chat_id, "text": text}, headers={"Authorization": f"Bearer {key}"}).raise_for_status()
                    offset = update_id + 1
                    write_offset(offset)
                for u in updates:  # updates with nothing to forward (edits, photos) are skipped over
                    if isinstance(u.get("update_id"), int) and u["update_id"] >= offset:
                        offset = u["update_id"] + 1
                        write_offset(offset)
            except KeyboardInterrupt:
                return 0
            except httpx.HTTPError as e:
                # never print the request URL: for Telegram it contains the bot token
                print(f"Telegram or n8n not reachable ({type(e).__name__}); retrying in 5 s", file=sys.stderr, flush=True)
                time.sleep(5)


if __name__ == "__main__":
    sys.exit(main())
