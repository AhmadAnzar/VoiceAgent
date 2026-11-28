"""Watching a call: how fast the assistant replies, and what to say when something breaks."""

import time

from loguru import logger
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.observers.error_observer import ErrorObserver
from pipecat.observers.user_bot_latency_observer import UserBotLatencyObserver

from .calllog import CallRecorder
from .languages import ENGLISH, LanguageState

APOLOGY_COOLDOWN_SECONDS = 20.0


def build_observers(recorder: CallRecorder, tts, language: LanguageState | None = None):
    """Returns (latency_observer, error_observer), already wired to the recorder and the voice."""
    latency = UserBotLatencyObserver()
    errors = ErrorObserver()
    last_apology = [0.0]

    @latency.event_handler("on_latency_measured")
    async def on_latency_measured(observer, latency_seconds):
        recorder.add_latency(latency_seconds)
        logger.info(f"Voice-to-voice latency: {latency_seconds * 1000:.0f} ms")

    @latency.event_handler("on_latency_breakdown")
    async def on_latency_breakdown(observer, breakdown):
        for line in breakdown.turn_contribution_lines():
            logger.info(f"Latency breakdown | {line}")

    @errors.event_handler("on_error")
    async def on_error(observer, event):
        logger.error(
            f"Pipeline error from {event.processor} ({event.category}): {event.message[:200]}"
        )
        if "TTS" in event.processor:
            return  # if speech output itself is failing, an apology could not be spoken
        now = time.monotonic()
        if now - last_apology[0] < APOLOGY_COOLDOWN_SECONDS:
            return  # one apology per outage, not one per failed request
        last_apology[0] = now
        await tts.queue_frame(
            TTSSpeakFrame(
                (language.current if language else ENGLISH).apology, append_to_context=False
            )
        )

    return latency, errors
