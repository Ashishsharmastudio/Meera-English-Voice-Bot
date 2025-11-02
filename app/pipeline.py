import asyncio
from typing import Dict, Any

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineTask
from pipecat.pipeline.runner import PipelineRunner

from pipecat.transports.base_transport import TransportParams

# Import shim: paths vary across builds
try:
    from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
    from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
except ImportError:
    from pipecat.transports.network.small_webrtc import SmallWebRTCConnection, SmallWebRTCTransport  # type: ignore

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams

from pipecat.services.google.llm import GoogleLLMService, GoogleLLMContext
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.transcriptions.language import Language

from pipecat.frames.frames import LLMSetToolsFrame, LLMSetToolChoiceFrame

from .services.sarvam_stt import SarvamSegmentedSTTService
from .persona.prompt import MEERA_SYSTEM_INSTRUCTION

class MeeraBot:
    def __init__(self, *, google_api_key: str, sarvam_api_key: str, gemini_model: str,
                 tts_speaker: str, sarvam_tts_model: str):

        # Transport config: bidirectional audio + VAD + smart turn
        self.transport_params = TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.25)),
            # turn_analyzer=LocalSmartTurnAnalyzerV3(),
        )

        # STT: Sarvam (English-only)
        self.stt = SarvamSegmentedSTTService(
            api_key=sarvam_api_key,
            model="saarika:v2.5",
            language=Language.EN,
            input_audio_codec="wav",
            sample_rate=16000,
        )

        # LLM: Gemini
        self.llm = GoogleLLMService(
            api_key=google_api_key,
            model=gemini_model,
            system_instruction=MEERA_SYSTEM_INSTRUCTION,
        )

        # Register tool for scheduling (mock handler here)
        tool_schema: Dict[str, Any] = {
            "type": "function",
            "function": {
                "name": "scheduleExpertCall",
                "description": "Book a follow-up call with a Miles Education CPA expert.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string"},
                        "phone": {"type": "string"},
                        "preferred_time": {"type": "string"}
                    },
                    "required": ["phone"]
                }
            }
        }
        self.tools = [tool_schema]
        self.llm.register_function("scheduleExpertCall", self._schedule_expert_call)

        # TTS: Sarvam streaming (English-only)
        self.tts = SarvamTTSService(
            api_key=sarvam_api_key,
            voice_id=tts_speaker,
            model=sarvam_tts_model,   # bulbul:v2 supports pace/loudness
            sample_rate=24000,
            params=SarvamTTSService.InputParams(
                language=Language.EN,
                pitch=0.0, pace=1.06, loudness=1.0
            ),
        )

        # Context
        self.context = GoogleLLMContext(messages=[{"role": "system", "content": MEERA_SYSTEM_INSTRUCTION}])
        self.context_pair = self.llm.create_context_aggregator(self.context)

    async def _schedule_expert_call(self, params):
        # Minimal tool handler; integrate CRM here if needed.
        args = params.arguments or {}
        result = {"ok": True, "scheduled": True, "via": "Meera", "payload": args}
        await params.result_callback(result)

    def build_pipeline(self, conn: SmallWebRTCConnection) -> Pipeline:
        transport = SmallWebRTCTransport(webrtc_connection=conn, params=self.transport_params)

        tool_frames = [LLMSetToolsFrame(tools=self.tools), LLMSetToolChoiceFrame(tool_choice="auto")]

        pipeline = Pipeline([
            transport.input(),
            self.stt,
            self.context_pair.user(),
            *tool_frames,
            self.llm,
            self.tts,
            transport.output(),
            self.context_pair.assistant(),
        ])
        return pipeline

    async def run(self, pipeline: Pipeline):
        task = PipelineTask(pipeline)
        runner = PipelineRunner()
        await runner.run(task)
