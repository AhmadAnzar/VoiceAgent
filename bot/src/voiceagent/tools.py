"""The assistant's tools: n8n workflows exposed over MCP, and the filler spoken while one runs."""

import asyncio
import random
import time

from loguru import logger
from mcp.client.session_group import StreamableHttpParameters
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.services.mcp_service import MCPClient

from .config import optional, tool_filler_enabled
from .languages import ENGLISH, SET_LANGUAGE_NAME, LanguageState

LOAD_TIMEOUT_SECONDS = 10
FILLER_COOLDOWN_SECONDS = 4.0


async def load_tools():
    """The tool schemas from the n8n MCP server, or None if it is not configured or unreachable.

    A bot with no tools can still talk, so a failure here is logged and the call carries on.
    The connection is closed by Pipecat when the pipeline is torn down.
    """
    url = optional("N8N_MCP_URL", "")
    if not url:
        return None
    try:
        client = MCPClient(
            server_params=StreamableHttpParameters(
                url=url,
                headers={"Authorization": f"Bearer {optional('N8N_MCP_TOKEN', '')}"},
            ),
        )
        tools = await asyncio.wait_for(client.tools(), timeout=LOAD_TIMEOUT_SECONDS)
        logger.info(f"Loaded {len(tools.standard_tools)} tools from n8n MCP")
        return tools
    except Exception as e:
        logger.error(f"Could not load n8n MCP tools, continuing without them: {e!r}")
        return None


def enable_tool_filler(llm, tts, language: LanguageState | None = None) -> None:
    """Speak a short filler the moment a tool call starts, so a tool turn is not silent.

    A second call in the same turn (or parallel calls) must not repeat it, hence the cooldown.
    Turn it off with TOOL_FILLER=off, for example to measure the true time to an answer.
    """
    if not tool_filler_enabled():
        return
    last = [0.0]

    @llm.event_handler("on_function_calls_started")
    async def on_function_calls_started(service, function_calls):
        if function_calls and all(
            getattr(c, "function_name", None) == SET_LANGUAGE_NAME for c in function_calls
        ):
            return  # changing language is instant: no filler
        now = time.monotonic()
        if now - last[0] < FILLER_COOLDOWN_SECONDS:
            return
        last[0] = now
        fillers = (language.current if language else ENGLISH).fillers
        filler = random.choice(fillers)  # noqa: S311 - picks a phrase, not a secret
        await tts.queue_frame(TTSSpeakFrame(filler, append_to_context=False))
