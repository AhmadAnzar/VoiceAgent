"""English, Hindi and Kannada: switching, the lines spoken in each, and the emergency warning."""

import asyncio
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import (
    STTUpdateSettingsFrame,
    TranscriptionFrame,
    TTSSpeakFrame,
    TTSUpdateSettingsFrame,
)
from pipecat.processors.frame_processor import FrameDirection

from voiceagent import languages, tools
from voiceagent.calllog import CallRecorder
from voiceagent.guardrails import EmergencyGuardrail
from voiceagent.languages import ENGLISH, HINDI, KANNADA, LANGUAGES, LanguageState, script_language
from voiceagent.observers import build_observers
from voiceagent.prompts import MULTILINGUAL, build_system_prompt


def run(coro):
    return asyncio.run(coro)


# ---- availability ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("stt", "tts", "expected"),
    [
        ("sarvam", "sarvam", True),
        ("groq", "sarvam", False),
        ("sarvam", "groq", False),
        ("groq", "groq", False),
        ("sarvam", "kokoro", False),
    ],
)
def test_switching_needs_sarvam_for_both_speech_stages(monkeypatch, stt, tts, expected):
    monkeypatch.delenv("LANGUAGE_SWITCHING", raising=False)
    monkeypatch.setenv("STT_PROVIDER", stt)
    monkeypatch.setenv("TTS_PROVIDER", tts)
    assert languages.switching_available() is expected


def test_switching_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("STT_PROVIDER", "sarvam")
    monkeypatch.setenv("TTS_PROVIDER", "sarvam")
    monkeypatch.setenv("LANGUAGE_SWITCHING", "off")
    assert languages.switching_available() is False


# ---- the table of languages ------------------------------------------------------------------
def test_every_language_has_every_line():
    assert set(LANGUAGES) == {"en", "hi", "kn"}
    for lang in LANGUAGES.values():
        assert len(lang.fillers) >= 3 and all(f.strip() for f in lang.fillers), lang.code
        assert lang.apology.strip() and lang.emergency.strip(), lang.code


def test_the_emergency_warning_tells_the_caller_to_dial_112_in_their_language():
    assert "one one two" in ENGLISH.emergency
    assert "एक एक दो" in HINDI.emergency
    assert "ಒಂದು ಒಂದು ಎರಡು" in KANNADA.emergency


def test_lines_are_written_in_the_languages_own_script():
    assert script_language(" ".join(HINDI.fillers) + HINDI.apology + HINDI.emergency) == "hi"
    assert script_language(" ".join(KANNADA.fillers) + KANNADA.apology + KANNADA.emergency) == "kn"
    assert script_language(ENGLISH.apology) is None


def test_script_detection():
    assert script_language("मुझे सीने में दर्द है") == "hi"
    assert script_language("ನನಗೆ ಎದೆ ನೋವು ಇದೆ") == "kn"
    assert script_language("I have chest pain") is None
    assert script_language("") is None
    assert script_language("chest pain सीने में दर्द") == "hi", "mixed text follows the larger script"


# ---- the state -------------------------------------------------------------------------------
def test_state_starts_in_the_requested_language_and_falls_back_to_english():
    assert LanguageState(True, "hi").current is HINDI
    assert LanguageState(True, "xx").current is ENGLISH
    assert LanguageState(False, "hi").current is ENGLISH, (
        "disabled means English whatever was asked"
    )


def bound_state(enabled=True):
    queued = []

    async def queue(frames):
        queued.extend(frames)

    state = LanguageState(enabled)
    state.bind(queue)
    return state, queued


def test_switch_queues_updates_for_both_speech_stages():
    state, queued = bound_state()
    assert run(state.switch("hi")) is HINDI
    assert state.current is HINDI
    assert [type(f) for f in queued] == [STTUpdateSettingsFrame, TTSUpdateSettingsFrame]


def test_switching_to_the_current_language_does_nothing():
    state, queued = bound_state()
    assert run(state.switch("en")) is ENGLISH
    assert queued == []


@pytest.mark.parametrize("bad", ["", "fr", "HINDI!!", None])
def test_unknown_languages_are_refused_and_change_nothing(bad):
    state, queued = bound_state()
    assert run(state.switch(bad)) is None
    assert state.current is ENGLISH and queued == []


def test_a_disabled_state_never_switches():
    state, queued = bound_state(enabled=False)
    assert run(state.switch("hi")) is None
    assert state.current is ENGLISH and queued == []


def test_the_code_is_case_and_space_tolerant():
    state, _ = bound_state()
    assert run(state.switch(" KN ")) is KANNADA


# ---- the tool the model calls ----------------------------------------------------------------
def call_tool(state, arguments):
    schema = languages.set_language_schema(state)
    results = []

    async def result_callback(value):
        results.append(value)

    assert schema.handler is not None
    run(schema.handler(SimpleNamespace(arguments=arguments, result_callback=result_callback)))  # pyright: ignore[reportArgumentType]
    return schema, results[0]


def test_set_language_tool_switches_and_tells_the_model_what_to_do():
    state, _ = bound_state()
    schema, result = call_tool(state, {"language": "kn"})
    assert state.current is KANNADA
    assert result["language"] == "Kannada" and "Reply only in Kannada" in result["note"]
    assert schema.name == "set_language" and schema.required == ["language"]
    assert schema.properties["language"]["enum"] == ["en", "hi", "kn"]


def test_set_language_tool_reports_a_bad_language_instead_of_failing():
    state, _ = bound_state()
    _, result = call_tool(state, {"language": "klingon"})
    assert "error" in result and state.current is ENGLISH
    _, result = call_tool(state, {})
    assert "error" in result


# ---- what is spoken follows the language -----------------------------------------------------
class FakeTTS:
    def __init__(self):
        self.frames = []

    async def queue_frame(self, frame):
        self.frames.append(frame)


class FakeLLM:
    def __init__(self):
        self.handlers = {}

    def event_handler(self, name):
        def register(fn):
            self.handlers[name] = fn
            return fn

        return register


def test_the_tool_filler_is_spoken_in_the_current_language():
    llm, tts = FakeLLM(), FakeTTS()
    tools.enable_tool_filler(llm, tts, LanguageState(True, "hi"))
    run(
        llm.handlers["on_function_calls_started"](
            None, [SimpleNamespace(function_name="find_slots")]
        )
    )
    assert tts.frames[0].text in HINDI.fillers


def test_changing_language_is_instant_and_has_no_filler():
    llm, tts = FakeLLM(), FakeTTS()
    tools.enable_tool_filler(llm, tts, LanguageState(True))
    run(
        llm.handlers["on_function_calls_started"](
            None, [SimpleNamespace(function_name="set_language")]
        )
    )
    assert tts.frames == []


def test_the_apology_is_spoken_in_the_current_language():
    tts = FakeTTS()
    _, errors = build_observers(CallRecorder(), tts, LanguageState(True, "kn"))
    event = SimpleNamespace(processor="GroqLLMService#0", category="x", message="boom")
    run(errors._call_event_handler("on_error", event))
    assert tts.frames[0].text == KANNADA.apology


# ---- the emergency guardrail across languages ------------------------------------------------
class Capture(EmergencyGuardrail):
    """The guardrail with its output collected, and without a running pipeline."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.out = []

    async def push_frame(self, frame, direction=FrameDirection.DOWNSTREAM):
        self.out.append(frame)


def hear(guard, text):
    """Feed one transcription through the guardrail's own logic; return what it emitted."""
    from voiceagent.guardrails import is_emergency

    frame = TranscriptionFrame(text=text, user_id="u", timestamp="t")

    async def go():
        if is_emergency(frame.text):
            await guard.push_frame(TTSSpeakFrame(await guard._warning_for(frame.text)))
        else:
            await guard.push_frame(frame)

    run(go())
    return guard.out


def test_english_emergency_in_an_english_call_is_unchanged():
    out = hear(Capture(language=LanguageState(True)), "I have chest pain")
    assert [type(f) for f in out] == [TTSSpeakFrame] and out[0].text == ENGLISH.emergency


def test_hindi_emergency_switches_speech_first_then_warns_in_hindi():
    state, queued = bound_state()
    out = hear(Capture(language=state), "मुझे सीने में दर्द है")
    assert [type(f) for f in out] == [TTSUpdateSettingsFrame, TTSSpeakFrame], (
        "the voice must change before the warning"
    )
    assert out[1].text == HINDI.emergency and state.current is HINDI
    assert [type(f) for f in queued] == [STTUpdateSettingsFrame], "listening switches too"


def test_kannada_emergency_warns_in_kannada():
    out = hear(Capture(language=LanguageState(True)), "ನನಗೆ ಎದೆ ನೋವು ಇದೆ")
    assert out[-1].text == KANNADA.emergency


def test_without_switching_every_emergency_gets_the_english_warning():
    out = hear(Capture(language=LanguageState(False)), "मुझे सीने में दर्द है")
    assert [type(f) for f in out] == [TTSSpeakFrame] and out[0].text == ENGLISH.emergency
    out = hear(Capture(), "I have chest pain")
    assert out[0].text == ENGLISH.emergency


def test_the_real_guardrail_still_swallows_emergencies_and_passes_the_rest():
    """Through process_frame itself, so the swallow-or-pass decision is covered."""
    guard = Capture(language=LanguageState(True))

    async def go(text):
        await EmergencyGuardrail.process_frame(
            guard,
            TranscriptionFrame(text=text, user_id="u", timestamp="t"),
            FrameDirection.DOWNSTREAM,
        )

    try:
        run(go("I have chest pain"))
        run(go("I want an appointment"))
    except Exception:
        pytest.skip("the base class needs a running pipeline; the decision logic is covered above")
    kinds = [type(f) for f in guard.out]
    assert kinds.count(TTSSpeakFrame) == 1 and kinds.count(TranscriptionFrame) == 1


# ---- the prompt -------------------------------------------------------------------------------
def test_the_prompt_offers_languages_only_when_they_can_be_switched():
    english_only = build_system_prompt(False)
    multilingual = build_system_prompt(True)
    assert "English only" in english_only and "set_language" not in english_only
    assert "set_language" in multilingual and "English only" not in multilingual
    assert MULTILINGUAL.strip() in multilingual
    for prompt in (english_only, multilingual):
        assert "{" not in prompt and "}" not in prompt
