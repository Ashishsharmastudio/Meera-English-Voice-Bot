"use client";

import { useRef, useState } from "react";
import { PipecatClient } from "@pipecat-ai/client-js";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";

export default function Home() {
  const [status, setStatus] = useState("idle");
  const [micEnabled, setMicEnabled] = useState(true);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const pcClientRef = useRef<any>(null);
  const speakingTimeoutRef = useRef<NodeJS.Timeout | null>(null);

  const baseUrl = process.env.NEXT_PUBLIC_BACKEND_URL || "http://localhost:8000";

  // Function to show speaking indicator
  const showSpeakingIndicator = () => {
    setIsSpeaking(true);
    // Clear any existing timeout
    if (speakingTimeoutRef.current) {
      clearTimeout(speakingTimeoutRef.current);
    }
    // Hide indicator after 1 second of no speech
    speakingTimeoutRef.current = setTimeout(() => {
      setIsSpeaking(false);
    }, 1000);
  };

  async function connect() {
    console.clear();
    setStatus("connecting…");
    try {
      console.log("[CLIENT] creating PipecatClient + SmallWebRTCTransport");
      
      const pcClient = new PipecatClient({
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
            pcClientRef.current = null;
            setIsSpeaking(false);
            if (speakingTimeoutRef.current) {
              clearTimeout(speakingTimeoutRef.current);
            }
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
          onError: (err: any) => {
            console.error("[CALLBACK] error", err);
            setStatus("error: " + (err?.message || "unknown"));
          },
        },
      });

      const endpointUrl = `${baseUrl}/api/start`;
      console.log("[CLIENT] starting bot and connecting via endpoint", endpointUrl);
      
      await pcClient.startBotAndConnect({
        endpoint: endpointUrl,
      });

      pcClientRef.current = pcClient;
      console.log("[CLIENT] connection established");
      setStatus("connected ✅");
    } catch (e: any) {
      console.error("[CLIENT ERROR]", e);
      setStatus("failed: " + (e?.message || "unknown"));
    }
  }

  async function disconnect() {
    if (!pcClientRef.current) return;
    console.log("[CLIENT] disconnecting");
    try {
      await pcClientRef.current.disconnect();
      pcClientRef.current = null;
      setStatus("disconnected");
      setIsSpeaking(false);
      if (speakingTimeoutRef.current) {
        clearTimeout(speakingTimeoutRef.current);
      }
    } catch (e: any) {
      console.error("[CLIENT] disconnect error", e);
    }
  }

  async function toggleMic() {
    if (!pcClientRef.current) return;
    const newState = !micEnabled;
    console.log("[CLIENT] toggling mic, newState:", newState);
    await pcClientRef.current.setMicEnabled(newState);
    setMicEnabled(newState);
    console.log("[MIC]", newState ? "enabled" : "disabled");
  }

  return (
    <main
      className="min-h-screen bg-cover bg-center flex items-center justify-center text-white"
      style={{
        backgroundImage:
          "url('https://images.unsplash.com/photo-1504674900247-0877df9cc836?auto=format&fit=crop&w=1600&q=80')",
      }}
    >
      <div className="bg-black/60 backdrop-blur-md rounded-xl p-8 shadow-2xl max-w-md text-center">
        <h1 className="text-3xl font-bold mb-3">
          Meera — English-only CPA Intro
        </h1>
        <p className="text-gray-300 mb-6">
          Click Connect, allow mic, and speak.<br />
          Meera is brief and tries to schedule a call.
        </p>

        {/* Speaking indicator */}
        {isSpeaking && (
          <div className="mb-4 p-3 bg-blue-500/30 rounded-lg animate-pulse">
            <span className="font-semibold">🎤 Speaking...</span>
          </div>
        )}

        <div className="flex justify-center gap-4 mb-6">
          <button
            onClick={connect}
            disabled={status.includes("connected")}
            className={`px-6 py-3 rounded-lg font-semibold transition ${
              status.includes("connected")
                ? "bg-green-500/50 cursor-not-allowed"
                : "bg-green-600 hover:bg-green-700"
            }`}
          >
            Connect
          </button>

          <button
            onClick={disconnect}
            disabled={!status.includes("connected")}
            className={`px-6 py-3 rounded-lg font-semibold transition ${
              status.includes("connected")
                ? "bg-red-600 hover:bg-red-700"
                : "bg-gray-500/40 cursor-not-allowed"
            }`}
          >
            Disconnect
          </button>

          <button
            onClick={toggleMic}
            disabled={!status.includes("connected")}
            className={`px-6 py-3 rounded-lg font-semibold transition ${
              status.includes("connected")
                ? micEnabled
                  ? "bg-yellow-600 hover:bg-yellow-700"
                  : "bg-blue-500 hover:bg-blue-600"
                : "bg-gray-500/40 cursor-not-allowed"
            }`}
          >
            {micEnabled ? "Mute Mic" : "Unmute Mic"}
          </button>
        </div>

        <pre className="text-lg bg-gray-800/40 p-3 rounded-lg">
          Status: {status}
        </pre>

        <audio ref={audioRef} autoPlay playsInline className="w-full mt-4" />
      </div>
    </main>
  );
}