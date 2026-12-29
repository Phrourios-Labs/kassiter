export type ReadinessSeverity = 'ok' | 'warn' | 'error' | 'info';

export type ReadinessStatus = 'ok' | 'warn' | 'error';

export type ReadinessCheck = {
  id: string;
  severity: ReadinessSeverity;
  title: string;
  message: string;
  suggestion?: string;
  detail?: string;
};

export type ReadinessCounts = {
  ok: number;
  warn: number;
  error: number;
  info: number;
};

export type ReadinessReport = {
  project_id: string | null;
  project_name: string | null;
  revision: number | null;
  generated_at: string;
  status: ReadinessStatus;
  counts: ReadinessCounts;
  checks: ReadinessCheck[];
  notes: string[];
};

export class ReadinessApiError extends Error {
  status: number;
  code?: string;
  payload?: unknown;

  constructor(message: string, status: number, code?: string, payload?: unknown) {
    super(message);
    this.name = 'ReadinessApiError';
    this.status = status;
    this.code = code;
    this.payload = payload;
  }
}

function readinessBase(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/readiness`;
}

export function readinessUrl(projectId: string, skipCompile = false): string {
  const base = readinessBase(projectId);
  return skipCompile ? `${base}?skip_compile=true` : base;
}

async function parseError(response: Response): Promise<ReadinessApiError> {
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
  return new ReadinessApiError(message, response.status, code, payload);
}

export async function fetchReadiness(
  projectId: string,
  signal?: AbortSignal,
): Promise<ReadinessReport> {
  const response = await fetch(readinessUrl(projectId), {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as ReadinessReport;
}

export function statusLabel(status: string): string {
  if (status === 'ok') return 'Ready';
  if (status === 'warn') return 'Review warnings';
  if (status === 'error') return 'Not ready';
  return 'Unknown';
}

export function severityLabel(severity: string): string {
  if (severity === 'ok') return 'Pass';
  if (severity === 'warn') return 'Warning';
  if (severity === 'error') return 'Error';
  if (severity === 'info') return 'Info';
  return 'Unknown';
}

export function formatCounts(counts: ReadinessCounts): string {
  const warning = counts.warn === 1 ? 'warning' : 'warnings';
  const error = counts.error === 1 ? 'error' : 'errors';
  const note = counts.info === 1 ? 'note' : 'notes';
  return `${counts.ok} pass, ${counts.warn} ${warning}, ${counts.error} ${error}, ${counts.info} ${note}`;
}

export function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return 'n/a';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return `${date.toLocaleDateString()} ${date.toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
  })}`;
}
