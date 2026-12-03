"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEmployees } from "@/components/EmployeeProvider";
import { deleteEmployee, updateEmployee, type Employee, type EmployeeUpdateInput } from "@/lib/api";
import { validateEmployeeFields } from "@/lib/employeeValidation";

function formatDate(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Date unavailable"
    : new Intl.DateTimeFormat(undefined, {
        year: "numeric",
        month: "long",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      }).format(date);
}

function employeeDraft(employee: Employee): EmployeeUpdateInput {
  return {
    name: employee.name,
    role: employee.role,
    instructions: employee.instructions,
    language: employee.language,
    code_mixing: employee.code_mixing,
    voice: employee.voice,
  };
}

function EmployeeFields({
  employee,
  errors,
  disabled,
  onChange,
}: {
  employee: EmployeeUpdateInput;
  errors: Record<string, string>;
  disabled: boolean;
  onChange: (field: keyof EmployeeUpdateInput, value: string | boolean) => void;
}) {
  const languages: [string, string][] = [
    ["English", "en-IN"], ["Hindi", "hi-IN"], ["Bengali", "bn-IN"],
    ["Marathi", "mr-IN"], ["Gujarati", "gu-IN"], ["Punjabi", "pa-IN"],
    ["Kannada", "kn-IN"], ["Telugu", "te-IN"], ["Tamil", "ta-IN"],
    ["Malayalam", "ml-IN"],
  ];
  const voices = ["Nalini"];

  return (
    <>
      <div className="employee-detail-field">
        <label htmlFor="detail-name">Name</label>
        <input
          id="detail-name"
          maxLength={80}
          value={employee.name ?? ""}
          onChange={(event) => onChange("name", event.target.value)}
          aria-invalid={Boolean(errors.name)}
          aria-describedby={errors.name ? "detail-name-error" : undefined}
          disabled={disabled}
        />
        {errors.name && <small className="field-error" id="detail-name-error">{errors.name}</small>}
      </div>
      <div className="employee-detail-field">
        <label htmlFor="detail-role">Role</label>
        <input
          id="detail-role"
          maxLength={100}
          value={employee.role ?? ""}
          onChange={(event) => onChange("role", event.target.value)}
          aria-invalid={Boolean(errors.role)}
          aria-describedby={errors.role ? "detail-role-error" : undefined}
          disabled={disabled}
        />
        {errors.role && <small className="field-error" id="detail-role-error">{errors.role}</small>}
      </div>
      <div className="employee-detail-field employee-detail-field-wide">
        <label htmlFor="detail-instructions">Instructions</label>
        <textarea
          id="detail-instructions"
          rows={6}
          maxLength={5000}
          value={employee.instructions ?? ""}
          onChange={(event) => onChange("instructions", event.target.value)}
          aria-invalid={Boolean(errors.instructions)}
          aria-describedby={errors.instructions ? "detail-instructions-error" : undefined}
          disabled={disabled}
        />
        {errors.instructions && <small className="field-error" id="detail-instructions-error">{errors.instructions}</small>}
      </div>
      <div className="employee-detail-field">
        <label htmlFor="detail-language">Language</label>
        <select
          id="detail-language"
          value={employee.language ?? ""}
          onChange={(event) => onChange("language", event.target.value)}
          aria-invalid={Boolean(errors.language)}
          aria-describedby={errors.language ? "detail-language-error" : undefined}
          disabled={disabled}
        >
          {!languages.some(([, code]) => code === employee.language) && employee.language && <option value={employee.language}>Current ({employee.language})</option>}
          {languages.map(([label, code]) => <option key={code} value={code}>{label}</option>)}
        </select>
        {errors.language && <small className="field-error" id="detail-language-error">{errors.language}</small>}
      </div>
      <div className="employee-detail-field">
        <label htmlFor="detail-voice">Voice</label>
        <select
          id="detail-voice"
          value={employee.voice ?? ""}
          onChange={(event) => onChange("voice", event.target.value)}
          aria-invalid={Boolean(errors.voice)}
          aria-describedby={errors.voice ? "detail-voice-error" : undefined}
          disabled={disabled}
        >
          {!voices.includes(employee.voice ?? "") && employee.voice && <option value={employee.voice}>Current ({employee.voice})</option>}
          {voices.map((voice) => <option key={voice} value={voice}>{voice}</option>)}
        </select>
        {errors.voice && <small className="field-error" id="detail-voice-error">{errors.voice}</small>}
      </div>
      <label className="mixing-toggle employee-detail-mixing" htmlFor="detail-code-mixing">
        <span className="toggle-copy">
          <strong>Allow code-mixing</strong>
          <small>Let the employee adapt code-mixing to callers.</small>
        </span>
        <input
          id="detail-code-mixing"
          type="checkbox"
          checked={Boolean(employee.code_mixing)}
          onChange={(event) => onChange("code_mixing", event.target.checked)}
          disabled={disabled}
        />
        <span className="toggle-track" aria-hidden="true" />
      </label>
    </>
  );
}

export function EmployeeDetails({ employeeId }: { employeeId: number }) {
  const router = useRouter();
  const { employees, status, error, reload, replaceEmployee, removeEmployee } = useEmployees();
  const employee = employees.find((item) => item.id === employeeId);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<EmployeeUpdateInput | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(null);
  const savingRef = useRef(false);
  const routeEmployeeIdRef = useRef(employeeId);
  const initializedEmployeeIdRef = useRef<number | null>(null);

  useEffect(() => {
    if (routeEmployeeIdRef.current !== employeeId) {
      routeEmployeeIdRef.current = employeeId;
      initializedEmployeeIdRef.current = null;
      setEditing(false);
      setDraft(null);
      setErrors({});
      setFeedback(null);
    }

    if (
      status !== "success" ||
      !employee ||
      initializedEmployeeIdRef.current === employeeId
    ) {
      return;
    }

    initializedEmployeeIdRef.current = employeeId;
    if (new URLSearchParams(window.location.search).get("edit") === "1") {
      setDraft(employeeDraft(employee));
      setErrors({});
      setFeedback(null);
      setEditing(true);
    }
  }, [employee, employeeId, status]);

  function startEditing() {
    if (!employee || savingRef.current) return;
    setDraft(employeeDraft(employee));
    setErrors({});
    setFeedback(null);
    setEditing(true);
  }

  function cancelEditing() {
    if (savingRef.current) return;
    setDraft(null);
    setErrors({});
    setFeedback(null);
    setEditing(false);
    router.replace(`/employees/${employeeId}`, { scroll: false });
  }

  function updateField(field: keyof EmployeeUpdateInput, value: string | boolean) {
    setDraft((current) => current ? { ...current, [field]: value } : current);
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!draft || !employee || savingRef.current) return;

    const payload: EmployeeUpdateInput = {
      name: (draft.name ?? "").trim(),
      role: (draft.role ?? "").trim(),
      instructions: (draft.instructions ?? "").trim(),
      language: (draft.language ?? "").trim(),
      code_mixing: draft.code_mixing ?? false,
      voice: (draft.voice ?? "").trim(),
    };
    const nextErrors = validateEmployeeFields({
      name: payload.name ?? "",
      role: payload.role ?? "",
      instructions: payload.instructions ?? "",
      language: payload.language ?? "",
      voice: payload.voice ?? "",
    });
    setErrors(nextErrors);
    setFeedback(null);
    if (Object.keys(nextErrors).length > 0) return;

    const changed: EmployeeUpdateInput = {};
    if (draft.name !== employee.name && payload.name !== employee.name) changed.name = payload.name;
    if (draft.role !== employee.role && payload.role !== employee.role) changed.role = payload.role;
    if (
      draft.instructions !== employee.instructions &&
      payload.instructions !== employee.instructions
    ) {
      changed.instructions = payload.instructions;
    }
    if (draft.language !== employee.language && payload.language !== employee.language) {
      changed.language = payload.language;
    }
    if (payload.code_mixing !== employee.code_mixing) changed.code_mixing = payload.code_mixing;
    if (draft.voice !== employee.voice && payload.voice !== employee.voice) changed.voice = payload.voice;

    if (Object.keys(changed).length === 0) {
      setEditing(false);
      setDraft(null);
      setFeedback({ type: "success", message: "No changes to save." });
      router.replace(`/employees/${employeeId}`, { scroll: false });
      return;
    }

    savingRef.current = true;
    setSaving(true);
    try {
      const savedEmployee = await updateEmployee(employeeId, changed);
      replaceEmployee(savedEmployee);
      setEditing(false);
      setDraft(null);
      setErrors({});
      setFeedback({ type: "success", message: "Employee details saved." });
      router.replace(`/employees/${employeeId}`, { scroll: false });
    } catch (caught) {
      setFeedback({
        type: "error",
        message: caught instanceof Error ? caught.message : "Could not update this employee.",
      });
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  async function deleteCurrentEmployee() {
    if (!employee || savingRef.current || deleting) return;
    const confirmed = window.confirm(
      `Delete ${employee.name} from the active voice team? Their knowledge assignments will be removed. Existing calls and leads will be kept.`,
    );
    if (!confirmed) return;

    setDeleting(true);
    setFeedback(null);
    try {
      await deleteEmployee(employeeId);
      removeEmployee(employeeId);
      router.replace("/employees");
    } catch (caught) {
      setFeedback({
        type: "error",
        message: caught instanceof Error ? caught.message : "Could not delete this employee.",
      });
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="page-content employee-details-page">
      <Link className="back-link" href="/employees"><span aria-hidden="true">←</span> Back to voice employees</Link>

      {status === "loading" && <div className="employee-feedback" role="status"><span className="employee-spinner" aria-hidden="true" />Loading employee details…</div>}
      {status === "error" && <div className="employee-feedback employee-error" role="alert"><div><strong>Couldn’t load this employee</strong><p>{error}</p></div><button className="button button-secondary" type="button" onClick={reload}>Try again</button></div>}
      {status === "success" && !employee && <section className="directory-empty"><span className="directory-empty-art" aria-hidden="true">?</span><h1>Employee not found</h1><p>This employee is not present in the current VoxoraOS workspace.</p><Link className="button button-secondary" href="/employees">Return to employees</Link></section>}

      {employee && (
        <>
          <section className="employee-detail-heading">
            <div className="employee-detail-title">
              <span className="directory-avatar" aria-hidden="true">{employee.name.trim().slice(0, 1).toUpperCase() || "V"}</span>
              <div><div className="eyebrow"><span className="eyebrow-dot" />VOICE EMPLOYEE</div><h1>{employee.name}</h1><p className="welcome-subtitle">{employee.role}</p></div>
            </div>
            <div className="employee-detail-actions">
              <Link className="button button-secondary" href={`/employees/${employee.id}/call`}>Test employee</Link>
              {!editing && <button className="button button-primary" type="button" onClick={startEditing}>Edit employee</button>}
            </div>
          </section>

          {feedback && <div className={`form-feedback form-feedback-${feedback.type}`} role={feedback.type === "error" ? "alert" : "status"}>{feedback.message}</div>}

          {editing && draft ? (
            <form className="employee-detail-card employee-detail-form" onSubmit={save}>
              <div className="activity-heading"><div><h2>Edit employee</h2><p>Changes are saved to this employee’s existing configuration.</p></div></div>
              <div className="employee-detail-fields"><EmployeeFields employee={draft} errors={errors} disabled={saving || deleting} onChange={updateField} /></div>
              <div className="form-actions employee-edit-actions">
                <button className="button button-danger" type="button" onClick={() => void deleteCurrentEmployee()} disabled={saving || deleting}>{deleting ? "Deleting…" : "Delete employee"}</button>
                <button className="button button-secondary" type="button" onClick={cancelEditing} disabled={saving || deleting}>Cancel</button>
                <button className="button button-primary" type="submit" disabled={saving || deleting}>{saving && <span className="employee-spinner" aria-hidden="true" />}{saving ? "Saving changes…" : "Save changes"}</button>
              </div>
            </form>
          ) : (
            <section className="employee-detail-card" aria-labelledby="employee-details-title">
              <div className="activity-heading"><div><h2 id="employee-details-title">Employee configuration</h2><p>Saved settings used by this voice employee.</p></div></div>
              <dl className="employee-detail-grid">
                <div><dt>Name</dt><dd>{employee.name}</dd></div>
                <div><dt>Role</dt><dd>{employee.role}</dd></div>
                <div><dt>Language</dt><dd>{employee.language}</dd></div>
                <div><dt>Voice</dt><dd>{employee.voice}</dd></div>
                <div><dt>Code mixing</dt><dd>{employee.code_mixing ? "Enabled" : "Disabled"}</dd></div>
                <div><dt>Created</dt><dd>{formatDate(employee.created_at)}</dd></div>
                <div><dt>Last updated</dt><dd>{formatDate(employee.updated_at)}</dd></div>
                <div className="employee-detail-instructions"><dt>Instructions</dt><dd>{employee.instructions}</dd></div>
              </dl>
            </section>
          )}
        </>
      )}
    </div>
  );
}
