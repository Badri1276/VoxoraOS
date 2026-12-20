"use client";

import { useCallback, useEffect, useState } from "react";
import { getWorkflowExecutions, getWorkflows, retryWorkflowEvent, setWorkflowEnabled, type WorkflowEvent, type WorkflowTemplate } from "@/lib/api";

const hiddenWorkflowSlugs = new Set([
  "missed-call-recovery",
  "appointment-reminder",
  "automated-meeting-scheduling",
  "customer-callback-notification",
  "ai-call-analysis-crm-enrichment",
]);
const hiddenEventTypes = new Set([
  "call.missed",
  "call.failed",
  "appointment.requested",
  "meeting.requested",
  "follow_up.due",
  "follow_up.scheduled",
  "callback.requested",
  "call.analysis.requested",
]);

export function WorkflowWorkspace() {
  const [templates, setTemplates] = useState<WorkflowTemplate[]>([]);
  const [events, setEvents] = useState<WorkflowEvent[]>([]);
  const [configured, setConfigured] = useState(false);
  const [loading, setLoading] = useState(true);
  const [savingSlug, setSavingSlug] = useState<string | null>(null);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    setError(null);
    try {
      const [overview, history] = await Promise.all([getWorkflows(), getWorkflowExecutions()]);
      setTemplates(overview.templates); setEvents(history); setConfigured(overview.connection.configured);
    } catch (issue) { setError(issue instanceof Error ? issue.message : "Could not load workflow status."); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  async function toggle(template: WorkflowTemplate) {
    setSavingSlug(template.slug); setError(null);
    try { await setWorkflowEnabled(template.slug, !template.enabled); setTemplates(current => current.map(item => item.slug === template.slug ? {...item, enabled:!item.enabled} : item)); }
    catch (issue) { setError(issue instanceof Error ? issue.message : "Could not update workflow setting."); }
    finally { setSavingSlug(null); }
  }
  async function retry(event: WorkflowEvent) {
    setRetryingId(event.id); setError(null); setNotice(null);
    try { await retryWorkflowEvent(event.id); setNotice("Webhook delivery retry queued."); await refresh(); }
    catch (issue) { setError(issue instanceof Error ? issue.message : "Could not retry this event."); }
    finally { setRetryingId(null); }
  }
  const statusText: Record<string,string> = { delivered:"Webhook accepted", waiting_configuration:"Waiting for n8n configuration", failed:"Delivery failed", dispatching:"Sending", pending:"Queued", disabled:"Workflow disabled", received:"Callback accepted" };
  const visibleTemplates = templates.filter(template => !hiddenWorkflowSlugs.has(template.slug));
  const visibleEvents = events.filter(event => !hiddenEventTypes.has(event.event_type));

  return <div className="page-content records-page workflow-page">
    <div className="records-heading"><div><div className="eyebrow"><span className="eyebrow-dot" />BUSINESS AUTOMATION</div><h1>Workflow automation</h1><p className="welcome-subtitle">Send post-call business events to n8n. Realtime voice stays on the LiveKit path.</p></div><span className={`connection-badge ${configured ? "is-configured" : ""}`}><i />{configured ? "Webhook configured" : "Setup required"}</span></div>
    {error && <div className="records-alert" role="alert">{error}</div>}{notice && <div className="records-notice" role="status">{notice}</div>}
    {!configured && <section className="workflow-setup"><div><div className="workflow-setup-eyebrow">CONNECTION SETUP</div><h2>Connect an n8n webhook</h2><p>Set <code>N8N_WEBHOOK_URL</code> and <code>N8N_WEBHOOK_SECRET</code> in the backend environment, then restart FastAPI. Requests include an HMAC signature and stable idempotency key. Secrets and endpoint values are never displayed here.</p><p>Events stay in the local outbox until the connection is configured. Each template below is a blueprint and must also be built or imported in your n8n instance.</p></div><span className="workflow-setup-mark">↗</span></section>}
    <section className="workflow-section-heading"><div><h2>Outbound calling integration</h2><p>Website enquiries use the existing consent-protected lead-call path.</p></div></section>
    <div className="workflow-grid">
      <article className="workflow-card">
        <div className="workflow-card-top"><span className="workflow-icon">↗</span><span className="workflow-label">Integrated path</span></div>
        <h3>Form enquiry → AI outbound call</h3>
        <p>The n8n enquiry form sends the lead to FastAPI. Consent, phone format, tenant policy, idempotency, and authorization are checked before dispatch through the existing LiveKit → Twilio SIP route.</p>
        <div className="workflow-event">Dispatch <code>requires backend authorization</code></div>
        <div className="workflow-card-bottom"><span>Call gates control dispatch</span></div>
      </article>
    </div>
    <div className="workflow-section-heading"><div><h2>Starter templates</h2><p>Enable the event types you intend to handle in n8n.</p></div><span>{visibleTemplates.filter(item => item.enabled).length} enabled</span></div>
    {loading ? <div className="records-state">Loading workflow settings…</div> : <div className="workflow-grid">{visibleTemplates.map(template => <article className="workflow-card" key={template.slug}><div className="workflow-card-top"><span className="workflow-icon">⌘</span><span className={`workflow-label ${template.is_imported ? "workflow-live" : ""}`}>{template.is_imported ? "Imported" : "Blueprint"}</span></div><h3>{template.name}</h3><p>{template.description}</p><div className="workflow-event">Event <code>{template.event_type}</code></div><div className="workflow-card-bottom"><span>{template.setup_status === "ready_to_configure" ? "Connection configured" : "n8n setup required"}</span><button className={`toggle-button ${template.enabled ? "is-on" : ""}`} type="button" role="switch" aria-checked={template.enabled} aria-label={`${template.enabled ? "Disable" : "Enable"} ${template.name}`} onClick={() => void toggle(template)} disabled={savingSlug === template.slug}><i /></button></div></article>)}</div>}
    <section className="records-panel workflow-history"><div className="activity-heading"><div><h2>Webhook delivery history</h2><p>Shows VoxoraOS outbox delivery and accepted callbacks, not downstream n8n node execution results.</p></div><button type="button" className="button button-secondary" onClick={() => void refresh()} disabled={loading}>Refresh</button></div>
      {loading ? <div className="records-state">Loading history…</div> : visibleEvents.length === 0 ? <div className="records-empty"><strong>No workflow events yet</strong><span>Call and lead events will be listed here as they occur.</span></div> : <div className="records-table-wrap"><table className="records-table"><thead><tr><th>Event</th><th>Status</th><th>Attempts</th><th>Last update</th><th>Details</th></tr></thead><tbody>{visibleEvents.map(event => <tr key={event.id}><td><strong>{event.event_type}</strong><small>{event.event_key}</small></td><td><span className={`state-chip state-${event.status}`}>{statusText[event.status] || event.status}</span></td><td>{event.attempts}</td><td>{new Date(event.updated_at).toLocaleString()}</td><td>{event.last_error || (event.response_code ? `HTTP ${event.response_code}` : "—")}{["failed", "waiting_configuration"].includes(event.status) && <button className="text-button" disabled={retryingId === event.id} onClick={() => void retry(event)}>{retryingId === event.id ? "Retrying…" : "Retry"}</button>}</td></tr>)}</tbody></table></div>}
    </section>
  </div>;
}
