"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { useEmployees } from "@/components/EmployeeProvider";
import {
  createKnowledgeSource,
  deleteKnowledgeSource,
  getKnowledgeSource,
  getKnowledgeSources,
  updateKnowledgeSource,
  uploadKnowledgeDocument,
  type KnowledgeSource,
} from "@/lib/api";

type EntryMode = "manual" | "faq" | "document";

const modeLabels: Record<EntryMode, string> = {
  manual: "Business information",
  faq: "Frequently asked question",
  document: "Upload a document",
};

export function KnowledgeWorkspace() {
  const { employees, status: employeeStatus } = useEmployees();
  const [sources, setSources] = useState<KnowledgeSource[]>([]);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [mode, setMode] = useState<EntryMode>("manual");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [question, setQuestion] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [employeeIds, setEmployeeIds] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  async function refreshSources() {
    setLoading(true);
    setError(null);
    try {
      setSources(await getKnowledgeSources());
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Could not load knowledge sources.",
      );
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void refreshSources();
  }, []);

  function resetEditor() {
    setEditingId(null);
    setMode("manual");
    setTitle("");
    setContent("");
    setQuestion("");
    setFile(null);
    setEmployeeIds([]);
    setError(null);
    setNotice(null);
  }

  function toggleEmployee(employeeId: number) {
    setEmployeeIds((current) =>
      current.includes(employeeId)
        ? current.filter((selectedId) => selectedId !== employeeId)
        : [...current, employeeId],
    );
  }

  async function beginEdit(sourceId: number) {
    setError(null);
    setNotice(null);
    try {
      const source = await getKnowledgeSource(sourceId);
      setEditingId(source.id);
      setMode(source.source_type === "faq" ? "faq" : "manual");
      setTitle(source.title);
      setContent(source.content ?? "");
      setQuestion(source.question ?? "");
      setEmployeeIds(source.employee_ids);
      setFile(null);
      document.getElementById("knowledge-editor")?.scrollIntoView({ behavior: "smooth" });
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not open this source.");
    }
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (employeeIds.length === 0) {
      setError("Assign this information to at least one voice employee.");
      return;
    }
    if (mode === "document" && !editingId && !file) {
      setError("Choose a supported document to upload.");
      return;
    }

    setSaving(true);
    try {
      if (editingId) {
        await updateKnowledgeSource(editingId, {
          title: title.trim(),
          content: content.trim(),
          ...(mode === "faq" ? { question: question.trim() } : {}),
          employee_ids: employeeIds,
        });
        setNotice("Knowledge source updated.");
      } else if (mode === "document" && file) {
        await uploadKnowledgeDocument(file, employeeIds, title.trim());
        setNotice("Document uploaded and assigned to the selected employees.");
      } else {
        await createKnowledgeSource({
          title: title.trim(),
          source_type: mode === "faq" ? "faq" : "manual",
          content: content.trim(),
          ...(mode === "faq" ? { question: question.trim() } : {}),
          employee_ids: employeeIds,
        });
        setNotice(mode === "faq" ? "FAQ added to the Knowledge Base." : "Business information saved.");
      }

      setEditingId(null);
      setMode("manual");
      setTitle("");
      setContent("");
      setQuestion("");
      setFile(null);
      setEmployeeIds([]);
      await refreshSources();
    } catch (requestError) {
      setError(
        requestError instanceof Error
          ? requestError.message
          : "Could not save this knowledge source.",
      );
    } finally {
      setSaving(false);
    }
  }

  async function removeSource(source: KnowledgeSource) {
    if (!window.confirm(`Delete “${source.title}” and its searchable content?`)) return;
    setError(null);
    setNotice(null);
    try {
      await deleteKnowledgeSource(source.id);
      if (editingId === source.id) resetEditor();
      setSources((current) => current.filter((item) => item.id !== source.id));
      setNotice("Knowledge source deleted.");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not delete this source.");
    }
  }

  const editingDocument = editingId !== null && sources.some(
    (source) => source.id === editingId && source.source_type === "document",
  );

  return (
    <div className="page-content knowledge-page">
      <div className="knowledge-heading">
        <div>
          <div className="eyebrow"><span className="eyebrow-dot" />YOUR AI WORKSPACE</div>
          <h1>Business Knowledge</h1>
          <p className="welcome-subtitle">Give your voice employees accurate business details to use in customer conversations.</p>
        </div>
        <span className="knowledge-count">{sources.length} {sources.length === 1 ? "source" : "sources"}</span>
      </div>

      {error && <div className="knowledge-alert knowledge-alert-error" role="alert">{error}</div>}
      {notice && <div className="knowledge-alert knowledge-alert-success" role="status">{notice}</div>}

      <div className="knowledge-layout">
        <section className="knowledge-panel knowledge-editor" id="knowledge-editor" aria-labelledby="knowledge-editor-title">
          <div className="knowledge-panel-heading">
            <div>
              <span className="knowledge-eyebrow">{editingId ? "UPDATE A SOURCE" : "ADD TO YOUR KNOWLEDGE"}</span>
              <h2 id="knowledge-editor-title">{editingId ? "Edit knowledge" : "Add knowledge"}</h2>
            </div>
          </div>

          <div className="knowledge-mode-switch" role="tablist" aria-label="Knowledge source type">
            {(["manual", "faq", "document"] as const).map((entryMode) => (
              <button
                key={entryMode}
                type="button"
                role="tab"
                aria-selected={mode === entryMode}
                className={mode === entryMode ? "is-active" : ""}
                disabled={Boolean(editingId) || saving}
                onClick={() => { setMode(entryMode); setError(null); }}
              >
                {modeLabels[entryMode]}
              </button>
            ))}
          </div>

          <form onSubmit={handleSubmit}>
            <div className="knowledge-field">
              <label htmlFor="knowledge-title">Title</label>
              <input
                id="knowledge-title"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                maxLength={160}
                required
                placeholder={mode === "faq" ? "For example, Store opening hours" : "For example, Returns and exchanges"}
                disabled={saving}
              />
            </div>

            {mode === "document" && !editingId ? (
              <div className="knowledge-field">
                <label htmlFor="knowledge-file">Document</label>
                <input
                  id="knowledge-file"
                  type="file"
                  accept=".txt,.md,.csv,.pdf,.docx"
                  onChange={(event) => {
                    const nextFile = event.target.files?.[0] ?? null;
                    setFile(nextFile);
                    if (nextFile && !title) setTitle(nextFile.name.replace(/\.[^.]+$/, ""));
                  }}
                  disabled={saving}
                />
                <small className="knowledge-hint">TXT, Markdown, CSV, PDF, or DOCX · up to 10 MB · text-based documents only.</small>
              </div>
            ) : (
              <>
                {mode === "faq" && (
                  <div className="knowledge-field">
                    <label htmlFor="knowledge-question">Customer question</label>
                    <input
                      id="knowledge-question"
                      value={question}
                      onChange={(event) => setQuestion(event.target.value)}
                      maxLength={1000}
                      required
                      placeholder="What are your opening hours?"
                      disabled={saving}
                    />
                  </div>
                )}
                <div className="knowledge-field">
                  <label htmlFor="knowledge-content">{mode === "faq" ? "Approved answer" : "Business information"}</label>
                  <textarea
                    id="knowledge-content"
                    value={content}
                    onChange={(event) => setContent(event.target.value)}
                    maxLength={250000}
                    rows={mode === "faq" ? 5 : 8}
                    required
                    placeholder={mode === "faq" ? "Add the answer your employees should give." : "Add policies, services, locations, hours, pricing guidance, or other confirmed facts."}
                    disabled={saving}
                  />
                  <div className="knowledge-field-meta">
                    <small className="knowledge-hint">This information is searchable by the employees you assign below.</small>
                    <small>{content.length.toLocaleString()}/250,000</small>
                  </div>
                </div>
              </>
            )}

            {editingDocument && <p className="knowledge-hint knowledge-edit-note">You’re editing extracted text. The original uploaded filename is kept as the source reference.</p>}

            <fieldset className="knowledge-assignments" disabled={saving || employeeStatus !== "success"}>
              <legend>Available to</legend>
              {employeeStatus === "loading" ? (
                <p className="knowledge-hint">Loading voice employees…</p>
              ) : employees.length === 0 ? (
                <p className="knowledge-hint">Create a voice employee before assigning business knowledge.</p>
              ) : (
                <div className="knowledge-employee-list">
                  {employees.map((employee) => (
                    <label key={employee.id} className="knowledge-employee-option">
                      <input
                        type="checkbox"
                        checked={employeeIds.includes(employee.id)}
                        onChange={() => toggleEmployee(employee.id)}
                      />
                      <span><strong>{employee.name}</strong><small>{employee.role}</small></span>
                    </label>
                  ))}
                </div>
              )}
            </fieldset>

            <div className="knowledge-form-actions">
              {editingId && <button className="button button-secondary" type="button" onClick={resetEditor} disabled={saving}>Cancel edit</button>}
              <button className="button button-primary" type="submit" disabled={saving || employees.length === 0 || employeeStatus !== "success"}>
                {saving && <span className="employee-spinner" aria-hidden="true" />}
                {saving ? "Saving…" : editingId ? "Save changes" : mode === "document" ? "Upload document" : mode === "faq" ? "Add FAQ" : "Save information"}
              </button>
            </div>
          </form>
          <p className="knowledge-privacy-note">Knowledge is stored in your local VoxoraOS database and assigned to selected employees.</p>
        </section>

        <section className="knowledge-panel knowledge-sources" aria-labelledby="knowledge-sources-title">
          <div className="knowledge-panel-heading">
            <div>
              <span className="knowledge-eyebrow">MANAGE SOURCES</span>
              <h2 id="knowledge-sources-title">Your knowledge</h2>
            </div>
            <button type="button" className="knowledge-refresh" onClick={() => void refreshSources()} disabled={loading} aria-label="Refresh knowledge sources">↻</button>
          </div>

          {loading ? (
            <div className="knowledge-state"><span className="employee-spinner" aria-hidden="true" />Loading sources…</div>
          ) : sources.length === 0 ? (
            <div className="knowledge-empty">
              <span className="knowledge-empty-icon" aria-hidden="true">▤</span>
              <h3>Your Knowledge Base is empty</h3>
              <p>Add a document, business detail, or FAQ. Assigned employees can use relevant information in their next conversation.</p>
            </div>
          ) : (
            <div className="knowledge-source-list">
              {sources.map((source) => (
                <article className="knowledge-source-card" key={source.id}>
                  <div className="knowledge-source-topline">
                    <span className={`knowledge-kind knowledge-kind-${source.source_type}`}>{source.source_type === "faq" ? "FAQ" : source.source_type === "document" ? "DOCUMENT" : "BUSINESS INFO"}</span>
                    <span className="knowledge-source-size">{source.character_count.toLocaleString()} chars</span>
                  </div>
                  <h3>{source.title}</h3>
                  {source.question && <p className="knowledge-source-question">Q: {source.question}</p>}
                  {source.file_name && <p className="knowledge-source-file">{source.file_name}</p>}
                  <p className="knowledge-source-preview">{source.content_preview}</p>
                  <div className="knowledge-source-employees" aria-label="Assigned employees">
                    {source.employee_names.map((employeeName) => <span key={`${source.id}-${employeeName}`}>{employeeName}</span>)}
                  </div>
                  <div className="knowledge-source-actions">
                    <button className="button button-secondary" type="button" onClick={() => void beginEdit(source.id)}>Edit</button>
                    <button className="knowledge-delete" type="button" onClick={() => void removeSource(source)}>Delete</button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>
      </div>

      {employees.length === 0 && employeeStatus === "success" && (
        <p className="knowledge-create-employee">Need an employee first? <Link href="/employees/new">Create a voice employee</Link>.</p>
      )}
    </div>
  );
}
