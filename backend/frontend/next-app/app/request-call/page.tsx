"use client";

import { useEffect, useState } from "react";

const STORAGE_KEY = "voxoraos.lead-form.submission-id";
const UUID_V4_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function newSubmissionId() {
  return crypto.randomUUID();
}

function getOrCreateSubmissionId() {
  const existing = sessionStorage.getItem(STORAGE_KEY);
  if (existing && UUID_V4_PATTERN.test(existing)) return existing;

  const submissionId = newSubmissionId();
  sessionStorage.setItem(STORAGE_KEY, submissionId);
  return submissionId;
}

function formUrlWithSubmissionId(baseUrl: string, submissionId: string) {
  const url = new URL(baseUrl);
  if (url.protocol !== "https:" && url.hostname !== "localhost" && url.hostname !== "127.0.0.1") {
    throw new Error("The lead form URL must use HTTPS outside local development.");
  }
  url.searchParams.set("submission_id", submissionId);
  return url.toString();
}

export default function RequestCallPage() {
  const [formUrl, setFormUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const configuredUrl = process.env.NEXT_PUBLIC_LEAD_FORM_URL?.trim();
    if (!configuredUrl) {
      setError("The enquiry form is not configured yet.");
      return;
    }

    try {
      const submissionId = getOrCreateSubmissionId();
      setFormUrl(formUrlWithSubmissionId(configuredUrl, submissionId));
    } catch {
      setError("The enquiry form could not be loaded. Please try again later.");
    }
  }, []);

  function startNewSubmission() {
    try {
      const submissionId = newSubmissionId();
      sessionStorage.setItem(STORAGE_KEY, submissionId);
      setFormUrl(formUrlWithSubmissionId(process.env.NEXT_PUBLIC_LEAD_FORM_URL || "", submissionId));
      setError(null);
    } catch {
      setError("A new enquiry could not be started. Please reload the page.");
    }
  }

  return (
    <main style={{ minHeight: "100vh", padding: "40px 20px", background: "#f8fafc", color: "#172033" }}>
      <section style={{ maxWidth: 760, margin: "0 auto" }}>
        <h1 style={{ margin: "0 0 8px", fontSize: 30 }}>Request a call</h1>
        <p style={{ margin: "0 0 20px", color: "#586174" }}>
          Share your enquiry and choose whether VoxoraOS may call you about it.
        </p>
        {formUrl ? (
          <iframe
            key={formUrl}
            title="VoxoraOS enquiry form"
            src={formUrl}
            style={{ width: "100%", minHeight: 760, border: "1px solid #d7deea", borderRadius: 12, background: "#fff" }}
          />
        ) : (
          <p role="status" style={{ padding: 16, borderRadius: 8, background: "#fff", border: "1px solid #d7deea" }}>
            {error || "Loading the enquiry form…"}
          </p>
        )}
        {formUrl && (
          <button type="button" onClick={startNewSubmission} style={{ marginTop: 16, padding: "10px 14px", borderRadius: 8, border: "1px solid #c8d1e0", background: "#fff", cursor: "pointer" }}>
            Start another enquiry
          </button>
        )}
        {error && formUrl && <p role="status">{error}</p>}
      </section>
    </main>
  );
}
