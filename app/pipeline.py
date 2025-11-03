# app/pipeline.py

import asyncio
from typing import Dict, Any
from loguru import logger
import json

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.task import PipelineTask
from pipecat.pipeline.runner import PipelineRunner
from pipecat.transports.base_transport import TransportParams
from pipecat.frames.frames import LLMRunFrame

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

# Monkey patch Sarvam TTS to add logging
original_run_tts = SarvamTTSService.run_tts

async def logged_run_tts(self, text: str):
    print(f"[SARVAM TTS] Converting text to speech: '{text}'")
    try:
        result = await original_run_tts(self, text)
        print(f"[SARVAM TTS] TTS conversion completed successfully")
        return result
    except Exception as e:
        print(f"[SARVAM TTS ERROR] TTS conversion failed: {e}")
        raise

SarvamTTSService.run_tts = logged_run_tts

from .services.sarvam_stt import SarvamSegmentedSTTService
from .persona.prompt import MEERA_SYSTEM_INSTRUCTION
from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema


class MeeraBot:
    def __init__(
        self,
        *,
        google_api_key: str,
        sarvam_api_key: str,
        gemini_model: str,
        tts_speaker: str,
        sarvam_tts_model: str
    ):
        # Validate API keys
        if not google_api_key or not sarvam_api_key:
            raise ValueError("API keys are required for Google and Sarvam services")
            
        if not google_api_key.strip() or not sarvam_api_key.strip():
            raise ValueError("API keys cannot be empty or whitespace")
            
        print(f"[BOT INIT] Initializing MeeraBot with:")
        print(f"  - Google API Key: {'*' * len(google_api_key) if google_api_key else 'NONE'}")
        print(f"  - Sarvam API Key: {'*' * len(sarvam_api_key) if sarvam_api_key else 'NONE'}")
        print(f"  - Gemini Model: {gemini_model}")
        print(f"  - TTS Speaker: {tts_speaker}")
        print(f"  - Sarvam TTS Model: {sarvam_tts_model}")

        self.transport_params = TransportParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=SileroVADAnalyzer(params=VADParams(stop_secs=0.25)),
        )

        # STT: Sarvam (English-only)
        self.stt = SarvamSegmentedSTTService(
            api_key=sarvam_api_key,
            model="saarika:v2.5",
            language=Language.EN,
            input_audio_codec="wav",
            sample_rate=16000,
        )

        # Initialize Google LLM service with tools
        # Using dictionary format for tools as expected by Google LLM service
        tools = [{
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
        }]
        
        self.llm = GoogleLLMService(
            api_key=google_api_key,
            model=gemini_model,
            tools=tools
        )
        
        # Context - Initialize with proper Google Content objects
        self.context = GoogleLLMContext()
        # Add system message as a standard message format (Google LLM will convert it)
        self.context.set_messages([{"role": "system", "content": MEERA_SYSTEM_INSTRUCTION}])
        
        self.context_pair = self.llm.create_context_aggregator(self.context)
        
        # Tool registration
        self.llm.register_function("scheduleExpertCall", self.schedule_expert_call)
        
        # TTS: Sarvam (English-only)
        self.tts = SarvamTTSService(
            api_key=sarvam_api_key,
            voice_id=tts_speaker,
            model=sarvam_tts_model,
            sample_rate=24000,
            params=SarvamTTSService.InputParams(
                language=Language.EN, pitch=0.0, pace=1.06, loudness=1.0
            ),
        )

        # Store tool frames to send after pipeline starts
        # Remove tool frames since we're passing tools directly to the LLM service
        self.tool_frames = []

    async def schedule_expert_call(self, params):
        args = params.arguments or {}
        result = {"ok": True, "scheduled": True, "via": "Meera", "payload": args}
        print(f"[SCHEDULE_CALL] Received call scheduling request: {json.dumps(args, indent=2)}")
        await params.result_callback(result)

    def build_pipeline(self, conn: SmallWebRTCConnection) -> Pipeline:
        transport = SmallWebRTCTransport(
            webrtc_connection=conn, params=self.transport_params
        )

        print("[PIPELINE] Building pipeline with processors:")
        print("  1. Transport Input")
        print("  2. Sarvam STT")
        print("  3. Context Aggregator (User)")
        print("  4. Google LLM")
        print("  5. Sarvam TTS")
        print("  6. Transport Output")
        print("  7. Context Aggregator (Assistant)")

        # Build pipeline with ONLY processors - NO frames!
        pipeline = Pipeline([
            transport.input(),
            self.stt,
            self.context_pair.user(),
            # No tool frames here - they're sent after pipeline starts
            self.llm,
            self.tts,
            transport.output(),
            self.context_pair.assistant(),
        ])
        
        return pipeline

    async def run(self, pipeline: Pipeline):
        task = PipelineTask(pipeline)
        
        # Queue tool frames AFTER creating the task
        for frame in self.tool_frames:
            await task.queue_frame(frame)
        
        # Set up event handlers
        transport = pipeline.processors[0]  # First processor is the transport input
        llm = self.llm
        stt = self.stt
        
        # Add logging to LLM events (correct method names)
        @llm.event_handler("on_response")
        async def on_llm_response(llm_service, frame):
            print(f"[LLM RESPONSE] Received response: {getattr(frame, 'text', 'No text available')}")
            
        @llm.event_handler("on_input")
        async def on_llm_input(llm_service, frame):
            print(f"[LLM INPUT] Received input: {getattr(frame, 'text', 'No text available')}")

        # Add logging to STT events
        @stt.event_handler("on_transcription")
        async def on_stt_transcription(stt_service, frame):
            print(f"[STT TRANSCRIPTION] Received transcription: {getattr(frame, 'text', 'No text available')}")

        @transport.event_handler("on_client_connected")
        async def on_client_connected(transport, client):
            logger.info("Pipecat Client connected")
            print("[PIPELINE] Client connected, starting conversation")
            # Kick off the conversation.
            await task.queue_frames([LLMRunFrame()])

        @transport.event_handler("on_client_disconnected")
        async def on_client_disconnected(transport, client):
            logger.info("Pipecat Client disconnected")
            print("[PIPELINE] Client disconnected")
            await task.cancel()
            
        runner = PipelineRunner()
        await runner.run(task)