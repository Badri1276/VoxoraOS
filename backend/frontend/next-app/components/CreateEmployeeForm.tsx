"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { createEmployee, draftEmployee, getTtsOptions, type EmployeeCreateInput, type TtsOptions } from "@/lib/api";
import { validateEmployeeDraft } from "@/lib/employeeValidation";
import { useEmployees } from "@/components/EmployeeProvider";

const languages = [
  ["English", "en-IN"],
  ["Hindi", "hi-IN"],
  ["Bengali", "bn-IN"],
  ["Marathi", "mr-IN"],
  ["Gujarati", "gu-IN"],
  ["Punjabi", "pa-IN"],
  ["Kannada", "kn-IN"],
  ["Telugu", "te-IN"],
  ["Tamil", "ta-IN"],
  ["Malayalam", "ml-IN"],
] as const;

const roles = [
  "Sales",
  "Outbound customer follow-up",
  "Lead qualification",
  "Outbound appointment booking",
] as const;

export function CreateEmployeeForm() {
  const router = useRouter();
  const { reload } = useEmployees();
  const [name, setName] = useState("");
  const [role, setRole] = useState<string>(roles[0]);
  const [customRole, setCustomRole] = useState("");
  const [instructions, setInstructions] = useState("");
  const [language, setLanguage] = useState<string>(languages[0][1]);
  const [codeMixing, setCodeMixing] = useState(false);
  const [voice, setVoice] = useState("Shivani");
  const [ttsModel, setTtsModel] = useState<EmployeeCreateInput["tts_model"]>("timbre-v3.0");
  const [sttModel, setSttModel] = useState<EmployeeCreateInput["stt_model"]>("prisma-v3.0");
  const [ttsOptions, setTtsOptions] = useState<TtsOptions | null>(null);
  useEffect(() => { getTtsOptions().then((value) => { setTtsOptions(value); const first = value.models.find((m) => m.id === "timbre-v3.0")?.voices[0]; if (first) setVoice(first.id); }).catch(() => setTtsOptions(null)); }, []);
  const availableVoices = ttsOptions?.models.find((m) => m.id === ttsModel)?.voices ?? [];
  const [draftPrompt, setDraftPrompt] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [draftFeedback, setDraftFeedback] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);
  const redirectTimer = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (redirectTimer.current !== null) {
        window.clearTimeout(redirectTimer.current);
      }
    },
    [],
  );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const resolvedRole = role === "Custom role" ? customRole.trim() : role;
    const nextErrors = validateEmployeeDraft({
      name,
      role,
      customRole,
      instructions,
      language,
      voice,
    });
    setErrors(nextErrors);
    setFeedback(null);
    if (Object.keys(nextErrors).length > 0) return;

    const payload: EmployeeCreateInput = {
      name: name.trim(),
      role: resolvedRole,
      instructions: instructions.trim(),
      language,
      code_mixing: codeMixing,
      voice,
      tts_model: ttsModel,
      stt_model: sttModel,
    };

    setSubmitting(true);
    try {
      await createEmployee(payload);
      await reload();
      setFeedback({
        type: "success",
        message: `${payload.name} was added to your voice team. Returning to the dashboard…`,
      });
      redirectTimer.current = window.setTimeout(
        () => router.push("/workspace#employees"),
        1200,
      );
    } catch (error: unknown) {
      setFeedback({
        type: "error",
        message:
          error instanceof Error
            ? error.message
            : "Could not save this employee. Please try again.",
      });
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDraftConfiguration() {
    setDraftFeedback(null);
    if (draftPrompt.trim().length < 10) {
      setDraftFeedback({
        type: "error",
        message: "Describe the employee in at least 10 characters.",
      });
      return;
    }

    setDrafting(true);
    try {
      const draft = await draftEmployee(draftPrompt.trim());
      if (draft.name) setName(draft.name);
      if (roles.includes(draft.role as (typeof roles)[number])) {
        setRole(draft.role);
        setCustomRole("");
      } else {
        setRole("Custom role");
        setCustomRole(draft.role);
      }
      setInstructions(draft.instructions);
      setLanguage(draft.language);
      setCodeMixing(draft.code_mixing);
      setErrors({});
      setFeedback(null);
      setDraftFeedback({
        type: "success",
        message: "Draft added to the form. Review and edit it before creating the employee.",
      });
    } catch (error: unknown) {
      setDraftFeedback({
        type: "error",
        message:
          error instanceof Error
            ? error.message
            : "Could not draft employee settings. You can still fill in the form manually.",
      });
    } finally {
      setDrafting(false);
    }
  }

  const resolvedRole = role === "Custom role" ? customRole : role;
  const selectedLanguage = languages.find((item) => item[1] === language)?.[0];

  return (
    <div className="employee-builder-layout">
      <form className="employee-form-card" onSubmit={handleSubmit} noValidate>
        <section className="prompt-builder" aria-labelledby="prompt-builder-title">
          <div className="prompt-builder-heading">
            <div>
              <span className="prompt-builder-eyebrow">START WITH A DESCRIPTION</span>
              <h2 id="prompt-builder-title">Describe your AI employee</h2>
              <p>Tell us who they help and what they should do. We’ll draft settings for you to review.</p>
            </div>
            <span className="prompt-builder-spark" aria-hidden="true">✦</span>
          </div>
          <label className="sr-only" htmlFor="employee-draft-prompt">Describe the employee you need</label>
          <textarea
            id="employee-draft-prompt"
            className="prompt-builder-input"
            rows={3}
            maxLength={4000}
            value={draftPrompt}
            onChange={(event) => setDraftPrompt(event.target.value)}
            placeholder="For example: Create a Telugu and English speaking property sales assistant who asks about location, budget, and BHK needs."
            aria-describedby="employee-draft-note"
            disabled={drafting || submitting}
          />
          <div className="prompt-builder-footer">
            <small id="employee-draft-note">The description is sent to Sarvam to create a draft. Nothing is saved until you create the employee.</small>
            <button
              className="button button-secondary prompt-builder-button"
              type="button"
              onClick={handleDraftConfiguration}
              disabled={drafting || submitting || draftPrompt.trim().length < 10}
              aria-busy={drafting}
            >
              {drafting && <span className="employee-spinner" aria-hidden="true" />}
              {drafting ? "Drafting…" : "Draft settings"}
            </button>
          </div>
          {draftFeedback && (
            <div
              className={`form-feedback form-feedback-${draftFeedback.type} prompt-builder-feedback`}
              role={draftFeedback.type === "error" ? "alert" : "status"}
            >
              {draftFeedback.message}
            </div>
          )}
        </section>

        {feedback && (
          <div
            className={`form-feedback form-feedback-${feedback.type}`}
            role={feedback.type === "error" ? "alert" : "status"}
          >
            {feedback.message}
          </div>
        )}

        <div className="form-section-heading">
          <span className="form-section-number">01</span>
          <div>
            <h2>About your employee</h2>
            <p>Give your voice employee a name and a clear role.</p>
          </div>
        </div>

        <div className="form-field">
          <label htmlFor="employee-name">Employee name <span>Required</span></label>
          <input
            autoComplete="off"
            id="employee-name"
            name="name"
            maxLength={80}
            value={name}
            onChange={(event) => setName(event.target.value)}
            aria-invalid={Boolean(errors.name)}
            aria-describedby={errors.name ? "employee-name-error" : undefined}
            placeholder="For example, Asha"
          />
          {errors.name && <small className="field-error" id="employee-name-error">{errors.name}</small>}
        </div>

        <div className="form-field">
          <label htmlFor="employee-role">Business role <span>Required</span></label>
          <select
            id="employee-role"
            name="role"
            value={role}
            onChange={(event) => setRole(event.target.value)}
            aria-invalid={Boolean(errors.role)}
          >
            {roles.map((option) => <option key={option}>{option}</option>)}
            <option>Custom role</option>
          </select>
          {role === "Custom role" && (
            <input
              className="custom-role-input"
              aria-label="Custom business role"
              maxLength={100}
              value={customRole}
              onChange={(event) => setCustomRole(event.target.value)}
              placeholder="Enter a business role"
            />
          )}
          {errors.role && <small className="field-error">{errors.role}</small>}
        </div>

        <div className="form-section-heading form-section-spaced">
          <span className="form-section-number">02</span>
          <div>
            <h2>How they should work</h2>
            <p>Share simple guidance about their responsibilities.</p>
          </div>
        </div>

        <div className="form-field">
          <label htmlFor="employee-instructions">Instructions <span>Required</span></label>
          <textarea
            id="employee-instructions"
            name="instructions"
            rows={6}
            maxLength={5000}
            value={instructions}
            onChange={(event) => setInstructions(event.target.value)}
            aria-invalid={Boolean(errors.instructions)}
            aria-describedby={errors.instructions ? "employee-instructions-error" : "instructions-hint"}
            placeholder="Describe how they should help callers, what information to collect, and when to hand a conversation to your team."
          />
          <div className="field-meta">
            {errors.instructions ? <small className="field-error" id="employee-instructions-error">{errors.instructions}</small> : <small id="instructions-hint">Be clear about what they should do and how they should speak.</small>}
            <small>{instructions.length}/5000</small>
          </div>
        </div>

        <div className="form-section-heading form-section-spaced">
          <span className="form-section-number">03</span>
          <div>
            <h2>Language and voice</h2>
            <p>Choose how your employee will speak with callers.</p>
          </div>
        </div>

        <div className="form-field-grid">
          <div className="form-field">
            <label htmlFor="employee-stt-model">Speech recognition model <span>Required</span></label>
            <select id="employee-stt-model" value={sttModel} onChange={(event) => setSttModel(event.target.value as EmployeeCreateInput["stt_model"])}>
              <option value="prisma-v2.5">Gnani Prisma v2.5</option><option value="prisma-v3.0">Gnani Prisma v3.0</option>
            </select>
          </div>
          <div className="form-field">
            <label htmlFor="employee-language">Language <span>Required</span></label>
            <select
              id="employee-language"
              name="language"
              value={language}
              onChange={(event) => setLanguage(event.target.value)}
              aria-invalid={Boolean(errors.language)}
            >
              {languages.map(([label, code]) => <option value={code} key={code}>{label}</option>)}
            </select>
            {errors.language && <small className="field-error">{errors.language}</small>}
          </div>

          <div className="form-field">
              <label htmlFor="employee-tts-model">TTS model <span>Required</span></label>
              <select id="employee-tts-model" value={ttsModel} onChange={(event) => { const model = event.target.value as EmployeeCreateInput["tts_model"]; setTtsModel(model); setVoice(ttsOptions?.models.find((m) => m.id === model)?.voices[0]?.id ?? ""); }}>
                <option value="timbre-v2.5">Gnani Timbre v2.5</option><option value="timbre-v3.0">Gnani Timbre v3.0</option>
              </select>
            </div>
            <div className="form-field">
              <label htmlFor="employee-voice">Voice <span>Required</span></label>
              <select id="employee-voice" name="voice" value={voice} onChange={(event) => setVoice(event.target.value)} disabled={!ttsOptions}>
                {availableVoices.map((option) => <option key={option.id} value={option.id}>{option.id} — {option.language}</option>)}
            </select>
              <small className="field-hint">Voice options are filtered by model and sourced from Gnani’s catalog.</small>
          </div>
        </div>

        <label className="mixing-toggle" htmlFor="employee-code-mixing">
          <span className="toggle-copy">
            <strong>Allow code-mixing</strong>
            <small>Let the employee naturally mix the selected language with English.</small>
          </span>
          <input
            id="employee-code-mixing"
            name="code_mixing"
            type="checkbox"
            checked={codeMixing}
            onChange={(event) => setCodeMixing(event.target.checked)}
          />
          <span className="toggle-track" aria-hidden="true" />
        </label>

        <div className="form-actions">
          <button className="button button-secondary" type="button" onClick={() => router.push("/workspace")} disabled={submitting}>
            Cancel
          </button>
          <button className="button button-primary" type="submit" disabled={submitting}>
            {submitting && <span className="employee-spinner" aria-hidden="true" />}
            {submitting ? "Saving employee…" : "Create voice employee"}
          </button>
        </div>
      </form>

      <aside className="employee-preview" aria-label="Employee configuration preview">
        <div className="preview-icon" aria-hidden="true">{name.trim().slice(0, 1).toUpperCase() || "V"}</div>
        <span className="preview-eyebrow">EMPLOYEE PREVIEW</span>
        <h2>{name.trim() || "Your new employee"}</h2>
        <p className="preview-role">{resolvedRole || "Choose a business role"}</p>
        <div className="preview-divider" />
        <p className="preview-instructions">{instructions.trim() || "Your employee’s responsibilities and guidance will appear here as you write them."}</p>
        <div className="preview-details">
          <span>{selectedLanguage || "Choose a language"}</span>
          <span>{voice}</span>
          <span>Code-mixing {codeMixing ? "on" : "off"}</span>
        </div>
        <p className="preview-note">You can update these settings as your needs change.</p>
      </aside>
    </div>
  );
}
