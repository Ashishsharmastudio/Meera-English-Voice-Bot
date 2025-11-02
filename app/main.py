# app/main.py

import asyncio
import json
from typing import Dict, Any
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .config import settings
from .pipeline import MeeraBot

settings.validate()

app = FastAPI(title="Meera Voice Bot")

# CORS setup
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

SESSIONS: Dict[str, Any] = {}


class RTVIMessage(BaseModel):
    """Generic RTVI protocol message"""
    type: str
    data: Dict[str, Any] = {}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return HTMLResponse("<html><body><h1>Meera Voice Bot</h1></body></html>")


@app.post("/api/start")
async def api_start():
    """
    Initialize session and create bot pipeline.
    Returns session_id for the client.
    """
    session_id = f"session_{len(SESSIONS)}"
    
    # Import connection class
    try:
        from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
    except ImportError:
        from pipecat.transports.network.webrtc_connection import SmallWebRTCConnection
    
    # Create connection
    conn = SmallWebRTCConnection(
        ice_servers=["stun:stun.l.google.com:19302"]
    )
    
    try:
        await conn.connect()
    except Exception as e:
        print(f"[SERVER] Connection error: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)
    
    # Create bot
    bot = MeeraBot(
        google_api_key=settings.google_api_key,
        sarvam_api_key=settings.sarvam_api_key,
        gemini_model=settings.gemini_model,
        tts_speaker=settings.tts_speaker,
        sarvam_tts_model=settings.sarvam_tts_model,
    )
    
    # Build and start pipeline
    pipeline = bot.build_pipeline(conn)
    task = asyncio.create_task(bot.run(pipeline))
    
    # Store session
    SESSIONS[session_id] = {
        "conn": conn,
        "task": task,
        "bot": bot,
        "pipeline": pipeline
    }
    
    print(f"[SERVER] Session {session_id} created")
    
    return JSONResponse({"session_id": session_id})


@app.post("/api/sessions/{session_id}/api/offer")
async def handle_offer(session_id: str, message: RTVIMessage):
    """
    Handle WebRTC offer from client.
    The connection object should handle this internally.
    """
    if session_id not in SESSIONS:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    
    conn = SESSIONS[session_id]["conn"]
    
    print(f"[SERVER] Received offer for {session_id}: {message.type}")
    
    try:
        # The connection has an internal peer connection
        # Access it through the private attribute (this is how Pipecat works internally)
        pc = conn._pc
        
        if message.type == "offer":
            # Set remote description
            from aiortc import RTCSessionDescription
            offer = RTCSessionDescription(
                sdp=message.data.get("sdp"),
                type="offer"
            )
            await pc.setRemoteDescription(offer)
            
            # Create answer
            answer = await pc.createAnswer()
            await pc.setLocalDescription(answer)
            
            return JSONResponse({
                "type": "answer",
                "data": {
                    "sdp": pc.localDescription.sdp,
                    "type": "answer"
                }
            })
        else:
            return JSONResponse({"error": "Unknown message type"}, status_code=400)
            
    except Exception as e:
        print(f"[SERVER] Error handling offer: {e}")
        import traceback
        traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)


@app.patch("/api/sessions/{session_id}/api/offer")
async def handle_ice(session_id: str, message: RTVIMessage):
    """
    Handle ICE candidate from client.
    """
    if session_id not in SESSIONS:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    
    conn = SESSIONS[session_id]["conn"]
    
    try:
        pc = conn._pc
        
        if message.type == "ice-candidate":
            from aiortc import RTCIceCandidate
            candidate_data = message.data
            
            candidate = RTCIceCandidate(
                sdpMid=candidate_data.get("sdpMid"),
                sdpMLineIndex=candidate_data.get("sdpMLineIndex"),
                candidate=candidate_data.get("candidate")
            )
            await pc.addIceCandidate(candidate)
            return JSONResponse({"status": "ok"})
        else:
            return JSONResponse({"error": "Unknown message type"}, status_code=400)
            
    except Exception as e:
        print(f"[SERVER] Error handling ICE: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)


@app.delete("/api/sessions/{session_id}")
async def disconnect_session(session_id: str):
    """
    Clean up a session
    """
    if session_id not in SESSIONS:
        return JSONResponse({"error": "Session not found"}, status_code=404)
    
    session = SESSIONS.pop(session_id)
    
    try:
        await session["conn"].disconnect()
        session["task"].cancel()
        print(f"[SERVER] Session {session_id} disconnected")
        return JSONResponse({"status": "disconnected"})
    except Exception as e:
        print(f"[SERVER] Error disconnecting: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)