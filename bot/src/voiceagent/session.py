"""One call, start to finish: build the pipeline, run it, record the call when it ends.

The pipeline is the standard cascade, with the emergency guardrail between speech recognition
and the LLM:

    transport in -> STT -> guardrail -> user context -> LLM -> TTS -> transport out -> assistant context
"""

from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.evals.transport import EvalTransportParams
from pipecat.frames.frames import LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.runner.types import RunnerArguments
from pipecat.runner.utils import create_transport
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.workers.runner import WorkerRunner

from .calllog import CallRecorder
from .config import check_config
from .guardrails import EmergencyGuardrail
from .observers import build_observers
from .prompts import GREETING_INSTRUCTION
from .providers import build_llm, build_stt, build_tts
from .tools import enable_tool_filler, load_tools


def is_eval_transport(transport: object) -> bool:
    """Headless eval sessions use the eval transport and are not real calls."""
    return "Eval" in type(transport).__name__


async def run_bot(transport: BaseTransport, runner_args: RunnerArguments) -> None:
    logger.info("Starting bot")
    check_config()

    stt, tts, llm = build_stt(), build_tts(), build_llm()
    tools = await load_tools()
    enable_tool_filler(llm, tts)

    context = LLMContext(tools=tools) if tools else LLMContext()
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

    recorder = CallRecorder()
    guardrail = EmergencyGuardrail(on_emergency=recorder.record_emergency)
    latency_observer, error_observer = build_observers(recorder, tts)

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            guardrail,
            user_aggregator,
            llm,
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        observers=[latency_observer, error_observer],
    )
    runner = WorkerRunner(handle_sigint=runner_args.handle_sigint)
    await runner.add_workers(worker)

    @worker.rtvi.event_handler("on_client_ready")
    async def on_client_ready(rtvi):
        context.add_message({"role": "developer", "content": GREETING_INSTRUCTION})
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info("Client connected")

    logged = [False]

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        try:
            if not is_eval_transport(transport) and not logged[0]:
                logged[0] = True  # the handler can fire more than once; log the call once
                await recorder.send(recorder.build_payload(context.get_messages()))
        except Exception as e:  # logging must never keep the session open
            logger.error(f"Could not record the call: {e!r}")
        finally:
            await runner.cancel()

    await runner.run()


async def bot(runner_args: RunnerArguments):
    """Entry point the Pipecat runner calls once per session."""
    transport_params = {
        "webrtc": lambda: TransportParams(audio_in_enabled=True, audio_out_enabled=True),
        # Headless behavioural evals (pipecat eval run ...) connect through this entry.
        "eval": lambda: EvalTransportParams(audio_in_enabled=True, audio_out_enabled=True),
    }
    transport = await create_transport(runner_args, transport_params)
    await run_bot(transport, runner_args)
