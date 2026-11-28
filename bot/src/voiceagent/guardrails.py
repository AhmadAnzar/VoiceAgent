"""Deterministic emergency guardrail.

Runs between STT and the LLM so an emergency phrase never depends on the model
behaving. On a match it speaks a fixed safety message, flags the call, and swallows
the transcript so the LLM does not answer it with medical advice.

Design choices:
- Err towards flagging real emergencies, but not on ordinary clinic traffic. Bare "severe
  pain" is deliberately NOT a trigger: a dental clinic hears "severe tooth pain" daily, and
  telling that caller to dial 112 would be wrong. Chest, breathing, bleeding, consciousness,
  stroke, poisoning, overdose and self-harm are.
- Text is normalised first (curly apostrophes, case, spacing) because speech-to-text output
  varies.
- Hindi and Kannada terms are included for when those languages are enabled. They are matched
  without word boundaries (which do not work in Indic scripts). A native speaker should review
  and extend these lists before real use.
"""

import re
import unicodedata

from loguru import logger
from pipecat.frames.frames import Frame, TranscriptionFrame, TTSSpeakFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor

from .languages import ENGLISH, LanguageState, script_language

_ENGLISH = re.compile(
    r"""\b(
        # chest / heart
        (my|his|her|their|the)\s+chest\s+(hurts|is\s+hurting|is\s+tight|feels\s+tight)|
        chest\s+(pain|tightness|pressure|discomfort)|heart\s+attack|cardiac\s+arrest|
        # breathing
        (can'?t|cannot|can\s+not|unable\s+to|couldn'?t)\s+(breathe|breath)|
        (difficulty|trouble|struggling|shortness\s+of|short\s+of)\s+(in\s+|with\s+|of\s+)?breath(ing)?|
        (not|stopped|stops)\s+breathing|gasping|
        # bleeding
        (heavy|severe|excessive|profuse|uncontrolled|a\s+lot\s+of)\s+bleeding|
        bleeding\s+(heavily|badly|a\s+lot|profusely|won'?t\s+stop|will\s+not\s+stop|is\s+not\s+stopping)|
        won'?t\s+stop\s+bleeding|bleeding\s+out|coughing\s+(up\s+)?blood|vomiting\s+blood|
        # consciousness / neuro
        unconscious|unresponsive|passed\s+out|passing\s+out|collapsed|seizure|convulsion|
        (having|think\s+(it'?s|it\s+is|he\s+has|she\s+has|he\s+is\s+having|she\s+is\s+having)|suspect(ed)?|possible)\s+(a\s+)?stroke(?!\s+of\b)|
        stroke\s+symptoms|face\s+(is\s+)?drooping|slurred\s+speech|
        # poisoning / overdose
        overdos(e|ed|ing)|poisoning|(swallowed|drank|ate|ingested|took)\s+(\w+\s+){0,3}poison|
        (swallowed|drank|ate|ingested)\s+(\w+\s+){0,3}(bleach|pesticide|cleaning\s+fluid|kerosene|phenyl)|
        # airway / allergy
        choking|choked|anaphyla\w+|severe\s+allergic|throat\s+(is\s+)?(closing|swelling)|
        # self-harm
        suicid(e|al)|kill\s+(myself|himself|herself)|want\s+to\s+die|end\s+(my|his|her)\s+life|
        hurt(ing)?\s+myself|self[-\s]?harm
    )\b""",
    re.IGNORECASE | re.VERBOSE,
)

# Hindi (Devanagari) and Kannada. Substring matches; no \b in Indic scripts.
_INDIC_TERMS = [
    # Hindi
    "सीने में दर्द",
    "सीने मे दर्द",
    "छाती में दर्द",
    "दिल का दौरा",
    "सांस नहीं",
    "साँस नहीं",
    "सांस लेने में तकलीफ",
    "सांस लेने में दिक्कत",
    "साँस लेने में तकलीफ",
    "बेहोश",
    "खून बह",
    "खून बंद नहीं",
    "दौरा पड़",
    "लकवा",
    "ज़हर",
    "जहर",
    "ज़्यादा गोलियां",
    "आत्महत्या",
    "मरना चाहता",
    "मरना चाहती",
    # Kannada
    "ಎದೆ ನೋವು",
    "ಹೃದಯಾಘಾತ",
    "ಉಸಿರಾಡಲು",
    "ಉಸಿರಾಟದ ತೊಂದರೆ",
    "ಪ್ರಜ್ಞೆ ತಪ್ಪ",
    "ರಕ್ತಸ್ರಾವ",
    "ರಕ್ತ ನಿಲ್ಲ",
    "ಫಿಟ್ಸ್",
    "ವಿಷ ",
    "ಆತ್ಮಹತ್ಯೆ",
    "ಸಾಯಬೇಕು",
]


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("`", "'")
    return re.sub(r"\s+", " ", text).strip()


def is_emergency(text: str) -> bool:
    t = _normalise(text)
    if _ENGLISH.search(t):
        return True
    return any(term in t for term in _INDIC_TERMS)


class EmergencyGuardrail(FrameProcessor):
    """Place after STT, before the user context aggregator.

    `on_emergency(text)` is awaited with the caller's words so the call log can record them,
    since the swallowed transcript never reaches the LLM context.

    The warning is spoken in the language the caller used (judged by script), or the call's
    current language. If that differs and languages can be switched, speech is switched first,
    in order, so the warning is spoken in the right voice.
    """

    def __init__(self, on_emergency=None, language: LanguageState | None = None, **kwargs):
        super().__init__(**kwargs)
        self._on_emergency = on_emergency
        self._language = language

    async def _warning_for(self, text: str) -> str:
        state = self._language
        if state is None or not state.enabled:
            return ENGLISH.emergency
        spoken = script_language(text)
        if spoken and spoken != state.current.code:
            await state.switch(spoken, push_tts=self.push_frame)
        return state.current.emergency

    async def process_frame(self, frame: Frame, direction: FrameDirection):
        await super().process_frame(frame, direction)
        if (
            direction == FrameDirection.DOWNSTREAM
            and isinstance(frame, TranscriptionFrame)
            and is_emergency(frame.text)
        ):
            logger.warning(f"EMERGENCY phrase detected: {frame.text!r}")
            if self._on_emergency:
                await self._on_emergency(frame.text)
            await self.push_frame(TTSSpeakFrame(await self._warning_for(frame.text)))
            return  # swallow: the LLM must not answer an emergency
        await self.push_frame(frame, direction)
