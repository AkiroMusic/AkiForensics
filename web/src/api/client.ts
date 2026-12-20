import type { CaseSnapshot } from "./types";

let sessionToken: string | null = null;

export class ApiError extends Error {
  status: number;
  code: string;
  currentRevision?: number;

  constructor(status: number, code: string, message: string,
              currentRevision?: number) {
    super(message);
    this.status = status;
    this.code = code;
    this.currentRevision = currentRevision;
  }
}

export function initSession(): string | null {
  const hash = window.location.hash;
  const match = /(?:^|[#&])session=([^&]+)/.exec(hash);
  if (match) {
    sessionToken = decodeURIComponent(match[1]);
    const cleaned = hash.replace(/(?:^#session=[^&]*&?|&session=[^&]*)/, "");
    history.replaceState(null, "", window.location.pathname +
      (cleaned && cleaned !== "#" ? cleaned : "") + window.location.search);
  }
  return sessionToken;
}

export function session(): string | null {
  return sessionToken;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (sessionToken) headers.set("X-Aki-Session", sessionToken);
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (!res.ok) {
    let body: Record<string, unknown> = {};
    try { body = await res.json(); } catch { /* non-JSON error */ }
    throw new ApiError(res.status, String(body.error ?? "http_error"),
      String(body.message ?? res.statusText),
      typeof body.current_revision === "number"
        ? body.current_revision : undefined);
  }
  return (await res.json()) as T;
}

export const api = {
  listCases: () => request<import("./types").CaseSummary[]>("/cases"),
  getCase: (id: string) => request<CaseSnapshot>(`/cases/${id}`),
  getOffer: (id: string) =>
    request<import("./types").ReviewOffer>(`/cases/${id}/offer`),
  importCase: (file: File, mode: string, requestId: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("request_id", requestId);
    form.append("mode", mode);
    return request<CaseSnapshot>("/cases", { method: "POST", body: form });
  },
  startAnalysis: (id: string, revision: number, requestId: string) =>
    request<{ job_id: string; state: string }>(`/cases/${id}/analysis`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        context: { expected_revision: revision, request_id: requestId },
      }),
    }),
  getJob: (id: string) => request<import("./types").JobRecord>(`/jobs/${id}`),
  createReview: (id: string, revision: number, requestId: string,
                 findingId: string) =>
    request<CaseSnapshot>(`/cases/${id}/review-tasks`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        context: { expected_revision: revision, request_id: requestId },
        finding_id: findingId,
      }),
    }),
  operatorView: (taskId: string) =>
    request<import("./types").OperatorView>(`/tasks/${taskId}/operator`),
  advance: (taskId: string, revision: number, requestId: string,
            action: string) =>
    request<CaseSnapshot>(`/tasks/${taskId}/advance`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        context: { expected_revision: revision, request_id: requestId },
        action,
      }),
    }),
  attachArtifact: (taskId: string, revision: number, requestId: string,
                   kind: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    form.append("request_id", requestId);
    form.append("expected_revision", String(revision));
    form.append("kind", kind);
    return request<{ artifact: { id: string; media_type: string } }>(
      `/tasks/${taskId}/artifacts`, { method: "POST", body: form });
  },
  getDraft: (draftId: string) =>
    request<{
      draft_id: string;
      observations: Array<{
        observation_id: string;
        feature: string;
        outcome: string;
        value: number | null;
        unit: string | null;
        channel: string | null;
        note: string | null;
      }>;
      issues: string[];
    }>(`/drafts/${draftId}`),
  consent: (taskId: string, artifactIds: string[], purposes: string[]) =>
    request<{ consent_id: string }>(`/tasks/${taskId}/consent`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ artifact_ids: artifactIds, purposes }),
    }),
  materialIds: (taskId: string) =>
    request<Array<{ id: string; kind: string; media_type: string }>>(
      `/tasks/${taskId}/materials`),
  latestDraft: (taskId: string) =>
    request<{ draft_id: string }>(`/tasks/${taskId}/draft`),
  extract: (taskId: string, revision: number, requestId: string,
            consentId: string) =>
    request<{ snapshot: CaseSnapshot; draft_id: string }>(
      `/tasks/${taskId}/extractions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        context: { expected_revision: revision, request_id: requestId },
        consent_id: consentId,
      }),
    }),
  confirm: (taskId: string, revision: number, requestId: string,
            draftId: string, accepted: string[], unknown: string[]) =>
    request<CaseSnapshot>(`/tasks/${taskId}/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        context: { expected_revision: revision, request_id: requestId },
        draft_id: draftId,
        accepted_observation_ids: accepted,
        unknown_observation_ids: unknown,
      }),
    }),
  getProvider: () =>
    request<{ configured: boolean; profile?: import("./types").ProviderProfile }>(
      "/settings/provider"),
  saveProvider: (payload: { base_url: string; model_id: string;
                            api_key?: string }) =>
    request<{ configured: boolean }>("/settings/provider", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
