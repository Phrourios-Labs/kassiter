import type {
  BreadboardSize,
  BoardTemplateId,
  BuildSteps,
  AgentChatRequest,
  AgentChatResponse,
  Annotation,
  Attachment,
  ChatMessage,
  CircuitResult,
  FirmwareCompileResult,
  FirmwareUploadResult,
  ProjectDoc,
  ProjectSummary,
} from './types';
import type {
  HardwarePortsResponse,
  HardwareProbeRequest,
  HardwareProbeResult,
} from './hardware';

export type ProjectExportFile = 'netlist.json' | 'bom.csv' | 'build-sheet.md';

export function projectExportUrl(projectId: string, file: ProjectExportFile): string {
  return `/api/projects/${encodeURIComponent(projectId)}/export/${file}`;
}

export function projectArchiveUrl(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/archive.zip`;
}

export function buildStepsMarkdownUrl(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/export/build-steps.md`;
}

export async function getBuildSteps(projectId: string): Promise<BuildSteps> {
  return jsonRequest<BuildSteps>(`/api/projects/${encodeURIComponent(projectId)}/build-steps`);
}

export type Health = {
  name: string;
  version: string;
  status: string;
  phase: number;
  local_only: boolean;
};

export class ApiError extends Error {
  status: number;
  code?: string;
  payload?: unknown;

  constructor(message: string, status: number, code?: string, payload?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.payload = payload;
  }
}

async function parseError(response: Response): Promise<ApiError> {
  let payload: unknown = null;
  let message = `${response.status} ${response.statusText}`.trim();
  let code: string | undefined;
  try {
    const data = (await response.json()) as { error?: string; message?: string };
    payload = data;
    if (typeof data.message === 'string' && data.message) message = data.message;
    if (typeof data.error === 'string') code = data.error;
  } catch {
    // Not JSON. Keep the HTTP status message.
  }
  return new ApiError(message, response.status, code, payload);
}

async function jsonRequest<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...(init?.body ? { 'Content-Type': 'application/json' } : {}),
      ...(init?.headers ?? {}),
    },
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as T;
}

export async function getHealth(signal?: AbortSignal): Promise<Health | null> {
  try {
    return await jsonRequest<Health>('/api/health', { signal });
  } catch {
    return null;
  }
}

export async function listProjects(): Promise<ProjectSummary[]> {
  const data = await jsonRequest<{ projects: ProjectSummary[] }>('/api/projects');
  return data.projects;
}

export async function createProject(
  template: 'blink-uno' | 'blank',
  board: BoardTemplateId = 'arduino-uno-r3',
  breadboard: BreadboardSize = '600',
  name?: string,
): Promise<ProjectDoc> {
  const payload: Record<string, string> = { template, board, breadboard };
  if (name) payload.name = name;
  return jsonRequest<ProjectDoc>('/api/projects', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function getProject(projectId: string): Promise<ProjectDoc> {
  return jsonRequest<ProjectDoc>(`/api/projects/${encodeURIComponent(projectId)}`);
}

export async function importProjectArchive(file: File): Promise<ProjectDoc> {
  const form = new FormData();
  form.set('file', file);
  const response = await fetch('/api/projects/import', {
    method: 'POST',
    body: form,
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as ProjectDoc;
}

export async function saveProject(
  projectId: string,
  project: ProjectDoc,
  expectedRevision: number,
): Promise<ProjectDoc> {
  return jsonRequest<ProjectDoc>(`/api/projects/${encodeURIComponent(projectId)}`, {
    method: 'PUT',
    body: JSON.stringify({ project, expected_revision: expectedRevision }),
  });
}

export async function checkCircuit(project: ProjectDoc): Promise<CircuitResult> {
  return jsonRequest<CircuitResult>('/api/circuit/check', {
    method: 'POST',
    body: JSON.stringify({ project }),
  });
}

export async function uploadAttachment(
  projectId: string,
  file: File,
  kind = 'board-photo',
): Promise<{ attachment: Attachment; project: ProjectDoc }> {
  const form = new FormData();
  form.set('file', file);
  form.set('kind', kind);
  const response = await fetch(`/api/projects/${encodeURIComponent(projectId)}/attachments`, {
    method: 'POST',
    body: form,
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as { attachment: Attachment; project: ProjectDoc };
}

export async function putAnnotations(
  projectId: string,
  attachmentId: string,
  annotations: Annotation[],
): Promise<ProjectDoc> {
  return jsonRequest<ProjectDoc>(
    `/api/projects/${encodeURIComponent(projectId)}/attachments/${encodeURIComponent(attachmentId)}/annotations`,
    {
      method: 'PUT',
      body: JSON.stringify({ annotations }),
    },
  );
}

export async function getChat(projectId: string): Promise<ChatMessage[]> {
  const data = await jsonRequest<{ messages: ChatMessage[] }>(
    `/api/projects/${encodeURIComponent(projectId)}/chat`,
  );
  return data.messages;
}

export async function putChat(projectId: string, messages: ChatMessage[]): Promise<ChatMessage[]> {
  const data = await jsonRequest<{ messages: ChatMessage[] }>(
    `/api/projects/${encodeURIComponent(projectId)}/chat`,
    {
      method: 'PUT',
      body: JSON.stringify({ messages }),
    },
  );
  return data.messages;
}

export async function agentChat(payload: AgentChatRequest): Promise<AgentChatResponse> {
  return jsonRequest<AgentChatResponse>('/api/agent/chat', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function compileFirmware(projectId: string): Promise<FirmwareCompileResult> {
  return jsonRequest<FirmwareCompileResult>(
    `/api/projects/${encodeURIComponent(projectId)}/firmware/compile`,
    { method: 'POST' },
  );
}

export async function uploadFirmware(
  projectId: string,
  port: string,
): Promise<FirmwareUploadResult> {
  return jsonRequest<FirmwareUploadResult>(
    `/api/projects/${encodeURIComponent(projectId)}/firmware/upload`,
    { method: 'POST', body: JSON.stringify({ port }) },
  );
}

export async function listHardwarePorts(): Promise<HardwarePortsResponse> {
  return jsonRequest<HardwarePortsResponse>('/api/hardware/ports');
}

export async function probeHardware(
  payload: HardwareProbeRequest,
): Promise<HardwareProbeResult> {
  return jsonRequest<HardwareProbeResult>('/api/hardware/probe', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function transcribeAudio(wav: Blob): Promise<string> {
  const form = new FormData();
  form.set('file', wav, 'speech.wav');
  const response = await fetch('/api/voice/transcribe', {
    method: 'POST',
    body: form,
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) throw await parseError(response);
  const data = (await response.json()) as { text?: string };
  return typeof data.text === 'string' ? data.text : '';
}

export async function speakText(
  text: string,
  options?: { voice?: string; speed?: number; signal?: AbortSignal },
): Promise<Blob> {
  const response = await fetch('/api/voice/speak', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'audio/*' },
    body: JSON.stringify({ text, voice: options?.voice, speed: options?.speed }),
    signal: options?.signal,
  });
  if (!response.ok) throw await parseError(response);
  return await response.blob();
}

export function assetUrl(projectId: string, file: string): string {
  const safeFile = file
    .split('/')
    .filter((part) => part.length > 0)
    .map(encodeURIComponent)
    .join('/');
  return `/api/projects/${encodeURIComponent(projectId)}/${safeFile}`;
}
