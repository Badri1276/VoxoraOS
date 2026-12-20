"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useEmployees } from "@/components/EmployeeProvider";
import { createLead, getLeads, updateLead, type Lead, type LeadPriority, type LeadStatus } from "@/lib/api";

const statuses: LeadStatus[] = ["new", "qualified", "contacted", "converted", "lost"];
const priorities: LeadPriority[] = ["low", "normal", "high"];

export function LeadsWorkspace() {
  const { employees } = useEmployees();
  const [leads, setLeads] = useState<Lead[]>([]);
  const [search, setSearch] = useState("");
  const [employeeId, setEmployeeId] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState({ employee_id: "", customer_name: "", phone: "", budget: "", location: "", property_type: "", bhk: "", intent: "", requirements: "", priority: "normal" as LeadPriority, notes: "" });

  const refresh = useCallback(async () => {
    setLoading(true); setError(null);
    try { setLeads(await getLeads({ search, employee_id: employeeId ? Number(employeeId) : undefined, status: status || undefined, priority: priority || undefined })); }
    catch (issue) { setError(issue instanceof Error ? issue.message : "Could not load leads."); }
    finally { setLoading(false); }
  }, [search, employeeId, status, priority]);
  useEffect(() => { void refresh(); }, [refresh]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setError(null); setNotice(null);
    if (!draft.employee_id) { setError("Choose an employee for this lead."); return; }
    setSaving(true);
    try {
      if (draft.phone.trim() && !/^\+[1-9]\d{6,14}$/.test(draft.phone.trim())) { setError("Enter the phone number with a country code, for example +14155552671."); return; }
      await createLead({ employee_id: Number(draft.employee_id), customer_name: draft.customer_name || null, phone: draft.phone.trim() || null, budget: draft.budget || null, location: draft.location || null, property_type: draft.property_type || null, bhk: draft.bhk ? Number(draft.bhk) : null, intent: draft.intent || null, requirements: draft.requirements || null, priority: draft.priority, notes: draft.notes || null });
      setNotice("Lead saved."); setCreating(false); setDraft({ employee_id: "", customer_name: "", phone: "", budget: "", location: "", property_type: "", bhk: "", intent: "", requirements: "", priority: "normal", notes: "" }); await refresh();
    } catch (issue) { setError(issue instanceof Error ? issue.message : "Could not save this lead."); }
    finally { setSaving(false); }
  }

  async function changeStatus(lead: Lead, next: LeadStatus) {
    setError(null);
    try { const saved = await updateLead(lead.id, { status: next }); setLeads(current => current.map(item => item.id === saved.id ? saved : item)); }
    catch (issue) { setError(issue instanceof Error ? issue.message : "Could not update lead status."); }
  }

  return <div className="page-content records-page">
    <div className="records-heading"><div><div className="eyebrow"><span className="eyebrow-dot" />CUSTOMER PIPELINE</div><h1>Leads</h1><p className="welcome-subtitle">Manage information captured by your voice employees and your team.</p></div><button className="button button-primary" onClick={() => setCreating(value => !value)} type="button">{creating ? "Close form" : "+ Add lead"}</button></div>
    {error && <div className="records-alert" role="alert">{error}</div>}{notice && <div className="records-notice" role="status">{notice}</div>}
    {creating && <section className="records-panel lead-create-panel"><div className="activity-heading"><div><h2>New lead</h2><p>Leave unknown details blank. They can be completed later.</p></div></div><form onSubmit={submit} className="lead-form">
      <label><span>AI employee *</span><select required value={draft.employee_id} onChange={e => setDraft({...draft, employee_id:e.target.value})}><option value="">Choose employee</option>{employees.map(item => <option key={item.id} value={item.id}>{item.name} · {item.role}</option>)}</select></label>
      <label><span>Customer name</span><input value={draft.customer_name} onChange={e => setDraft({...draft, customer_name:e.target.value})} maxLength={100} /></label><label><span>Phone</span><input type="tel" inputMode="tel" value={draft.phone} onChange={e => setDraft({...draft, phone:e.target.value})} maxLength={30} placeholder="+14155552671" aria-describedby="lead-phone-hint" /><small id="lead-phone-hint">Include the country code, starting with + (for example, +14155552671).</small></label><label><span>Budget</span><input value={draft.budget} onChange={e => setDraft({...draft, budget:e.target.value})} maxLength={100} /></label><label><span>Preferred location</span><input value={draft.location} onChange={e => setDraft({...draft, location:e.target.value})} maxLength={150} /></label><label><span>Property type</span><input value={draft.property_type} onChange={e => setDraft({...draft, property_type:e.target.value})} maxLength={80} /></label><label><span>BHK</span><input type="number" min="1" max="20" value={draft.bhk} onChange={e => setDraft({...draft, bhk:e.target.value})} /></label><label><span>Intent</span><input value={draft.intent} onChange={e => setDraft({...draft, intent:e.target.value})} maxLength={80} placeholder="For example, buying" /></label><label><span>Priority</span><select value={draft.priority} onChange={e => setDraft({...draft, priority:e.target.value as LeadPriority})}>{priorities.map(value => <option key={value} value={value}>{value}</option>)}</select></label><label className="lead-form-wide"><span>Requirements</span><textarea value={draft.requirements} onChange={e => setDraft({...draft, requirements:e.target.value})} maxLength={5000} /></label><label className="lead-form-wide"><span>Notes</span><textarea value={draft.notes} onChange={e => setDraft({...draft, notes:e.target.value})} maxLength={5000} /></label><div className="lead-form-actions"><button className="button button-primary" disabled={saving || employees.length === 0}>{saving ? "Saving…" : "Save lead"}</button></div>
    </form></section>}
    <section className="records-panel"><div className="record-filters"><label className="record-search"><span>Search</span><input value={search} onChange={e => setSearch(e.target.value)} placeholder="Name, phone, location, or requirements" /></label><label><span>Employee</span><select value={employeeId} onChange={e => setEmployeeId(e.target.value)}><option value="">All employees</option>{employees.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label><label><span>Status</span><select value={status} onChange={e => setStatus(e.target.value)}><option value="">All statuses</option>{statuses.map(value => <option key={value}>{value}</option>)}</select></label><label><span>Priority</span><select value={priority} onChange={e => setPriority(e.target.value)}><option value="">All priorities</option>{priorities.map(value => <option key={value}>{value}</option>)}</select></label></div>
      {loading ? <div className="records-state">Loading leads…</div> : leads.length === 0 ? <div className="records-empty"><strong>No leads found.</strong><span>Leads appear after real customer details are captured, or you can add one manually.</span></div> : <div className="records-table-wrap"><table className="records-table"><thead><tr><th>Customer</th><th>Requirements</th><th>Employee</th><th>Status</th><th>Priority</th><th>Follow-up</th><th /></tr></thead><tbody>{leads.map(lead => <tr key={lead.id}><td><strong>{lead.customer_name || "Name unavailable"}</strong><small>{lead.phone || "Phone unavailable"}</small></td><td>{[lead.property_type, lead.bhk ? `${lead.bhk} BHK` : null, lead.location, lead.budget].filter(Boolean).join(" · ") || "No requirements yet"}</td><td>{employees.find(e => e.id === lead.employee_id)?.name || `Employee ${lead.employee_id}`}</td><td><select aria-label={`Status for ${lead.customer_name || `lead ${lead.id}`}`} className="inline-select" value={lead.status} onChange={e => void changeStatus(lead, e.target.value as LeadStatus)}>{statuses.map(value => <option key={value}>{value}</option>)}</select></td><td>{lead.priority}</td><td>{lead.follow_up_at ? new Date(lead.follow_up_at).toLocaleString() : "—"}</td><td><Link className="text-link" href={`/leads/${lead.id}`}>Details →</Link></td></tr>)}</tbody></table></div>}
    </section>
  </div>;
}
