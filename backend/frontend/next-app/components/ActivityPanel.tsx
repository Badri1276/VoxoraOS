"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Icon } from "@/components/Icon";
import { getCalls, type CallRecord } from "@/lib/api";

export function ActivityPanel() {
  const [calls, setCalls] = useState<CallRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  useEffect(() => { getCalls({ limit: 5 }).then(setCalls).catch(() => setError(true)).finally(() => setLoading(false)); }, []);
  return <section className="activity-panel" aria-labelledby="activity-title">
    <div className="activity-heading"><div><h2 id="activity-title">Recent activity</h2><p>Keep up with calls and customer follow-up.</p></div><Link className="button button-secondary" href="/calls">View all activity</Link></div>
    {loading ? <div className="records-state">Loading recent calls…</div> : error ? <div className="records-empty"><strong>Activity is unavailable.</strong><span>Check that the VoxoraOS backend is running.</span></div> : calls.length === 0 ? <div className="empty-activity"><span className="empty-icon"><Icon name="activity" /></span><strong>Your activity will show up here</strong><span>Completed or interrupted employee sessions appear here after they are persisted.</span></div> : <div className="recent-call-list">{calls.map(call => <Link className="recent-call-row" key={call.call_id} href={`/calls/${encodeURIComponent(call.call_id)}`}><span className="empty-icon"><Icon name="activity" /></span><span className="recent-call-copy"><strong>{call.customer_name || "Unknown caller"}</strong><small>{call.employee_name} · {new Date(call.started_at).toLocaleString()}</small></span><span className={`state-chip state-${call.status}`}>{call.status.replaceAll("_", " ")}</span></Link>)}</div>}
  </section>;
}
