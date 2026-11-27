"""Deterministic emergency guardrail.

Runs between STT and the LLM so an emergency phrase never depends on the model
behaving. On a match it speaks a fixed safety message, flags the call, and swallows
the transcript so the LLM does not answer it with medical advice.
"""

import re

from loguru import logger
from pipecat.frames.frames import Frame, TranscriptionFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

# English first; Hindi/Kannada terms get added when those languages are enabled.
EMERGENCY_PATTERN = re.compile(
    r"""\b(
        chest\s+(pain|tightness|pressure)|heart\s+attack|
        (can'?t|cannot|can\s+not|unable\s+to)\s+breathe|
        (difficulty|trouble|shortness\s+of)\s+(in\s+)?breathing|not\s+breathing|
        (heavy|severe|excessive|a\s+lot\s+of|won'?t\s+stop)\s+bleeding|bleeding\s+(heavily|a\s+lot|badly)|
        unconscious|passed\s+out|fainted|seizure|convulsion|stroke|
        overdose|poison(ed|ing)?|choking|suicid(e|al)|want\s+to\s+die|
        severe\s+(pain|allergic)|anaphyla\w+
    )\b""",
    re.IGNORECASE | re.VERBOSE,
)

EMERGENCY_MESSAGE = (
    "This sounds like an emergency. Please call one one two right now, or go to the "
    "nearest emergency room. I can't help with emergencies, and the clinic has been alerted."
)


def is_emergency(text: str) -> bool:
    return bool(EMERGENCY_PATTERN.search(text))


class EmergencyGuardrail(FrameProcessor):
    """Place after STT, before the user context aggregator."""

    def __init__(self, on_emergency=None, **kwargs):
        super().__init__(**kwargs)
        self._on_emergency = on_emergency
        self.flagged = False

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if (
            direction == FrameDirection.DOWNSTREAM
            and isinstance(frame, TranscriptionFrame)
            and is_emergency(frame.text)
        ):
            logger.warning(f"EMERGENCY phrase detected: {frame.text!r}")
            self.flagged = True
            if self._on_emergency:
                await self._on_emergency(frame.text)
            await self.push_frame(TTSSpeakFrame(EMERGENCY_MESSAGE))
            return  # swallow: the LLM must not answer an emergency
        await self.push_frame(frame, direction)
