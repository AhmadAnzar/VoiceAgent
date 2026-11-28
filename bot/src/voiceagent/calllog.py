"""Per-call recording: latency, outcome and transcript, posted to the n8n call-log webhook.

The bot only collects the facts. Writing the `calls` row (and the LLM-written summary) is an
n8n workflow, so the same pipeline can be reused by other channels later.
"""

import json
import os
import statistics
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
from loguru import logger

# Highest-priority outcome first.
_OUTCOME_BY_TOOL = [
    ("book_appointment", "booked"),
    ("cancel_appointment", "cancelled"),
    ("request_callback", "callback"),
    ("search_clinic_docs", "faq"),
    ("find_slots", "availability"),
]


# What a successful result of each tool must contain. A failure from n8n arrives as plain text
# such as "NodeOperationError: slot_unavailable ...", which contains none of these.
_SUCCESS_MARKER = {
    "book_appointment": '"appointment_id"',
    "cancel_appointment": '"cancelled"',
    "request_callback": '"callback_id"',
}


def tool_succeeded(name: str, body: str) -> bool:
    """True only if the tool result positively looks like a success."""
    body = body.strip()
    if not body or "NodeOperationError" in body:
        return False
    marker = _SUCCESS_MARKER.get(name)
    if marker:
        return marker in body
    return body[:1] in ("[", "{") and '"error"' not in body[:200].lower()


def _text(content) -> str:
    """Flatten an LLM message `content` (string or list of parts) to plain text."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def percentile(values: list[float], pct: int) -> int | None:
    """Percentile in whole milliseconds, or None when there are no measurements."""
    if not values:
        return None
    if len(values) == 1:
        return round(values[0] * 1000)
    cuts = statistics.quantiles(values, n=100, method="inclusive")
    return round(cuts[pct - 1] * 1000)


class CallRecorder:
    def __init__(self) -> None:
        self.started_at = datetime.now(UTC)
        self._t0 = time.monotonic()
        self.latencies_s: list[float] = []  # caller stopped speaking -> bot started speaking
        self.emergency = False
        self.emergency_utterances: list[str] = []

    async def record_emergency(self, text: str) -> None:
        """Called by the guardrail. The phrase never reaches the LLM, so it is kept here."""
        self.emergency = True
        self.emergency_utterances.append(text)

    def add_latency(self, seconds: float) -> None:
        self.latencies_s.append(seconds)

    def build_payload(self, messages: Sequence[Any]) -> dict:
        """Turn the final LLM context into the call-log payload."""
        lines: list[str] = []
        calls: dict[str, str] = {}  # tool_call_id -> tool name
        ok_tools: set[str] = set()
        user_turns = 0
        for m in messages:
            if not isinstance(m, dict):  # provider-specific message objects carry no transcript
                continue
            role = m.get("role")
            if role in ("system", "developer"):
                continue
            if role == "user":
                user_turns += 1
                lines.append(f"Caller: {_text(m.get('content')).strip()}")
            elif role == "assistant":
                for tc in m.get("tool_calls") or []:
                    calls[tc.get("id", "")] = tc.get("function", {}).get("name", "")
                said = _text(m.get("content")).strip()
                if said:
                    lines.append(f"Receptionist: {said}")
            elif role == "tool":
                name = calls.get(m.get("tool_call_id", ""), "")
                if name and tool_succeeded(name, _text(m.get("content"))):
                    ok_tools.add(name)

        for said in self.emergency_utterances:
            lines.append(f"Caller (emergency phrase, not sent to the assistant): {said.strip()}")

        if self.emergency:
            outcome = "emergency"
        else:
            outcome = next((o for t, o in _OUTCOME_BY_TOOL if t in ok_tools), None)
            if outcome is None:
                outcome = "other" if user_turns else "dropped"

        return {
            "started_at": self.started_at.isoformat(),
            "duration_s": round(time.monotonic() - self._t0),
            "outcome": outcome,
            "transcript": "\n".join(lines),
            "turns": user_turns + len(self.emergency_utterances),
            "latency_ms_p50": percentile(self.latencies_s, 50),
            "latency_ms_p95": percentile(self.latencies_s, 95),
        }

    async def send(self, payload: dict) -> None:
        url = os.getenv("N8N_CALL_LOG_URL")
        if not url:
            logger.info(f"Call log (N8N_CALL_LOG_URL not set): {json.dumps(payload)[:300]}")
            return
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(
                    url,
                    json=payload,
                    headers={"Authorization": f"Bearer {os.getenv('N8N_MCP_TOKEN', '')}"},
                )
            logger.info(f"Call log sent to n8n: HTTP {r.status_code}, outcome={payload['outcome']}")
        except Exception as e:
            logger.error(f"Could not send call log to n8n: {e!r}")
