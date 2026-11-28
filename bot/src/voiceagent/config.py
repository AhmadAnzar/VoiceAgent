"""Settings: where they come from and how they are validated.

Settings come from environment variables, with bot/.env as the local-development fallback.
Real environment variables win over .env, so a deployment's secrets and a one-off shell override
are respected. Nothing else in the package reads os.environ directly.
"""

import os

from dotenv import load_dotenv

load_dotenv(override=False)

SETTINGS_HINT = "bot/.env"


def env(name: str) -> str:
    """A required setting. Raises a clear error instead of passing None into a service."""
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing setting {name} in {SETTINGS_HINT}")
    return value


def optional(name: str, default: str) -> str:
    return os.getenv(name) or default


def provider(stage: str) -> str:
    """Which service handles a stage: 'stt' or 'tts'.

    VOICE_PROVIDER sets both (groq by default); STT_PROVIDER and TTS_PROVIDER override one stage,
    so the two can be mixed. The LLM is always Groq.
    """
    default = optional("VOICE_PROVIDER", "groq").lower()
    return optional(f"{stage.upper()}_PROVIDER", default).lower()


def tool_filler_enabled() -> bool:
    return optional("TOOL_FILLER", "on").lower() != "off"


def check_config() -> None:
    """Fail at the start of a session, with one clear message, if a required setting is missing."""
    stt, tts = provider("stt"), provider("tts")
    needed = ["GROQ_API_KEY", "GROQ_MODEL"]  # the LLM is always Groq
    if "sarvam" in (stt, tts):
        needed.append("SARVAM_API_KEY")
    if tts == "sarvam":
        needed.append("SARVAM_VOICE_ID")
    missing = [name for name in needed if not os.getenv(name)]
    if missing:
        raise RuntimeError(f"Missing settings in {SETTINGS_HINT}: {', '.join(missing)}")
