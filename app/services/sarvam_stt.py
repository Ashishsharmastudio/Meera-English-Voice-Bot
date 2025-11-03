# sarvam_stt.py
# pyright: reportIncompatibleMethodOverride=false
from __future__ import annotations

import httpx
import io
import wave
from datetime import datetime
from typing import Optional, AsyncGenerator
import json

from pipecat.services.stt_service import SegmentedSTTService
from pipecat.frames.frames import TranscriptionFrame, ErrorFrame, Frame
from pipecat.transcriptions.language import Language


class SarvamSegmentedSTTService(SegmentedSTTService):
    """
    Minimal REST wrapper for Sarvam /speech-to-text (English-only).
    Sends VAD-delimited WAV segments; yields TranscriptionFrame or ErrorFrame.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str = "saarika:v2.5",
        language: Optional[Language] = Language.EN,  # fixed english
        input_audio_codec: str = "wav",
        base_url: str = "https://api.sarvam.ai",
        sample_rate: Optional[int] = 16000,
        **kwargs,
    ):
        super().__init__(sample_rate=sample_rate, **kwargs)
        self.api_key = api_key
        self.model = model
        self.language = language
        self.input_audio_codec = input_audio_codec
        self.base_url = base_url.rstrip("/")

    def _lang_code(self) -> str:
        # Fixed English (India)
        return "en-IN"

    # This is an async generator function that directly yields frames
    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        print(f"[SARVAM STT] Processing audio segment, size: {len(audio)} bytes")
        
        try:
            headers = {"api-subscription-key": self.api_key}
            # Create a proper WAV file
            wav_buffer = io.BytesIO()
            with wave.open(wav_buffer, 'wb') as wav_file:
                wav_file.setnchannels(1)  # Mono
                wav_file.setsampwidth(2)  # 16-bit
                wav_file.setframerate(self.sample_rate)
                wav_file.writeframes(audio)
            wav_buffer.seek(0)
            
            files = {"file": ("segment.wav", wav_buffer, "audio/wav")}
            data = {
                "model": self.model,
                "language_code": self._lang_code(),
                "input_audio_codec": self.input_audio_codec,
            }

            async with httpx.AsyncClient(timeout=60) as client:
                resp = await client.post(
                    f"{self.base_url}/speech-to-text",
                    headers=headers,
                    files=files,
                    data=data,
                )

            print(f"[SARVAM STT] Response status: {resp.status_code}")
            
            if resp.status_code != 200:
                error_msg = f"Sarvam STT {resp.status_code}: {resp.text}"
                print(f"[SARVAM STT ERROR] {error_msg}")
                # yield an error frame and stop
                yield ErrorFrame(error_msg, fatal=False)
                return

            payload = resp.json()
            print(f"[SARVAM STT] Response payload: {json.dumps(payload, indent=2)}")
            
            text = (payload.get("transcript") or "").strip()
            if text:
                print(f"[SARVAM STT] Transcribed text: '{text}'")
                yield TranscriptionFrame(
                    text=text,
                    user_id="user",
                    timestamp=datetime.utcnow().isoformat(),
                    language=self.language,
                    result=payload,
                )
            else:
                print("[SARVAM STT] No transcription found in response")
        except Exception as e:
            error_msg = f"Sarvam STT exception: {e}"
            print(f"[SARVAM STT EXCEPTION] {error_msg}")
            yield ErrorFrame(error_msg, fatal=False)