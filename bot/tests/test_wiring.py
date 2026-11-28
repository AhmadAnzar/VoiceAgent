"""The modules around the pipeline: providers, tools, observers, eval detection (no network)."""

import asyncio
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import TTSSpeakFrame
from pipecat.services.groq.stt import GroqSTTService
from pipecat.services.groq.tts import GroqTTSService
from pipecat.services.sarvam.stt import SarvamSTTService
from pipecat.services.sarvam.tts import SarvamTTSService

from voiceagent import config, providers, tools
from voiceagent.calllog import CallRecorder
from voiceagent.languages import ENGLISH
from voiceagent.observers import build_observers
from voiceagent.session import is_eval_transport

KEYS = [
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "SARVAM_API_KEY",
    "SARVAM_VOICE_ID",
    "VOICE_PROVIDER",
    "STT_PROVIDER",
    "TTS_PROVIDER",
    "TOOL_FILLER",
    "N8N_MCP_URL",
    "N8N_MCP_TOKEN",
    "GROQ_TTS_VOICE",
]


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in KEYS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture()
def full_settings(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    monkeypatch.setenv("GROQ_MODEL", "test/model")
    monkeypatch.setenv("SARVAM_API_KEY", "test-sarvam")
    monkeypatch.setenv("SARVAM_VOICE_ID", "shubh")


# ---- provider selection ---------------------------------------------------------------------
def test_default_providers_are_groq(full_settings):
    assert config.provider("stt") == "groq" and config.provider("tts") == "groq"
    assert isinstance(providers.build_stt(), GroqSTTService)
    assert isinstance(providers.build_tts(), GroqTTSService)


def test_voice_provider_sets_both_stages(full_settings, monkeypatch):
    monkeypatch.setenv("VOICE_PROVIDER", "sarvam")
    assert isinstance(providers.build_stt(), SarvamSTTService)
    assert isinstance(providers.build_tts(), SarvamTTSService)


def test_a_stage_override_beats_the_general_setting(full_settings, monkeypatch):
    monkeypatch.setenv("VOICE_PROVIDER", "groq")
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    assert isinstance(providers.build_stt(), GroqSTTService)
    assert isinstance(providers.build_tts(), SarvamTTSService)


def test_provider_names_are_case_insensitive(full_settings, monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "SARVAM")
    assert config.provider("tts") == "sarvam"


def test_a_missing_key_fails_with_a_clear_message_when_a_service_is_built(monkeypatch):
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    with pytest.raises(RuntimeError, match="SARVAM_API_KEY"):
        providers.build_tts()


def test_the_llm_uses_the_configured_model(full_settings):
    llm = providers.build_llm()
    assert llm._settings.model == "test/model"


# ---- tools ----------------------------------------------------------------------------------
def test_no_tools_url_means_no_tools_and_no_error():
    assert asyncio.run(tools.load_tools()) is None


def test_an_unreachable_tools_server_is_survived(monkeypatch):
    monkeypatch.setenv("N8N_MCP_URL", "http://127.0.0.1:9/nothing")
    assert asyncio.run(tools.load_tools()) is None


class FakeLLM:
    def __init__(self):
        self.handlers = {}

    def event_handler(self, name):
        def register(fn):
            self.handlers[name] = fn
            return fn

        return register


class FakeTTS:
    def __init__(self):
        self.frames = []

    async def queue_frame(self, frame):
        self.frames.append(frame)


def test_the_filler_is_spoken_once_per_burst_of_tool_calls():
    llm, tts = FakeLLM(), FakeTTS()
    tools.enable_tool_filler(llm, tts)
    handler = llm.handlers["on_function_calls_started"]
    asyncio.run(handler(None, []))
    asyncio.run(handler(None, []))  # a second call straight away must stay quiet
    assert len(tts.frames) == 1
    assert isinstance(tts.frames[0], TTSSpeakFrame) and tts.frames[0].text in ENGLISH.fillers


def test_the_filler_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("TOOL_FILLER", "off")
    llm = FakeLLM()
    tools.enable_tool_filler(llm, FakeTTS())
    assert llm.handlers == {}


# ---- observers ------------------------------------------------------------------------------
def event(processor):
    return SimpleNamespace(processor=processor, category="x", message="boom")


def fire(observer, name, *args):
    asyncio.run(observer._call_event_handler(name, *args))


def test_latency_measurements_reach_the_recorder():
    recorder = CallRecorder()
    latency, _ = build_observers(recorder, FakeTTS())
    fire(latency, "on_latency_measured", 0.9)
    fire(latency, "on_latency_measured", 1.1)
    assert recorder.latencies_s == [0.9, 1.1]


def test_an_llm_failure_triggers_one_spoken_apology_per_outage():
    tts = FakeTTS()
    _, errors = build_observers(CallRecorder(), tts)
    fire(errors, "on_error", event("GroqLLMService#0"))
    fire(errors, "on_error", event("GroqLLMService#0"))
    fire(errors, "on_error", event("GroqSTTService#0"))
    assert len(tts.frames) == 1 and tts.frames[0].text == ENGLISH.apology


def test_no_apology_is_attempted_when_speech_output_itself_failed():
    tts = FakeTTS()
    _, errors = build_observers(CallRecorder(), tts)
    fire(errors, "on_error", event("GroqTTSService#0"))
    fire(errors, "on_error", event("SarvamTTSService#1"))
    assert tts.frames == []


# ---- the guardrail's hook into the recorder -------------------------------------------------
def test_recorder_keeps_the_emergency_phrase_the_llm_never_saw():
    recorder = CallRecorder()
    asyncio.run(recorder.record_emergency("I have chest pain"))
    assert recorder.emergency is True and recorder.emergency_utterances == ["I have chest pain"]


# ---- eval detection -------------------------------------------------------------------------
class EvalFastAPIWebsocketTransport: ...


class SmallWebRTCTransport: ...


class DailyTransport: ...


def test_only_the_eval_transport_counts_as_an_eval():
    assert is_eval_transport(EvalFastAPIWebsocketTransport()) is True
    assert is_eval_transport(SmallWebRTCTransport()) is False
    assert is_eval_transport(DailyTransport()) is False
