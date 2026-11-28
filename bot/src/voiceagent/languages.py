"""Languages: English, Hindi and Kannada.

A call starts in English (or CALL_LANGUAGE). The assistant can switch language mid-call when the
caller speaks or asks for another one: it calls the `set_language` tool, and speech recognition and
speech synthesis are re-pointed at the new language without ending the call.

Switching needs a speech service that supports these languages, so it is offered only when both
speech-to-text and text-to-speech are Sarvam. With any other stack the bot stays English-only.

EXPERIMENTAL: the Hindi and Kannada lines below were written without a native speaker. They need
review by one before being used with real callers.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from loguru import logger
from pipecat.adapters.llm.schemas.function_schema import FunctionSchema
from pipecat.frames.frames import Frame, STTUpdateSettingsFrame, TTSUpdateSettingsFrame
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language

from .config import optional, provider


@dataclass(frozen=True)
class CallLanguage:
    code: str  # the short code the model uses: en, hi, kn
    name: str
    speech: Language  # what the speech services are told
    fillers: tuple[str, ...]  # short phrases spoken while a tool runs
    apology: str  # spoken when the model or speech service fails
    emergency: str  # spoken, instead of the model, when an emergency phrase is heard


ENGLISH = CallLanguage(
    code="en",
    name="English",
    speech=Language.EN_IN,
    fillers=("One moment.", "Let me check.", "Sure, one second."),
    apology=(
        "Sorry, I'm having a technical problem. Please try again in a moment, "
        "or call the clinic directly."
    ),
    emergency=(
        "This sounds like an emergency. Please call one one two right now, or go to the "
        "nearest emergency room. I can't help with emergencies, and the clinic has been alerted."
    ),
)

HINDI = CallLanguage(
    code="hi",
    name="Hindi",
    speech=Language.HI_IN,
    fillers=("एक पल रुकिए।", "ज़रा देखते हैं।", "बस एक सेकंड।"),
    apology=(
        "माफ़ कीजिए, कुछ तकनीकी दिक्कत आ गई है। कृपया थोड़ी देर बाद फिर कोशिश करें, या सीधे क्लिनिक को फ़ोन करें।"
    ),
    emergency=(
        "यह एक आपातकालीन स्थिति लग रही है। कृपया अभी एक एक दो पर फ़ोन करें, या नज़दीकी "
        "इमरजेंसी रूम में जाएँ। आपातकाल में यहाँ से मदद नहीं मिल सकती, और क्लिनिक को सूचित कर दिया गया है।"
    ),
)

KANNADA = CallLanguage(
    code="kn",
    name="Kannada",
    speech=Language.KN_IN,
    fillers=("ಒಂದು ನಿಮಿಷ.", "ನೋಡೋಣ.", "ಒಂದು ಸೆಕೆಂಡ್."),
    apology=("ಕ್ಷಮಿಸಿ, ತಾಂತ್ರಿಕ ತೊಂದರೆ ಆಗಿದೆ. ದಯವಿಟ್ಟು ಸ್ವಲ್ಪ ಸಮಯದ ನಂತರ ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ, ಅಥವಾ ನೇರವಾಗಿ ಕ್ಲಿನಿಕ್‌ಗೆ ಕರೆ ಮಾಡಿ."),
    emergency=(
        "ಇದು ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಂತೆ ಕಾಣುತ್ತಿದೆ. ದಯವಿಟ್ಟು ಈಗಲೇ ಒಂದು ಒಂದು ಎರಡು ಗೆ ಕರೆ ಮಾಡಿ, "
        "ಅಥವಾ ಹತ್ತಿರದ ತುರ್ತು ವಿಭಾಗಕ್ಕೆ ಹೋಗಿ. ಇಲ್ಲಿಂದ ತುರ್ತು ಸಹಾಯ ಸಾಧ್ಯವಿಲ್ಲ, ಮತ್ತು ಕ್ಲಿನಿಕ್‌ಗೆ ತಿಳಿಸಲಾಗಿದೆ."
    ),
)

LANGUAGES: dict[str, CallLanguage] = {lang.code: lang for lang in (ENGLISH, HINDI, KANNADA)}


def switching_available() -> bool:
    """Whether languages can be switched: both speech stages must be Sarvam. LANGUAGE_SWITCHING=off disables."""
    if optional("LANGUAGE_SWITCHING", "on").lower() == "off":
        return False
    return provider("stt") == "sarvam" and provider("tts") == "sarvam"


def script_language(text: str) -> str | None:
    """The language a text is written in, judged by its script: 'hi', 'kn', or None (Latin, mixed, empty)."""
    devanagari = sum(1 for c in text if "ऀ" <= c <= "ॿ")
    kannada = sum(1 for c in text if "ಀ" <= c <= "೿")
    if not devanagari and not kannada:
        return None
    return "hi" if devanagari >= kannada else "kn"


class LanguageState:
    """The language of the current call, shared by the pieces that speak.

    `queue` puts frames at the head of the pipeline (set once the worker exists). Until it is set,
    or when switching is not available, the state never leaves its starting language.
    """

    def __init__(self, enabled: bool, start: str = "en"):
        self.enabled = enabled
        self.current: CallLanguage = LANGUAGES.get(start, ENGLISH) if enabled else ENGLISH
        self._queue: Callable[[list[Frame]], Awaitable[None]] | None = None

    def bind(self, queue: Callable[[list[Frame]], Awaitable[None]]) -> None:
        self._queue = queue

    @staticmethod
    def stt_frame(language: CallLanguage) -> Frame:
        return STTUpdateSettingsFrame(delta=SarvamSTTService.Settings(language=language.speech))

    @staticmethod
    def tts_frame(language: CallLanguage) -> Frame:
        return TTSUpdateSettingsFrame(delta=SarvamTTSService.Settings(language=language.speech))

    async def switch(
        self, code: str, push_tts: Callable[[Frame], Awaitable[None]] | None = None
    ) -> CallLanguage | None:
        """Change the call's language. Returns the new language, or None if it cannot be changed.

        `push_tts`, when given, sends the speech-synthesis update directly (so it stays in order with a
        line the caller is about to speak); otherwise both updates are queued at the head of the pipeline.
        """
        language = LANGUAGES.get((code or "").strip().lower())
        if not self.enabled or language is None:
            return None
        if language.code == self.current.code:
            return language
        self.current = language
        logger.info(f"Call language is now {language.name}")
        if push_tts is not None:
            await push_tts(self.tts_frame(language))
            frames = [self.stt_frame(language)]
        else:
            frames = [self.stt_frame(language), self.tts_frame(language)]
        if self._queue is not None:
            await self._queue(frames)
        return language


SET_LANGUAGE_NAME = "set_language"


def set_language_schema(state: LanguageState) -> FunctionSchema:
    """The tool the model calls when the caller wants, or speaks, Hindi or Kannada."""

    async def handler(params):
        code = (params.arguments or {}).get("language", "")
        language = await state.switch(code)
        if language is None:
            await params.result_callback({"error": "language must be one of: en, hi, kn"})
            return
        await params.result_callback(
            {"language": language.name, "note": f"Reply only in {language.name} from now on."}
        )

    return FunctionSchema(
        name=SET_LANGUAGE_NAME,
        description=(
            "Change the language of the call. Call it once, when the caller speaks Hindi or Kannada or asks "
            "for it, or asks to go back to English. Then reply only in that language."
        ),
        properties={
            "language": {
                "type": "string",
                "enum": list(LANGUAGES),
                "description": "en English, hi Hindi, kn Kannada",
            }
        },
        required=["language"],
        handler=handler,
    )
