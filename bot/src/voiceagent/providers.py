"""Builds the speech and language services from settings.

Speech-to-text and text-to-speech are chosen independently (see config.provider):
  groq    free tier, English; Orpheus text-to-speech allows only about 100 requests a day
  sarvam  streaming, Indian languages, paid credits; the fastest option measured
  kokoro  text-to-speech only: local, free and unlimited, but slow on a laptop CPU
"""

from pipecat.services.groq.llm import GroqLLMService
from pipecat.services.groq.stt import GroqSTTService
from pipecat.services.groq.tts import GroqTTSService
from pipecat.services.kokoro.tts import KokoroTTSService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language

from .config import env, optional, provider
from .prompts import build_system_prompt


def build_stt():
    if provider("stt") == "sarvam":
        # Pinned to Indian English: auto-detect ("unknown") mis-fired on short English utterances.
        # Remove `language` to re-enable auto-detect when Hindi and Kannada are turned on.
        return SarvamSTTService(
            api_key=env("SARVAM_API_KEY"),
            settings=SarvamSTTService.Settings(language=Language.EN_IN),
        )
    return GroqSTTService(
        api_key=env("GROQ_API_KEY"),
        settings=GroqSTTService.Settings(language=Language.EN),
    )


def build_tts():
    choice = provider("tts")
    if choice == "kokoro":
        # Downloads about 300 MB of model files on first use.
        return KokoroTTSService(
            settings=KokoroTTSService.Settings(voice=optional("KOKORO_VOICE", "af_heart"))
        )
    if choice == "sarvam":
        return SarvamTTSService(
            api_key=env("SARVAM_API_KEY"),
            settings=SarvamTTSService.Settings(voice=env("SARVAM_VOICE_ID")),
        )
    return GroqTTSService(
        api_key=env("GROQ_API_KEY"),
        settings=GroqTTSService.Settings(voice=optional("GROQ_TTS_VOICE", "autumn")),
    )


def build_llm():
    return GroqLLMService(
        api_key=env("GROQ_API_KEY"),
        settings=GroqLLMService.Settings(
            model=env("GROQ_MODEL"),
            reasoning_effort="low",  # gpt-oss: keeps first-token latency voice-friendly
            system_instruction=build_system_prompt(),
        ),
    )
