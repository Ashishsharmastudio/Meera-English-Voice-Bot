"use client";

import { useRef, useState } from "react";
import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";

interface Offer {
  sdp: string;
  type: string;
  [key: string]: any;
}

export default function Home() {
  const [status, setStatus] = useState("idle");
  const [micEnabled, setMicEnabled] = useState(true);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pcClientRef = useRef<any>(null);

  const baseUrl =
    process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

  async function postJSON(url: string, body: object): Promise<any> {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    console.log("[HTTP]", url, resp.status, data);
    return data;
  }

  async function connect() {
    console.clear();
    setStatus("connecting…");
    try {
      console.log("[CLIENT] creating PipecatClient + SmallWebRTCTransport (TSX)");

      // ✅ FIX 1: proper RTCIceServer object
      const pcClient: any = new PipecatClient({
        transport: new SmallWebRTCTransport({
          iceServers: [{ urls: "stun:stun.l.google.com:19302" }],
        }),
        enableMic: true,
        enableCam: false,
        callbacks: {
          onConnected: () => {
            console.log("[CALLBACK] connected");
            setStatus("connected ✅");
          },
          onDisconnected: () => {
            console.log("[CALLBACK] disconnected");
            setStatus("disconnected");
          },
          onTrackStarted: (track: MediaStreamTrack, participant: any) => {
            console.log("[CALLBACK] onTrackStarted", track.kind);
            if (participant.local || track.kind !== "audio") return;
            if (audioRef.current) {
              audioRef.current.srcObject = new MediaStream([track]);
              audioRef.current
                .play()
                .catch((e) => console.warn("[AUDIO PLAY ERROR]", e));
            }
          },
          // ✅ FIX 2: relax type to any
          onError: (err: any) => {
            console.error("[CALLBACK] error", err);
            setStatus("error: " + (err?.message || "unknown"));
          },
        },
      });

      console.log("[CLIENT] generating offer…");
      // ✅ FIX 3: cast to any for JS SDK methods
      const offer: Offer = await (pcClient as any).createOffer();

      console.log("[CLIENT] sending offer to backend", baseUrl);
      const answer = await postJSON(`${baseUrl}/api/offer`, offer);

      if (!answer?.sdp) throw new Error("Invalid answer from server");

      console.log("[CLIENT] setting remote description");
      await (pcClient as any).setRemoteDescription(answer);

      pcClientRef.current = pcClient;
      setStatus("connected ✅");
    } catch (e: any) {
      console.error("[CLIENT ERROR]", e);
      setStatus("failed: " + e.message);
    }
  }

  async function toggleMic() {
    if (!pcClientRef.current) return;
    const newState = !pcClientRef.current.getMicEnabled();
    await pcClientRef.current.setMicEnabled(newState);
    setMicEnabled(newState);
    console.log("[MIC]", newState ? "enabled" : "disabled");
  }

  return (
    <main style={{ padding: 24, fontFamily: "system-ui" }}>
      <h1>Meera — English-only CPA Intro</h1>
      <p>
        Click connect, allow mic, and speak. Meera is brief and tries to schedule a call.
      </p>

      <div style={{ margin: "1em 0" }}>
        <button onClick={connect} disabled={status.includes("connected")}>
          Connect
        </button>{" "}
        <button onClick={toggleMic} disabled={!status.includes("connected")}>
          {micEnabled ? "Mute Mic" : "Unmute Mic"}
        </button>
      </div>

      <pre>Status: {status}</pre>
      <audio ref={audioRef} autoPlay playsInline />
    </main>
  );
}
