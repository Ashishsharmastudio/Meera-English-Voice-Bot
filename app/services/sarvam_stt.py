# sarvam_stt.py
from __future__ import annotations

import httpx
from datetime import datetime
from typing import Optional, AsyncGenerator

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

    # IMPORTANT: match base type exactly — the base is an async function
    # whose *result* is an AsyncGenerator[Frame, None].
    async def run_stt(self, audio: bytes) -> AsyncGenerator[Frame, None]:
        async def gen() -> AsyncGenerator[Frame, None]:
            try:
                headers = {"api-subscription-key": self.api_key}
                files = {"file": ("segment.wav", audio, "audio/wav")}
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

                if resp.status_code != 200:
                    # yield an error frame and stop
                    yield ErrorFrame(f"Sarvam STT {resp.status_code}: {resp.text}", fatal=False)
                    return

                payload = resp.json()
                text = (payload.get("transcript") or "").strip()
                if text:
                    yield TranscriptionFrame(
                        text=text,
                        user_id="user",
                        timestamp=datetime.utcnow().isoformat(),
                        language=self.language,
                        result=payload,
                    )
            except Exception as e:
                yield ErrorFrame(f"Sarvam STT exception: {e}", fatal=False)

        # Return the async generator object (the coroutine result)
        return gen()
