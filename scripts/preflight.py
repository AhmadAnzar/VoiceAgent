"""Preflight check: is everything a voice call depends on up and working?

    cd bot/server && uv run python ../../scripts/preflight.py

Reads bot/server/.env itself and never prints a secret. Exit code 1 if anything FAILs.
WARN means the call may still work but something is off (e.g. the bot is not running yet).
"""

import asyncio
import os
import sys
from pathlib import Path

import httpx
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
ENV = {k: v for k, v in dotenv_values(ROOT / "bot" / "server" / ".env").items() if v}
N8N = "http://localhost:5678"
results: list[tuple[str, str, str]] = []


def record(status: str, name: str, detail: str = "") -> None:
    results.append((status, name, detail))
    print(f"[{status:<4}] {name}" + (f"  -  {detail}" if detail else ""))


def need(*keys: str) -> bool:
    missing = [k for k in keys if k not in ENV]
    if missing:
        record("FAIL", "bot/server/.env", f"missing {', '.join(missing)}")
    return not missing


async def main() -> int:
    async with httpx.AsyncClient(timeout=15) as http:
        # --- n8n and webhook security -------------------------------------------------------
        try:
            r = await http.get(f"{N8N}/healthz")
            record("PASS" if r.status_code == 200 else "FAIL", "n8n is up", f"HTTP {r.status_code}")
        except Exception as e:
            record("FAIL", "n8n is up", f"cannot reach {N8N}: {e.__class__.__name__}. Is Docker running?")
            return finish()

        for path, method in (("ingest-doc", "POST"), ("call-log", "POST"), ("sync-docs", "POST"), ("dashboard-data", "GET")):
            try:
                r = await http.request(method, f"{N8N}/webhook/{path}")
                ok = r.status_code == 403
                record("PASS" if ok else "FAIL", f"webhook /{path} rejects unauthenticated calls", f"HTTP {r.status_code}")
            except Exception as e:
                record("FAIL", f"webhook /{path}", e.__class__.__name__)

        if need("DASHBOARD_KEY"):
            r = await http.get(f"{N8N}/webhook/dashboard-data", headers={"Authorization": f"Bearer {ENV['DASHBOARD_KEY']}"})
            if r.status_code == 200:
                d = r.json()
                record("PASS", "dashboard API and database", f"clinic '{d.get('clinic')}', {d['stats']['calls']} calls in the last 7 days")
            else:
                record("FAIL", "dashboard API and database", f"HTTP {r.status_code}")

        # --- MCP tools -----------------------------------------------------------------------
        if need("N8N_MCP_URL", "N8N_MCP_TOKEN"):
            try:
                from mcp.client.session_group import StreamableHttpParameters
                from pipecat.services.mcp_service import MCPClient

                mcp = MCPClient(
                    server_params=StreamableHttpParameters(
                        url=ENV["N8N_MCP_URL"], headers={"Authorization": f"Bearer {ENV['N8N_MCP_TOKEN']}"}
                    )
                )
                tools = await asyncio.wait_for(mcp.tools(), timeout=15)
                names = sorted(t.name for t in tools.standard_tools)
                await mcp.close()
                expected = {"find_slots", "book_appointment", "list_my_appointments", "cancel_appointment", "reschedule_appointment", "request_callback", "search_clinic_docs", "log_unanswered_question"}
                gone = expected - set(names)
                record("PASS" if not gone else "FAIL", "MCP tools", f"{len(names)} tools" + (f"; missing {sorted(gone)}" if gone else ""))
            except Exception as e:
                record("FAIL", "MCP tools", f"{e.__class__.__name__}: {str(e)[:120]}")

        # --- knowledge base ------------------------------------------------------------------
        try:
            r = await http.get("http://localhost:11434/api/tags")
            models = [m["name"] for m in r.json().get("models", [])]
            ok = any(m.startswith("nomic-embed-text") for m in models)
            record("PASS" if ok else "FAIL", "Ollama embedding model", "nomic-embed-text ready" if ok else "run: docker exec infra-ollama-1 ollama pull nomic-embed-text")
        except Exception as e:
            record("FAIL", "Ollama embedding model", e.__class__.__name__)

        # --- providers -----------------------------------------------------------------------
        if need("GROQ_API_KEY", "GROQ_MODEL"):
            r = await http.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {ENV['GROQ_API_KEY']}"},
                json={"model": ENV["GROQ_MODEL"], "messages": [{"role": "user", "content": "Say hi"}], "max_tokens": 5},
            )
            if r.status_code == 200:
                left = r.headers.get("x-ratelimit-remaining-tokens", "?")
                record("PASS", f"Groq LLM ({ENV['GROQ_MODEL']})", f"works; {left} tokens left this minute (the daily limit is not shown here)")
            elif r.status_code == 429:
                msg = r.json().get("error", {}).get("message", "")
                record("FAIL", f"Groq LLM ({ENV['GROQ_MODEL']})", "rate limited: " + msg[:140])
            else:
                record("FAIL", f"Groq LLM ({ENV['GROQ_MODEL']})", f"HTTP {r.status_code}")

        stt = os.getenv("STT_PROVIDER") or ENV.get("STT_PROVIDER") or ENV.get("VOICE_PROVIDER", "groq")
        tts = os.getenv("TTS_PROVIDER") or ENV.get("TTS_PROVIDER") or ENV.get("VOICE_PROVIDER", "groq")
        record("INFO", "speech providers in .env", f"speech-to-text={stt}, text-to-speech={tts}")
        if tts == "groq":
            record("WARN", "Groq text-to-speech daily limit", "free tier allows only ~100 requests/day; use TTS_PROVIDER=sarvam for a real test or the Loom")
        if "sarvam" in (stt, tts):
            record("INFO", "Sarvam credits", "not checked (the API has no free status call); see the Billing page")

        if need("TELEGRAM_BOT_TOKEN"):
            r = await http.get(f"https://api.telegram.org/bot{ENV['TELEGRAM_BOT_TOKEN']}/getMe")
            record("PASS" if r.status_code == 200 and r.json().get("ok") else "FAIL", "Telegram alert bot", f"@{r.json().get('result', {}).get('username')}" if r.status_code == 200 else f"HTTP {r.status_code}")

        # --- the bot itself ------------------------------------------------------------------
        try:
            r = await http.get("http://localhost:7860/client/")
            record("PASS" if r.status_code == 200 else "WARN", "bot server", "http://localhost:7860/client/")
        except Exception:
            record("WARN", "bot server not running", "start it: cd bot/server && uv run bot.py")

    return finish()


def finish() -> int:
    fails = sum(1 for s, _, _ in results if s == "FAIL")
    warns = sum(1 for s, _, _ in results if s == "WARN")
    print(f"\n{'READY' if not fails else 'NOT READY'}: {fails} failed, {warns} warnings")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
