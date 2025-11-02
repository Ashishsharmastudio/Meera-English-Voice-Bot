import asyncio
from typing import Dict

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import settings
from .pipeline import MeeraBot

# Import shim for SmallWebRTCConnection (handles version differences)
try:
    from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
except ImportError:
    from pipecat.transports.network.small_webrtc import SmallWebRTCConnection  # type: ignore

# Validate environment keys
settings.validate()

# FastAPI setup
app = FastAPI(title="Meera — English-only (Pipecat WebRTC)")
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")

# Store active WebRTC sessions
SESSIONS: Dict[str, Dict] = {}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    """Serve the main frontend."""
    print("[SERVER] GET / — serving index.html")
    return templates.TemplateResponse("index.html", {"request": request})


@app.post("/api/offer")
async def offer(payload: Dict):
    """
    Handle WebRTC offer from the browser.
    1. Receive SDP offer
    2. Initialize SmallWebRTCConnection
    3. Build Meera pipeline (STT → Gemini → TTS)
    4. Return SDP answer
    """
    print("\n[SERVER] === /api/offer called ===")
    print("[SERVER] Received keys:", list(payload.keys()))

    sdp = payload.get("sdp")
    typ = payload.get("type", "offer")

    if not sdp:
        print("[SERVER][ERROR] Missing SDP in payload")
        raise HTTPException(status_code=400, detail="Missing SDP")

    # Create a new WebRTC connection
    conn = SmallWebRTCConnection()
    await conn.initialize(sdp=sdp, type=typ)
    print("[SERVER] WebRTC connection initialized")

    # Build Meera pipeline
    bot = MeeraBot(
        google_api_key=settings.google_api_key,
        sarvam_api_key=settings.sarvam_api_key,
        gemini_model=settings.gemini_model,
        tts_speaker=settings.tts_speaker,
        sarvam_tts_model=settings.sarvam_tts_model,
    )

    pipeline = bot.build_pipeline(conn)
    print("[SERVER] Pipeline built successfully")

    # Run pipeline asynchronously
    asyncio.create_task(bot.run(pipeline))
    print("[SERVER] Pipeline execution task started")

    # Return the SDP answer to the client
    answer = conn.get_answer()
    if not answer:
        print("[SERVER][ERROR] No SDP answer generated")
        raise HTTPException(status_code=500, detail="No answer generated")

    SESSIONS[answer.get("pc_id", "unknown")] = {"conn": conn}
    print("[SERVER] Returning answer for pc_id:", answer.get("pc_id", "unknown"))
    print("[SERVER] === /api/offer complete ===\n")

    return JSONResponse(answer)
