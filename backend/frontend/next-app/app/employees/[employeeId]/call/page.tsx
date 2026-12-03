"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Room, RoomEvent, Track } from "livekit-client";
import { AppShell } from "@/components/AppShell";
import { useEmployees } from "@/components/EmployeeProvider";
import { Icon } from "@/components/Icon";
import { createLiveKitToken, finishCallRecord, startCallRecord } from "@/lib/api";

type CallStatus = "idle" | "connecting" | "connected" | "error";

export default function EmployeeCallPage() {
  return (
    <AppShell>
      <EmployeeCallContent />
    </AppShell>
  );
}

function EmployeeCallContent() {
  const params = useParams<{ employeeId: string }>();
  const employeeId = Number(params.employeeId);
  const { employees, status: employeesStatus } = useEmployees();
  const employee = employees.find((item) => item.id === employeeId);
  const roomRef = useRef<Room | null>(null);
  const activeCallIdRef = useRef<string | null>(null);
  const transcriptRef = useRef<Map<string, { role: "user" | "assistant"; content: string }>>(new Map());
  const finishingRef = useRef(false);
  const audioContainerRef = useRef<HTMLDivElement>(null);
  const [callStatus, setCallStatus] = useState<CallStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [transcriptCount, setTranscriptCount] = useState(0);

  const finishRecord = useCallback(async (status: "completed" | "interrupted" | "failed" | "missed") => {
    const callId = activeCallIdRef.current;
    if (!callId || finishingRef.current) return;
    finishingRef.current = true;
    try {
      await finishCallRecord(callId, employeeId, status, Array.from(transcriptRef.current.values()));
      activeCallIdRef.current = null;
    } catch (issue) {
      setError(issue instanceof Error ? `Call ended, but its record could not be saved: ${issue.message}` : "Call ended, but its record could not be saved.");
    } finally {
      finishingRef.current = false;
    }
  }, [employeeId]);

  const disconnect = useCallback(async () => {
    await finishRecord("completed");
    roomRef.current?.disconnect();
    roomRef.current = null;
    if (audioContainerRef.current) audioContainerRef.current.replaceChildren();
    setCallStatus("idle");
  }, [finishRecord]);

  useEffect(() => () => {
    void finishRecord("interrupted");
    roomRef.current?.disconnect();
    roomRef.current = null;
  }, [finishRecord]);

  const connect = async () => {
    if (!Number.isSafeInteger(employeeId) || employeeId < 1 || callStatus === "connecting") return;
    setCallStatus("connecting");
    setError(null);
    let room: Room | null = null;
    try {
      const session = await createLiveKitToken(employeeId);
      await startCallRecord(session.room, employeeId);
      activeCallIdRef.current = session.room;
      transcriptRef.current.clear();
      setTranscriptCount(0);
      finishingRef.current = false;
      room = new Room();
      roomRef.current = room;
      room.on(RoomEvent.TranscriptionReceived, (segments, participant) => {
        if (!participant) return;
        const role = participant.identity === room?.localParticipant.identity ? "user" : "assistant";
        for (const segment of segments) {
          if (segment.final && segment.text.trim()) transcriptRef.current.set(segment.id, { role, content: segment.text.trim() });
        }
        setTranscriptCount(transcriptRef.current.size);
      });
      room.on(RoomEvent.TrackSubscribed, (track, _publication, participant) => {
        if (track.kind !== Track.Kind.Audio || !audioContainerRef.current) return;
        const audio = track.attach();
        audio.autoplay = true;
        audio.setAttribute("aria-label", `Audio from ${participant.identity}`);
        audioContainerRef.current.appendChild(audio);
      });
      room.on(RoomEvent.TrackUnsubscribed, (track) => {
        track.detach().forEach((element) => element.remove());
      });
      room.on(RoomEvent.Disconnected, () => {
        if (activeCallIdRef.current && !finishingRef.current) void finishRecord(transcriptRef.current.size ? "interrupted" : "missed");
        roomRef.current = null;
        setCallStatus("idle");
      });
      await room.connect(session.url, session.token);
      await room.localParticipant.setMicrophoneEnabled(true);
      setCallStatus("connected");
    } catch (caught) {
      await finishRecord("failed");
      room?.disconnect();
      roomRef.current = null;
      setCallStatus("error");
      setError(caught instanceof Error ? caught.message : "Could not connect to the voice session.");
    }
  };

  return (
    <main className="call-session-page">
      <Link className="call-back-link" href="/">
        Back to dashboard
      </Link>
      <section className="activity-panel call-session-card" aria-labelledby="call-title">
        <div className="call-session-icon"><Icon name="voice" /></div>
        <p className="call-session-eyebrow">VOICE EMPLOYEE</p>
        <h1 id="call-title">{employee ? employee.name : "Voice session"}</h1>
        <p className="call-session-description">
          {employee
            ? `${employee.role} · ${employee.language}`
            : employeesStatus === "loading"
              ? "Loading employee details…"
              : "This employee could not be found in your workspace."}
        </p>

        <div className={`call-status call-status-${callStatus}`} role={callStatus === "error" ? "alert" : "status"}>
          <span className="call-status-dot" aria-hidden="true" />
          {callStatus === "connected"
            ? `Connected. You can start speaking.${transcriptCount ? ` ${transcriptCount} transcript turns captured.` : ""}`
            : callStatus === "connecting"
              ? "Connecting and requesting microphone access…"
              : callStatus === "error"
                ? error
                : "Your microphone will be enabled after you connect."}
        </div>

        {employee && (
          <div className="call-session-actions">
            {callStatus === "connected" ? (
              <button className="button button-secondary" type="button" onClick={() => void disconnect()}>
                End voice session
              </button>
            ) : (
              <button
                className="button button-primary"
                type="button"
                onClick={connect}
                disabled={callStatus === "connecting" || employeesStatus !== "success"}
              >
                {callStatus === "connecting" ? "Connecting…" : "Connect to employee"}
              </button>
            )}
          </div>
        )}
        <div ref={audioContainerRef} className="call-audio-container" />
      </section>
    </main>
  );
}
