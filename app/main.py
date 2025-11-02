# app/main.py

import asyncio
from typing import Dict

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import HTMLResponse

from .config import settings
from .pipeline import MeeraBot

settings.validate()

app = FastAPI(title="Meera — English-only (RTVI WebSocket)")

# NOTE: Removed static files mounting since `app/static` directory no longer exists

SESSIONS: Dict[str, Dict] = {}

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    print("[SERVER] GET / — serving index.html")
    # If you no longer serve templates, you may redirect or serve a minimal HTML
    return HTMLResponse("<html><body><h1>Meera Voice Bot</h1></body></html>")

@app.websocket("/ws/voice")
async def websocket_voice(websocket: WebSocket):
    await websocket.accept()
    client_id = str(id(websocket))
    print(f"[SERVER] WebSocket /ws/voice accepted — client_id={client_id}")

    # Import connection based on version
    try:
        from pipecat.transports.network.webrtc_connection import SmallWebRTCConnection
    except ImportError:
        from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection  # fallback

    # Initialize connection with default ICE servers
    conn = SmallWebRTCConnection(ice_servers=["stun:stun.l.google.com:19302"])
    try:
        await conn.connect()
    except Exception as exc:
        print("[SERVER] Error during connection connect:", exc)
        await websocket.close()
        return

    print("[SERVER] Transport/connection initialized via WebSocket")

    bot = MeeraBot(
        google_api_key=settings.google_api_key,
        sarvam_api_key=settings.sarvam_api_key,
        gemini_model=settings.gemini_model,
        tts_speaker=settings.tts_speaker,
        sarvam_tts_model=settings.sarvam_tts_model,
    )
    pipeline = bot.build_pipeline(conn)
    print("[SERVER] Pipeline built")

    task = asyncio.create_task(bot.run(pipeline))
    print(f"[SERVER] Pipeline execution task started for client_id={client_id}")

    SESSIONS[client_id] = {"conn": conn, "task": task}

    try:
        while True:
            await websocket.receive_text()  # keep alive
    except WebSocketDisconnect:
        print(f"[SERVER] Client {client_id} disconnected")
    finally:
        try:
            await conn.disconnect()
        except Exception:
            pass
        task.cancel()
        SESSIONS.pop(client_id, None)
        print(f"[SERVER] Cleaned up session {client_id}")
