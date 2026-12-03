"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useEmployees } from "@/components/EmployeeProvider";
import { getLead, updateLead, type Lead } from "@/lib/api";

const localDateTime = (value: string | null) => value ? new Date(new Date(value).getTime() - new Date(value).getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";

export function LeadDetailWorkspace({ leadId }: { leadId: number }) {
  const { employees } = useEmployees();
  const [lead, setLead] = useState<Lead | null>(null);
  const [draft, setDraft] = useState<Partial<Lead>>({});
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  useEffect(() => { getLead(leadId).then(value => { setLead(value); setDraft(value); }).catch(issue => setError(issue instanceof Error ? issue.message : "Could not load this lead.")).finally(() => setLoading(false)); }, [leadId]);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!lead) return; setSaving(true); setError(null); setNotice(null);
    try {
      const saved = await updateLead(lead.id, { employee_id: Number(draft.employee_id), customer_name: draft.customer_name || null, phone: draft.phone || null, property_type: draft.property_type || null, location: draft.location || null, bhk: draft.bhk || null, budget: draft.budget || null, timeline: draft.timeline || null, requirements: draft.requirements || null, intent: draft.intent || null, status: draft.status, priority: draft.priority, follow_up_at: draft.follow_up_at ? new Date(draft.follow_up_at).toISOString() : null, notes: draft.notes || null });
      setLead(saved); setDraft(saved); setNotice("Lead changes saved.");
    } catch (issue) { setError(issue instanceof Error ? issue.message : "Could not update this lead."); }
    finally { setSaving(false); }
  }
  return <div className="page-content records-page"><Link href="/leads" className="back-link">← Back to leads</Link>{loading ? <div className="records-state">Loading lead…</div> : error && !lead ? <div role="alert" className="records-alert">{error}</div> : lead && <>
    <div className="records-heading"><div><div className="eyebrow"><span className="eyebrow-dot" />LEAD DETAILS</div><h1>{lead.customer_name || "Customer name unavailable"}</h1><p className="welcome-subtitle">Created {new Date(lead.created_at).toLocaleString()} · {lead.status} · {lead.priority} priority</p></div><span className="records-count">Lead #{lead.id}</span></div>
    {error && <div role="alert" className="records-alert">{error}</div>}{notice && <div role="status" className="records-notice">{notice}</div>}
    <section className="records-panel"><form className="lead-form" onSubmit={submit}>
      <label><span>Assigned employee</span><select value={draft.employee_id ?? lead.employee_id} onChange={e => setDraft({...draft, employee_id:Number(e.target.value)})}>{employees.map(e => <option key={e.id} value={e.id}>{e.name} · {e.role}</option>)}</select></label>
      <label><span>Customer name</span><input value={draft.customer_name ?? ""} onChange={e => setDraft({...draft, customer_name:e.target.value})} /></label><label><span>Phone</span><input value={draft.phone ?? ""} onChange={e => setDraft({...draft, phone:e.target.value})} /></label><label><span>Budget</span><input value={draft.budget ?? ""} onChange={e => setDraft({...draft, budget:e.target.value})} /></label><label><span>Location</span><input value={draft.location ?? ""} onChange={e => setDraft({...draft, location:e.target.value})} /></label><label><span>Property type</span><input value={draft.property_type ?? ""} onChange={e => setDraft({...draft, property_type:e.target.value})} /></label><label><span>BHK</span><input type="number" min="1" max="20" value={draft.bhk ?? ""} onChange={e => setDraft({...draft, bhk:e.target.value ? Number(e.target.value) : null})} /></label><label><span>Customer intent</span><input value={draft.intent ?? ""} onChange={e => setDraft({...draft, intent:e.target.value})} /></label><label><span>Timeline</span><input value={draft.timeline ?? ""} onChange={e => setDraft({...draft, timeline:e.target.value})} /></label>
      <label><span>Status</span><select value={draft.status ?? lead.status} onChange={e => setDraft({...draft, status:e.target.value as Lead["status"]})}>{["new", "qualified", "contacted", "converted", "lost"].map(x => <option key={x}>{x}</option>)}</select></label><label><span>Priority</span><select value={draft.priority ?? lead.priority} onChange={e => setDraft({...draft, priority:e.target.value as Lead["priority"]})}>{["low", "normal", "high"].map(x => <option key={x}>{x}</option>)}</select></label><label><span>Follow-up date</span><input type="datetime-local" value={localDateTime(draft.follow_up_at ?? lead.follow_up_at)} onChange={e => setDraft({...draft, follow_up_at:e.target.value || null})} /></label>
      <label className="lead-form-wide"><span>Requirements</span><textarea value={draft.requirements ?? ""} onChange={e => setDraft({...draft, requirements:e.target.value})} maxLength={5000} /></label><label className="lead-form-wide"><span>Notes</span><textarea value={draft.notes ?? ""} onChange={e => setDraft({...draft, notes:e.target.value})} maxLength={5000} /></label><div className="lead-form-actions"><button className="button button-primary" disabled={saving}>{saving ? "Saving…" : "Save changes"}</button></div>
    </form></section>
    <section className="records-panel lead-related-calls"><div className="activity-heading"><div><h2>Related calls</h2><p>Calls linked by this lead’s captured conversation ID.</p></div></div>{lead.calls?.length ? lead.calls.map(call => <Link className="related-call" key={call.call_id} href={`/calls/${encodeURIComponent(call.call_id)}`}><span><strong>{new Date(call.started_at).toLocaleString()}</strong><small>{call.summary || "No summary available"}</small></span><span className="state-chip">{call.status}</span></Link>) : <div className="records-empty"><strong>No linked calls</strong><span>This lead has no persisted call record yet.</span></div>}</section>
  </>}</div>;
}
