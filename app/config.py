import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Settings:
    google_api_key: str = os.getenv("GOOGLE_API_KEY", "")
    sarvam_api_key: str = os.getenv("SARVAM_API_KEY", "")

    # Models
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")
    sarvam_tts_model: str = os.getenv("SARVAM_TTS_MODEL", "bulbul:v2")

    # TTS voice (Sarvam)
    tts_speaker: str = os.getenv("TTS_SPEAKER", "anushka")

    # Fixed English-only language codes
    stt_lang_code: str = "en-IN"
    tts_lang_code: str = "en-IN"

    def validate(self) -> None:
        assert self.google_api_key, "GOOGLE_API_KEY missing"
        assert self.sarvam_api_key, "SARVAM_API_KEY missing"

settings = Settings()
