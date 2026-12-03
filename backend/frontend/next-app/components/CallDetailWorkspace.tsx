"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getCall, type CallRecord } from "@/lib/api";

export function CallDetailWorkspace({ callId }: { callId: string }) {
  const [call, setCall] = useState<CallRecord | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  useEffect(() => { getCall(callId).then(setCall).catch(issue => setError(issue instanceof Error ? issue.message : "Could not load this call.")).finally(() => setLoading(false)); }, [callId]);
  let transcript: { role: string; content: string }[] = [];
  if (call?.transcript) { try { transcript = JSON.parse(call.transcript) as typeof transcript; } catch { transcript = []; } }
  return <div className="page-content records-page">
    <Link href="/calls" className="back-link">← Back to call activity</Link>
    {loading ? <div className="records-panel records-state">Loading call details…</div> : error ? <div className="records-alert" role="alert">{error}</div> : call && <>
      <div className="records-heading"><div><div className="eyebrow"><span className="eyebrow-dot" />CALL RECORD</div><h1>{call.customer_name || "Unknown caller"}</h1><p className="welcome-subtitle">{call.employee_name} · {new Date(call.started_at).toLocaleString()} · {call.status.replaceAll("_", " ")}</p></div><span className="records-count">{call.duration_seconds == null ? "Duration unavailable" : `${Math.floor(call.duration_seconds / 60)}m ${call.duration_seconds % 60}s`}</span></div>
      <div className="record-detail-grid"><section className="records-panel"><div className="activity-heading"><div><h2>Conversation summary</h2><p>Generated from transcript when Sarvam is configured; otherwise uses an extractive summary.</p></div></div><p className="record-summary">{call.summary || "No transcript was available to summarize for this session."}</p><div className="record-meta-grid"><div><span>Phone</span><strong>{call.customer_phone || "Unavailable"}</strong></div><div><span>Outcome</span><strong>{call.outcome?.replaceAll("_", " ") || "Unavailable"}</strong></div><div><span>Call ID</span><strong className="record-id">{call.call_id}</strong></div><div><span>Ended</span><strong>{call.ended_at ? new Date(call.ended_at).toLocaleString() : "Not recorded"}</strong></div></div>{call.requirements && <div className="record-requirements"><h3>Customer requirements</h3><p>{call.requirements}</p></div>}{call.lead && <div className="record-requirements"><h3>Related lead</h3><p>{call.lead.status} · {call.lead.priority} priority{call.lead.follow_up_at ? ` · follow-up ${new Date(call.lead.follow_up_at).toLocaleString()}` : ""}</p><Link className="text-link" href={`/leads/${call.lead.id}`}>Open lead →</Link></div>}</section>
      <section className="records-panel transcript-panel"><div className="activity-heading"><div><h2>Transcript</h2><p>Captured conversation text, when provided by the voice session.</p></div></div>{transcript.length ? <ol className="transcript-list">{transcript.map((item, index) => <li className={`transcript-${item.role}`} key={`${index}-${item.role}`}><strong>{item.role === "user" ? (call.customer_name || "Caller") : call.employee_name}</strong><p>{item.content}</p></li>)}</ol> : <div className="records-empty"><strong>No transcript available</strong><span>Some incomplete sessions may not emit text.</span></div>}</section></div>
    </>}
  </div>;
}
