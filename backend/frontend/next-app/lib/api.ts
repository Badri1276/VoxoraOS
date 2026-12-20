export type Employee = {
  id: number;
  name: string;
  role: string;
  instructions: string;
  language: string;
  code_mixing: boolean;
  voice: string;
  tts_model: "timbre-v2.5" | "timbre-v3.0";
  stt_model: "prisma-v2.5" | "prisma-v3.0";
  is_active: boolean;
  created_at: string;
  updated_at: string;
};

export type EmployeeListResponse = {
  employees: Employee[];
};

export type EmployeeCreateInput = Pick<
  Employee,
  "name" | "role" | "instructions" | "language" | "code_mixing" | "voice" | "tts_model" | "stt_model"
>;

export type TtsOptions = { models: { id: Employee["tts_model"]; label: string; voices: { id: string; language: string }[] }[] };
export async function getTtsOptions(): Promise<TtsOptions> { return apiRequest("/api/employees/tts-options"); }

export type EmployeeUpdateInput = Partial<EmployeeCreateInput>;

export type EmployeeDraft = Pick<
  EmployeeCreateInput,
  "role" | "instructions" | "language" | "code_mixing"
> & { name: string | null };

export type LiveKitTokenResponse = {
  url: string;
  token: string;
  room: string;
  identity: string;
};

export type KnowledgeSource = {
  id: number;
  title: string;
  source_type: "manual" | "faq" | "document";
  file_name: string | null;
  question: string | null;
  content_preview: string;
  content?: string;
  character_count: number;
  employee_ids: number[];
  employee_names: string[];
  created_at: string;
  updated_at: string;
};

export type KnowledgeSourceWrite = {
  title: string;
  source_type: "manual" | "faq";
  content: string;
  question?: string | null;
  employee_ids: number[];
};

export type KnowledgeSourceUpdate = Partial<
  Pick<KnowledgeSourceWrite, "title" | "content" | "question" | "employee_ids">
>;

export type LeadStatus = "new" | "qualified" | "contacted" | "converted" | "lost";
export type LeadPriority = "low" | "normal" | "high";
export type Lead = {
  id: number; employee_id: number; conversation_id: string; customer_name: string | null;
  phone: string | null; property_type: string | null; location: string | null; bhk: number | null;
  budget: string | null; timeline: string | null; requirements: string | null; intent: string | null;
  status: LeadStatus; priority: LeadPriority; follow_up_at: string | null; notes: string | null;
  created_at: string; calls?: { call_id: string; started_at: string; status: string; summary: string | null }[];
};
export type LeadWrite = Partial<Omit<Lead, "id" | "created_at" | "calls">> & Pick<Lead, "employee_id">;
export type CallRecord = {
  id: number; call_id: string; employee_id: number; employee_name: string; lead_id: number | null;
  customer_name: string | null; customer_phone: string | null; started_at: string; ended_at: string | null;
  duration_seconds: number | null; status: string; outcome: string | null; summary: string | null;
  transcript?: string | null; requirements?: string | null;
  lead: { id: number; status: string; priority: string; follow_up_at: string | null; requirements: string | null } | null;
};
export type WorkflowTemplate = { slug: string; name: string; description: string; event_type: string; enabled: boolean; setup_status: string; is_imported: boolean };
export type WorkflowEvent = { id: number; event_key: string; event_type: string; status: string; attempts: number; response_code: number | null; last_error: string | null; created_at: string; updated_at: string; delivered_at: string | null };

async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body && !(init.body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
      cache: "no-store",
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }
  if (response.status === 204) return undefined as T;
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
    throw new Error(typeof detail === "string" ? detail : `The request failed (${response.status}).`);
  }
  return body as T;
}

export async function getLeads(filters: { search?: string; employee_id?: number; status?: string; priority?: string } = {}): Promise<Lead[]> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) query.set(key, String(value));
  const payload = await apiRequest<{ leads: Lead[] }>(`/api/leads${query.size ? `?${query}` : ""}`);
  return payload.leads;
}
export async function getLead(id: number): Promise<Lead> { return apiRequest(`/api/leads/${id}`); }
export async function createLead(lead: LeadWrite): Promise<Lead> { return apiRequest("/api/leads", { method: "POST", body: JSON.stringify(lead) }); }
export async function updateLead(id: number, changes: Partial<LeadWrite>): Promise<Lead> { return apiRequest(`/api/leads/${id}`, { method: "PATCH", body: JSON.stringify(changes) }); }

export async function getCalls(filters: Record<string, string | number | undefined> = {}): Promise<CallRecord[]> {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value !== undefined && value !== "") query.set(key, String(value));
  const payload = await apiRequest<{ calls: CallRecord[] }>(`/api/calls${query.size ? `?${query}` : ""}`);
  return payload.calls;
}
export async function getCall(id: string): Promise<CallRecord> { return apiRequest(`/api/calls/${encodeURIComponent(id)}`); }
export async function startCallRecord(callId: string, employeeId: number): Promise<void> {
  await apiRequest("/api/calls/start", { method: "POST", body: JSON.stringify({ call_id: callId, employee_id: employeeId }) });
}
export async function finishCallRecord(callId: string, employeeId: number, status: string, transcript: { role: "user" | "assistant"; content: string }[]): Promise<void> {
  await apiRequest(`/api/calls/${encodeURIComponent(callId)}/finish`, { method: "POST", body: JSON.stringify({ employee_id: employeeId, status, transcript }) });
}

export async function getWorkflows(): Promise<{ connection: { configured: boolean; url_configured: boolean; signing_secret_configured: boolean; mode: string }; templates: WorkflowTemplate[] }> {
  return apiRequest("/api/workflows");
}
export async function getWorkflowExecutions(): Promise<WorkflowEvent[]> {
  const payload = await apiRequest<{ executions: WorkflowEvent[] }>("/api/workflows/executions");
  return payload.executions;
}
export async function setWorkflowEnabled(slug: string, enabled: boolean): Promise<void> {
  await apiRequest(`/api/workflows/${encodeURIComponent(slug)}`, { method: "PATCH", body: JSON.stringify({ enabled }) });
}
export async function retryWorkflowEvent(id: number): Promise<void> {
  await apiRequest(`/api/workflows/executions/${id}/retry`, { method: "POST" });
}

const apiBaseUrl = (
  "/api/backend"
).replace(/\/+$/, "");

export async function getEmployees(signal?: AbortSignal): Promise<Employee[]> {
  let response: Response;

  try {
    response = await fetch(`${apiBaseUrl}/api/employees`, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
      signal,
    });
  } catch (error) {
    if (signal?.aborted) throw error;
    throw new Error("Could not connect to the VoxoraOS backend.");
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The VoxoraOS backend returned an invalid response.");
  }

  if (!response.ok) {
    const detail =
      payload &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof payload.detail === "string"
        ? payload.detail
        : `The employee request failed (${response.status}).`;
    throw new Error(detail);
  }

  if (
    !payload ||
    typeof payload !== "object" ||
    !("employees" in payload) ||
    !Array.isArray(payload.employees)
  ) {
    throw new Error("The VoxoraOS backend returned an invalid employee list.");
  }

  return payload.employees as Employee[];
}

export async function createEmployee(
  employee: EmployeeCreateInput,
): Promise<Employee> {
  let response: Response;

  try {
    response = await fetch(`${apiBaseUrl}/api/employees`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(employee),
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The VoxoraOS backend returned an invalid response.");
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? payload.detail
        : null;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((issue) =>
                issue && typeof issue === "object" && "msg" in issue
                  ? String(issue.msg)
                  : "Invalid employee details.",
              )
              .join(" ")
          : `The employee request failed (${response.status}).`;
    throw new Error(message);
  }

  if (!payload || typeof payload !== "object" || !("id" in payload)) {
    throw new Error("The VoxoraOS backend returned an invalid employee.");
  }

  return payload as Employee;
}

export async function draftEmployee(prompt: string): Promise<EmployeeDraft> {
  let response: Response;

  try {
    response = await fetch(`${apiBaseUrl}/api/employees/draft`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ prompt }),
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The VoxoraOS backend returned an invalid response.");
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? payload.detail
        : null;
    throw new Error(
      typeof detail === "string"
        ? detail
        : `The employee draft request failed (${response.status}).`,
    );
  }

  if (!payload || typeof payload !== "object" || !("role" in payload)) {
    throw new Error("The VoxoraOS backend returned an invalid employee draft.");
  }

  return payload as EmployeeDraft;
}

export async function updateEmployee(
  employeeId: number,
  employee: EmployeeUpdateInput,
): Promise<Employee> {
  let response: Response;

  try {
    response = await fetch(`${apiBaseUrl}/api/employees/${employeeId}`, {
      method: "PATCH",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify(employee),
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new Error("The VoxoraOS backend returned an invalid response.");
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? payload.detail
        : null;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail
              .map((issue) =>
                issue && typeof issue === "object" && "msg" in issue
                  ? String(issue.msg)
                  : "Invalid employee details.",
              )
              .join(" ")
          : `The employee update failed (${response.status}).`;
    throw new Error(message);
  }

  if (!payload || typeof payload !== "object" || !("id" in payload)) {
    throw new Error("The VoxoraOS backend returned an invalid employee.");
  }

  return payload as Employee;
}

export async function deleteEmployee(employeeId: number): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}/api/employees/${employeeId}`, {
      method: "DELETE",
      headers: { Accept: "application/json" },
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }
  if (!response.ok) {
    let message = `The employee could not be deleted (${response.status}).`;
    try {
      const payload: unknown = await response.json();
      if (payload && typeof payload === "object" && "detail" in payload && typeof payload.detail === "string") {
        message = payload.detail;
      }
    } catch {
      // Keep the status-based message when the backend returns no JSON body.
    }
    throw new Error(message);
  }
}

export async function createLiveKitToken(
  employeeId: number,
): Promise<LiveKitTokenResponse> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}/api/livekit/token`, {
      method: "POST",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({ employee_id: employeeId }),
      cache: "no-store",
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? payload.detail
        : null;
    throw new Error(
      typeof detail === "string"
        ? detail
        : `Could not start a voice session (${response.status}).`,
    );
  }
  if (
    !payload ||
    typeof payload !== "object" ||
    !("url" in payload) ||
    !("token" in payload) ||
    !("room" in payload) ||
    !("identity" in payload) ||
    typeof payload.url !== "string" ||
    typeof payload.token !== "string" ||
    typeof payload.room !== "string" ||
    typeof payload.identity !== "string"
  ) {
    throw new Error("The backend returned an invalid voice session.");
  }
  return payload as LiveKitTokenResponse;
}

async function knowledgeRequest<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}/api/knowledge${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body instanceof FormData ? {} : { "Content-Type": "application/json" }),
        ...init?.headers,
      },
      cache: "no-store",
    });
  } catch {
    throw new Error("Could not connect to the VoxoraOS backend.");
  }

  if (response.status === 204) return undefined as T;
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? payload.detail
        : null;
    throw new Error(
      typeof detail === "string"
        ? detail
        : `The Knowledge Base request failed (${response.status}).`,
    );
  }
  return payload as T;
}

export async function getKnowledgeSources(): Promise<KnowledgeSource[]> {
  const payload = await knowledgeRequest<{ sources: KnowledgeSource[] }>("");
  return payload.sources;
}

export async function getKnowledgeSource(sourceId: number): Promise<KnowledgeSource> {
  return knowledgeRequest<KnowledgeSource>(`/${sourceId}`);
}

export async function createKnowledgeSource(
  source: KnowledgeSourceWrite,
): Promise<KnowledgeSource> {
  return knowledgeRequest<KnowledgeSource>("", {
    method: "POST",
    body: JSON.stringify(source),
  });
}

export async function uploadKnowledgeDocument(
  file: File,
  employeeIds: number[],
  title: string,
): Promise<KnowledgeSource> {
  const body = new FormData();
  body.append("file", file);
  body.append("employee_ids", JSON.stringify(employeeIds));
  body.append("title", title);
  return knowledgeRequest<KnowledgeSource>("/upload", { method: "POST", body });
}

export async function updateKnowledgeSource(
  sourceId: number,
  changes: KnowledgeSourceUpdate,
): Promise<KnowledgeSource> {
  return knowledgeRequest<KnowledgeSource>(`/${sourceId}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export async function deleteKnowledgeSource(sourceId: number): Promise<void> {
  await knowledgeRequest<void>(`/${sourceId}`, { method: "DELETE" });
}
