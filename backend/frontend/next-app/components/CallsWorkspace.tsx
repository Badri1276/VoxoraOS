"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useEmployees } from "@/components/EmployeeProvider";
import { getCalls, type CallRecord } from "@/lib/api";

const formatDuration = (seconds: number | null) => seconds == null ? "—" : `${Math.floor(seconds / 60)}m ${seconds % 60}s`;

export function CallsWorkspace() {
  const { employees } = useEmployees();
  const [calls, setCalls] = useState<CallRecord[]>([]);
  const [search, setSearch] = useState("");
  const [employeeId, setEmployeeId] = useState("");
  const [status, setStatus] = useState("");
  const [outcome, setOutcome] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError(null);
    getCalls({ search, employee_id: employeeId || undefined, status: status || undefined, outcome: outcome || undefined, date_from: dateFrom || undefined, date_to: dateTo || undefined })
      .then(setCalls).catch((issue) => { if (!controller.signal.aborted) setError(issue instanceof Error ? issue.message : "Could not load call activity."); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [search, employeeId, status, outcome, dateFrom, dateTo]);

  return <div className="page-content records-page">
    <div className="records-heading"><div><div className="eyebrow"><span className="eyebrow-dot" />VOICE WORKSPACE</div><h1>Call activity</h1><p className="welcome-subtitle">Review persisted voice sessions, outcomes, and customer requirements.</p></div><span className="records-count">{calls.length} calls</span></div>
    <section className="records-panel">
      <div className="record-filters">
        <label className="record-search"><span>Search</span><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Customer, phone, or call summary" /></label>
        <label><span>Employee</span><select value={employeeId} onChange={e => setEmployeeId(e.target.value)}><option value="">All employees</option>{employees.map(e => <option key={e.id} value={e.id}>{e.name}</option>)}</select></label>
        <label><span>Status</span><select value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>{["completed", "interrupted", "failed", "missed", "incomplete", "in_progress"].map(v => <option key={v} value={v}>{v.replaceAll("_", " ")}</option>)}</select></label>
        <label><span>Outcome</span><select value={outcome} onChange={e => setOutcome(e.target.value)}><option value="">All outcomes</option>{["callback_requested", "appointment_requested", "completed", "interrupted", "failed", "missed"].map(v => <option key={v} value={v}>{v.replaceAll("_", " ")}</option>)}</select></label>
        <label><span>From</span><input type="date" value={dateFrom} onChange={e => setDateFrom(e.target.value)} /></label>
        <label><span>To</span><input type="date" value={dateTo} onChange={e => setDateTo(e.target.value)} /></label>
      </div>
      {error && <div className="records-alert" role="alert">{error}</div>}
      {loading ? <div className="records-state">Loading call history…</div> : calls.length === 0 ? <div className="records-empty"><strong>No calls match these filters.</strong><span>Completed LiveKit sessions will appear here after post-call persistence is configured.</span></div> : <div className="records-table-wrap"><table className="records-table"><thead><tr><th>Customer</th><th>Employee</th><th>Started</th><th>Duration</th><th>Status</th><th>Outcome</th><th /></tr></thead><tbody>{calls.map(call => <tr key={call.call_id}><td><strong>{call.customer_name || "Unknown caller"}</strong><small>{call.customer_phone || call.call_id}</small></td><td>{call.employee_name}</td><td>{new Date(call.started_at).toLocaleString()}</td><td>{formatDuration(call.duration_seconds)}</td><td><span className={`state-chip state-${call.status}`}>{call.status.replaceAll("_", " ")}</span></td><td>{call.outcome?.replaceAll("_", " ") || "—"}</td><td><Link className="text-link" href={`/calls/${encodeURIComponent(call.call_id)}`}>Details →</Link></td></tr>)}</tbody></table></div>}
    </section>
  </div>;
}

