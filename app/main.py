# app/main.py

import asyncio
import json
from typing import Dict, Any
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from aiortc import RTCIceCandidate
from aiortc.sdp import candidate_from_sdp

from .config import settings
from .pipeline import MeeraBot
from pipecat.pipeline.task import PipelineTask
from pipecat.frames.frames import LLMRunFrame

settings.validate()

app = FastAPI(title="Meera Voice Bot")

# CORS setup
origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:8000",
    "http://127.0.0.1:8000",
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    allow_origin_regex="https?://(localhost|127.0.0.1):(3000|8000)",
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
async def api_start(request: Request):
    """
    Initialize session and create bot pipeline.
    Returns session_id, and connection params for the client.
    """
    try:
        body = await request.json()
        print(f"[SERVER] /api/start called with body: {body!r}")
    except:
        body = {}
        print(f"[SERVER] /api/start called with no body")

    session_id = f"session_{len(SESSIONS)}"

    try:
        from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
    except ImportError:
        from pipecat.transports.network.webrtc_connection import SmallWebRTCConnection

    conn = SmallWebRTCConnection(
        ice_servers=["stun:stun.l.google.com:19302"]
    )

    try:
        await conn.connect()
    except Exception as e:
        print(f"[SERVER] Connection error: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)

    bot = MeeraBot(
        google_api_key=settings.google_api_key,
        sarvam_api_key=settings.sarvam_api_key,
        gemini_model=settings.gemini_model,
        tts_speaker=settings.tts_speaker,
        sarvam_tts_model=settings.sarvam_tts_model,
    )

    pipeline = bot.build_pipeline(conn)
    
    # Store the pipeline and bot for later use
    SESSIONS[session_id] = {
        "conn": conn,
        "bot": bot,
        "pipeline": pipeline
    }

    print(f"[SERVER] Session {session_id} created")

    # Return webrtcRequestParams so client can connect (without deprecated webrtcUrl)
    response = JSONResponse({
        "session_id": session_id,
        "webrtcRequestParams": {
            "endpoint": f"/api/sessions/{session_id}/api/offer"
        }
    })
    
    return response

@app.post("/api/sessions/{session_id}/api/offer")
async def handle_offer(session_id: str, request: Request):
    """
    Handle WebRTC offer from client (flat JSON, not RTVIMessage).
    """
    try:
        body = await request.json()
        print(f"[SERVER] /api/sessions/{session_id}/api/offer POST body: {body!r}")
    except Exception:
        body = {}
        print(f"[SERVER] /api/sessions/{session_id}/api/offer POST called with no body")

    if session_id not in SESSIONS:
        return JSONResponse({"error": "Session not found"}, status_code=404)

    session = SESSIONS[session_id]
    conn = session["conn"]
    bot = session["bot"]
    pipeline = session["pipeline"]

    try:
        sdp = body.get("sdp")
        typ = body.get("type")

        if not isinstance(sdp, str) or not sdp.strip():
            return JSONResponse({"error": "Missing or invalid SDP string"}, status_code=400)
        if typ != "offer":
            return JSONResponse({"error": f"Unexpected SDP type '{typ}' (expected 'offer')"}, status_code=400)

        from aiortc import RTCSessionDescription
        offer = RTCSessionDescription(sdp=sdp, type=typ)
        pc = conn._pc
        await pc.setRemoteDescription(offer)
        answer = await pc.createAnswer()
        await pc.setLocalDescription(answer)

        print(f"[SERVER] Sending answer for {session_id}, sdp length {len(pc.localDescription.sdp)}")

        # Start the pipeline when we have the connection established
        print(f"[SERVER] Starting pipeline for session {session_id}")
        asyncio.create_task(bot.run(pipeline))

        return JSONResponse({
            "sdp": pc.localDescription.sdp,
            "type": "answer"
        })

    except Exception as e:
        print(f"[SERVER] Error handling offer for {session_id}: {e}")
        import traceback; traceback.print_exc()
        return JSONResponse({"error": str(e)}, status_code=500)

@app.patch("/api/sessions/{session_id}/api/offer")
async def handle_ice(session_id: str, request: Request):
    body = await request.json()
    print(f"[SERVER] ICE PATCH body for session {session_id}: {body!r}")

    if session_id not in SESSIONS:
        return JSONResponse({"error": "Session not found"}, status_code=404)

    conn = SESSIONS[session_id]["conn"]
    pc = conn._pc

    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return JSONResponse({"error": "Invalid ICE body: 'candidates' must be a non-empty list"}, status_code=400)
    
    for cand in candidates:
        candidate_str = cand.get("candidate")
        sdp_mid = cand.get("sdp_mid") or cand.get("sdpMid")
        sdp_mline_index = cand.get("sdp_mline_index") or cand.get("sdpMLineIndex")

        if not isinstance(candidate_str, str) or not candidate_str.strip():
            print(f"[SERVER] Warning: candidate_str missing or invalid: {cand}")
            continue
        if sdp_mid is None and sdp_mline_index is None:
            print(f"[SERVER] Warning: no sdpMid or sdpMLineIndex for candidate: {cand}")
            continue

        try:
            # Use the official aiortc function to parse the candidate from SDP
            ice_candidate = candidate_from_sdp(candidate_str)
            ice_candidate.sdpMid = sdp_mid
            ice_candidate.sdpMLineIndex = sdp_mline_index
            
            await pc.addIceCandidate(ice_candidate)
        except (ValueError, AssertionError) as e:
            print(f"[SERVER] Error parsing ICE candidate for session {session_id}: {e}")
            print(f"[SERVER] Invalid candidate string: {candidate_str}")
        except Exception as e:
            print(f"[SERVER] Error adding ICE candidate for session {session_id}: {e}")

    return JSONResponse({"status": "ok"})


@app.delete("/api/sessions/{session_id}")
async def disconnect_session(session_id: str):
    """
    Clean up a session
    """
    print(f"[SERVER] /api/sessions/{session_id} DELETE called")
    if session_id not in SESSIONS:
        return JSONResponse({"error": "Session not found"}, status_code=404)

    session = SESSIONS.pop(session_id)
    try:
        await session["conn"].disconnect()
        print(f"[SERVER] Session {session_id} disconnected")
        response = JSONResponse({"status": "disconnected"})
        return response
    except Exception as e:
        print(f"[SERVER] Error disconnecting session {session_id}: {e}")
        return JSONResponse({"error": str(e)}, status_code=500)
