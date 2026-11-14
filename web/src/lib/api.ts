// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Vansh Dhawan (Vecesta.co)

/** Typed client for the local FastAPI server, including resumable uploads. */

import type {
  Answer,
  ChatEvent,
  DoctorReport,
  EntitiesPayload,
  FrameManifest,
  Hardware,
  Health,
  HistoryPayload,
  Job,
  JobList,
  KeysPayload,
  ProfileName,
  ProviderTestResult,
  ResearchDoc,
  SearchPayload,
  SettingsPayload,
  SlotName,
  UploadStatus,
  VideoScript,
  Workspace,
} from "../types";

const API_ROOT = "/api";

export class ApiError extends Error {
  readonly status: number;
  readonly hint: string | null;

  constructor(status: number, message: string, hint: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.hint = hint;
  }
}

interface ErrorPayload {
  detail?: unknown;
  hint?: string | null;
}

function detailFrom(payload: unknown, fallback: string): string {
  if (typeof payload === "string" && payload.trim()) {
    return payload;
  }
  if (payload && typeof payload === "object") {
    const record = payload as ErrorPayload;
    const detail = record.detail;
    if (typeof detail === "string" && detail.trim()) {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            return String((item as { msg: unknown }).msg);
          }
          return "";
        })
        .filter(Boolean);
      if (messages.length) {
        return messages.join("; ");
      }
    }
    if (typeof record.hint === "string" && record.hint.trim()) {
      return record.hint;
    }
  }
  return fallback;
}

async function responseError(response: Response): Promise<ApiError> {
  const text = await response.text().catch(() => "");
  let payload: unknown = text;
  try {
    payload = JSON.parse(text);
  } catch {
    // Plain-text errors are fine.
  }
  const hint =
    payload && typeof payload === "object" && typeof (payload as ErrorPayload).hint === "string"
      ? (payload as ErrorPayload).hint ?? null
      : null;
  return new ApiError(
    response.status,
    detailFrom(payload, `Request failed with status ${response.status}.`),
    hint,
  );
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(`${API_ROOT}${path}`, { ...init, headers });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(0, "The local server is not reachable.", "Start it with `vtr serve`.");
  }
  if (!response.ok) {
    throw await responseError(response);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  const text = await response.text();
  if (!text) {
    return undefined as T;
  }
  return JSON.parse(text) as T;
}

export function getHealth(): Promise<Health> {
  return request<Health>("/health");
}

export function getHardware(): Promise<Hardware> {
  return request<Hardware>("/hardware");
}

export function getSettings(): Promise<SettingsPayload> {
  return request<SettingsPayload>("/settings");
}

export function updateSettings(payload: {
  profile?: ProfileName;
  offline?: boolean;
  allow_private_hosts?: string[];
  yt_dlp_cookies_from_browser?: string;
  yt_dlp_js_runtime?: string;
  slots?: Partial<Record<SlotName, { provider: string; model: string | null }>>;
}): Promise<SettingsPayload> {
  return request<SettingsPayload>("/settings", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export function getKeys(): Promise<KeysPayload> {
  return request<KeysPayload>("/settings/keys");
}

export function saveKey(provider: string, key: string): Promise<KeysPayload> {
  return request<KeysPayload>("/settings/keys", {
    method: "POST",
    body: JSON.stringify({ provider, key }),
  });
}

export function deleteKey(provider: string): Promise<KeysPayload> {
  return request<KeysPayload>(`/settings/keys/${encodeURIComponent(provider)}`, {
    method: "DELETE",
  });
}

export function testProvider(slot: SlotName): Promise<ProviderTestResult> {
  return request<ProviderTestResult>("/providers/test", {
    method: "POST",
    body: JSON.stringify({ slot }),
  });
}

export function getDoctor(profile?: ProfileName): Promise<DoctorReport> {
  const suffix = profile ? `?profile=${encodeURIComponent(profile)}` : "";
  return request<DoctorReport>(`/doctor${suffix}`);
}

export function listJobs(): Promise<JobList> {
  return request<JobList>("/jobs?limit=200");
}

export function getJob(jobId: string): Promise<Job> {
  return request<Job>(`/jobs/${encodeURIComponent(jobId)}`);
}

export function cancelJob(jobId: string): Promise<{ cancelled: boolean; job: Job }> {
  return request<{ cancelled: boolean; job: Job }>(
    `/jobs/${encodeURIComponent(jobId)}/cancel`,
    { method: "POST" },
  );
}

export function resumeJob(jobId: string): Promise<{ scheduled: boolean; job: Job }> {
  return request<{ scheduled: boolean; job: Job }>(
    `/jobs/${encodeURIComponent(jobId)}/resume`,
    { method: "POST" },
  );
}

export function deleteJob(jobId: string): Promise<{
  deleted: boolean;
  job_id?: string;
  cancelling?: boolean;
  job?: Job;
}> {
  return request<{
    deleted: boolean;
    job_id?: string;
    cancelling?: boolean;
    job?: Job;
  }>(`/jobs/${encodeURIComponent(jobId)}`, { method: "DELETE" });
}

export function submitUrl(url: string, profile: ProfileName): Promise<Job> {
  return request<Job>("/jobs/url", {
    method: "POST",
    body: JSON.stringify({ url, profile }),
  });
}

export function getScript(jobId: string): Promise<VideoScript> {
  return request<VideoScript>(`/jobs/${encodeURIComponent(jobId)}/script`);
}

export function getReport(jobId: string): Promise<ResearchDoc> {
  return request<ResearchDoc>(`/jobs/${encodeURIComponent(jobId)}/report`);
}

export function getEntities(jobId: string): Promise<EntitiesPayload> {
  return request<EntitiesPayload>(`/jobs/${encodeURIComponent(jobId)}/entities`);
}

export function getFrames(jobId: string): Promise<FrameManifest> {
  return request<FrameManifest>(`/jobs/${encodeURIComponent(jobId)}/frames`);
}

export function searchEvidence(
  query: string,
  jobId?: string,
  limit = 20,
): Promise<SearchPayload> {
  const params = new URLSearchParams({ q: query, limit: String(limit) });
  if (jobId) {
    params.set("job_id", jobId);
  }
  return request<SearchPayload>(`/search?${params.toString()}`);
}

export function askQuestion(jobId: string, question: string): Promise<Answer> {
  return request<Answer>(`/jobs/${encodeURIComponent(jobId)}/ask`, {
    method: "POST",
    body: JSON.stringify({ question }),
  });
}

export function createWorkspace(
  name: string,
  workspaceId?: string,
): Promise<Workspace & { workspace_id: string }> {
  return request<Workspace & { workspace_id: string }>("/workspaces", {
    method: "POST",
    body: JSON.stringify({ name, workspace_id: workspaceId ?? null }),
  });
}

export function getHistory(jobId: string, workspaceId: string): Promise<HistoryPayload> {
  const params = new URLSearchParams({ workspace_id: workspaceId });
  return request<HistoryPayload>(
    `/jobs/${encodeURIComponent(jobId)}/history?${params.toString()}`,
  );
}

export function frameUrl(jobId: string, framePath: string): string {
  const relative = framePath
    .replace(/\\/g, "/")
    .replace(/^frames\//, "")
    .split("/")
    .map(encodeURIComponent)
    .join("/");
  return `${API_ROOT}/jobs/${encodeURIComponent(jobId)}/frames/${relative}`;
}

export function videoUrl(jobId: string): string {
  return `${API_ROOT}/jobs/${encodeURIComponent(jobId)}/video`;
}

export function jobEventsUrl(jobId: string, after = 0): string {
  return `${API_ROOT}/jobs/${encodeURIComponent(jobId)}/events?after=${after}`;
}

export interface UploadOptions {
  profile: ProfileName;
  onProgress?: (fraction: number, uploadedBytes: number) => void;
  signal?: AbortSignal;
}

export async function uploadFile(file: File, options: UploadOptions): Promise<Job> {
  const session = await request<UploadStatus>("/uploads", {
    method: "POST",
    body: JSON.stringify({ filename: file.name, size: file.size }),
  });
  const chunkSize = session.chunk_size ?? 1024 * 1024;
  let offset = session.offset ?? 0;
  while (offset < file.size) {
    if (options.signal?.aborted) {
      throw new DOMException("Upload cancelled.", "AbortError");
    }
    const end = Math.min(file.size, offset + chunkSize);
    const chunk = file.slice(offset, end);
    let response: Response;
    try {
      response = await fetch(`${API_ROOT}/uploads/${encodeURIComponent(session.upload_id)}`, {
        method: "PATCH",
        headers: {
          Accept: "application/json",
          "Content-Type": "application/octet-stream",
          "X-Upload-Offset": String(offset),
        },
        body: chunk,
        signal: options.signal,
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") {
        throw error;
      }
      throw new ApiError(0, "The upload was interrupted.", "Check the server and try again.");
    }
    if (!response.ok) {
      throw await responseError(response);
    }
    const status = (await response.json()) as UploadStatus;
    offset = status.offset;
    options.onProgress?.(Math.min(1, offset / Math.max(1, file.size)), offset);
  }
  const completed = await request<Job>(
    `/uploads/${encodeURIComponent(session.upload_id)}/complete?profile=${encodeURIComponent(
      options.profile,
    )}`,
    { method: "POST" },
  );
  options.onProgress?.(1, file.size);
  return completed;
}

function parseEventBlock(
  block: string,
  onEvent: (name: string, data: unknown) => void,
): void {
  let name = "message";
  const data: string[] = [];
  for (const rawLine of block.split(/\r?\n/)) {
    if (!rawLine || rawLine.startsWith(":")) {
      continue;
    }
    if (rawLine.startsWith("event:")) {
      name = rawLine.slice(6).trim() || "message";
    } else if (rawLine.startsWith("data:")) {
      data.push(rawLine.slice(5).replace(/^ /, ""));
    }
  }
  if (!data.length) {
    return;
  }
  const joined = data.join("\n");
  let payload: unknown = joined;
  try {
    payload = JSON.parse(joined);
  } catch {
    // Keep plain-text data.
  }
  onEvent(name, payload);
}

export async function streamSSE(
  path: string,
  init: RequestInit,
  onEvent: (name: string, data: unknown) => void,
  signal?: AbortSignal,
): Promise<void> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "text/event-stream");
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  let response: Response;
  try {
    response = await fetch(`${API_ROOT}${path}`, { ...init, headers, signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") {
      throw error;
    }
    throw new ApiError(0, "The local server is not reachable.", "Start it with `vtr serve`.");
  }
  if (!response.ok) {
    throw await responseError(response);
  }
  if (!response.body) {
    throw new ApiError(0, "Streaming is not supported by this browser.");
  }
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      parseEventBlock(block, onEvent);
      boundary = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) {
    parseEventBlock(buffer, onEvent);
  }
}

export function streamChat(
  jobId: string,
  question: string,
  workspaceId: string,
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  return streamSSE(
    `/jobs/${encodeURIComponent(jobId)}/chat`,
    {
      method: "POST",
      body: JSON.stringify({ question, workspace_id: workspaceId }),
    },
    (name, data) => {
      if (data && typeof data === "object") {
        onEvent({ ...(data as ChatEvent), type: name });
      } else {
        onEvent({ type: name });
      }
    },
    signal,
  );
}
