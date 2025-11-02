# Meera (Miles Education) — Pipecat WebRTC (Sarvam ↔ Gemini)

**Pipeline:** Sarvam STT (REST) → Google Gemini → Sarvam TTS (WebSocket)  
**Transport:** Small WebRTC (P2P) with Silero VAD + Smart Turn v3.

### 1) Setup
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env     # add your keys
bash run.sh
# open http://localhost:8000
