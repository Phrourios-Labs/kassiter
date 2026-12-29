export const MAX_CASING_BYTES = 1024 * 1024;

export type MechanicalHole = {
  id: string;
  x_mm: number;
  y_mm: number;
  diameter_mm: number;
};

export type MechanicalPort = {
  id: string;
  label: string;
  purpose: string;
  face: string;
  x_mm: number;
  y_mm: number;
  width_mm: number;
  height_mm: number;
  center_height_above_board_mm: number;
};

export type MechanicalBoard = {
  template: string;
  name: string;
  width_mm: number;
  depth_mm: number;
  thickness_mm: number;
  mounting_holes: MechanicalHole[];
  ports: MechanicalPort[];
  board_component_height_mm: number;
  part_allowance_mm: number;
  part_allowance_source: string;
  fingerprint: string;
};

export type MechanicalDimensions = {
  width_mm: number;
  depth_mm: number;
  height_mm: number;
};

export type MechanicalStandoff = {
  id: string;
  x_mm: number;
  y_mm: number;
  height_mm: number;
  outer_diameter_mm: number;
  hole_diameter_mm: number;
};

export type MechanicalOpening = {
  id: string;
  label: string;
  face: string;
  shape: string;
  center_u_mm: number;
  center_v_mm: number;
  width_mm?: number;
  height_mm?: number;
  diameter_mm?: number;
  purpose: string;
};

export type MechanicalOptions = Record<string, number>;

export type MechanicalEnclosure = {
  options: MechanicalOptions;
  outer: MechanicalDimensions;
  inner: MechanicalDimensions;
  wall_mm: number;
  floor_mm: number;
  lid_mm: number;
  standoffs: MechanicalStandoff[];
  openings: MechanicalOpening[];
};

export type MechanicalSeverity = 'ok' | 'warn' | 'error';

export type MechanicalReviewCheck = {
  id: string;
  severity: MechanicalSeverity;
  title: string;
  message: string;
  suggestion: string;
  subject: string;
};

export type MechanicalReview = {
  status: MechanicalSeverity;
  summary: { ok: number; warn: number; error: number; total: number };
  checks: MechanicalReviewCheck[];
  notes: string[];
};

export type PrintIssue = {
  severity: string;
  kind: string;
  subject?: string;
  message: string;
};

export type CasingPrintPart = {
  id: string;
  label?: string;
  component?: string;
  overhang_mm2?: number;
  overhang_fraction?: number;
  wall_p05_mm?: number | null;
  wall_min_mm?: number | null;
  wall_samples?: number;
  feature_mm?: number;
};

export type CasingPrintReport = {
  ok: boolean;
  wall_min_mm: number | null;
  overhang_mm2: number;
  feature_mm: number;
  issues: PrintIssue[];
  parts?: CasingPrintPart[];
};

export type CasingPackage = {
  format: string;
  version: number;
  captured_at: string;
  units: string;
  source: { tool: string; version: string; program_revision?: string | number };
  board: {
    width_mm: number;
    depth_mm: number;
    thickness_mm: number;
    mounting_holes: MechanicalHole[];
    fingerprint: string;
  };
  enclosure: {
    outer: MechanicalDimensions;
    inner: MechanicalDimensions;
    wall_mm: number;
    floor_mm: number;
    lid_mm: number;
    standoffs: MechanicalStandoff[];
    openings: MechanicalOpening[];
  };
  print_report?: CasingPrintReport;
  notes?: string;
};

export type StoredCasing = {
  format: string;
  version: number;
  imported_at: string;
  package: CasingPackage;
  review: MechanicalReview;
};

export type MechanicalResponse = {
  project_id: string;
  revision: number;
  board: MechanicalBoard;
  options: MechanicalOptions;
  enclosure: MechanicalEnclosure;
  casing: StoredCasing | null;
};

export type MechanicalProjectPayload = {
  id: string;
  revision: number;
  updated_at?: string;
  [key: string]: unknown;
};

export type ReviewResponse = {
  project: MechanicalProjectPayload;
  review: MechanicalReview;
};

export type CasingImportResponse = {
  project: MechanicalProjectPayload;
  review: MechanicalReview;
};

export type EnclosureCheckResponse = {
  options: MechanicalOptions;
  available: boolean;
  ok: boolean | null;
  warning: string | null;
  check: {
    ok: boolean;
    blocking: number;
    summary_line: string;
    issues: PrintIssue[];
  } | null;
  print_report: CasingPrintReport | null;
};

export class MechanicalApiError extends Error {
  status: number;
  code?: string;
  payload?: unknown;

  constructor(message: string, status: number, code?: string, payload?: unknown) {
    super(message);
    this.name = 'MechanicalApiError';
    this.status = status;
    this.code = code;
    this.payload = payload;
  }
}

function mechanicalBase(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/mechanical`;
}

export function mechanicalUrl(projectId: string): string {
  return mechanicalBase(projectId);
}

function withOptions(url: string, options?: MechanicalOptions): string {
  if (!options) return url;
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(options)) {
    if (Number.isFinite(value)) params.set(key, String(value));
  }
  const query = params.toString();
  return query ? `${url}?${query}` : url;
}

export function enclosureDownloadUrl(projectId: string, options?: MechanicalOptions): string {
  return withOptions(`${mechanicalBase(projectId)}/enclosure.replicator.json`, options);
}

export function enclosureCheckUrl(projectId: string, options?: MechanicalOptions): string {
  return withOptions(`${mechanicalBase(projectId)}/enclosure/check`, options);
}

async function parseError(response: Response): Promise<MechanicalApiError> {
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
  return new MechanicalApiError(message, response.status, code, payload);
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

export async function getMechanical(projectId: string): Promise<MechanicalResponse> {
  return jsonRequest<MechanicalResponse>(mechanicalBase(projectId));
}

export async function checkEnclosure(
  projectId: string,
  options?: MechanicalOptions,
): Promise<EnclosureCheckResponse> {
  return jsonRequest<EnclosureCheckResponse>(enclosureCheckUrl(projectId, options));
}

export async function importCasingPackage(
  projectId: string,
  file: File,
  expectedRevision: number,
): Promise<CasingImportResponse> {
  if (file.size > MAX_CASING_BYTES) {
    throw new MechanicalApiError('Casing package is larger than 1 MiB.', 413, 'casing_too_large');
  }
  const form = new FormData();
  form.set('file', file);
  form.set('expected_revision', String(expectedRevision));
  const response = await fetch(`${mechanicalBase(projectId)}/import`, {
    method: 'POST',
    body: form,
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as CasingImportResponse;
}

export async function runMechanicalReview(
  projectId: string,
  expectedRevision: number,
): Promise<ReviewResponse> {
  return jsonRequest<ReviewResponse>(`${mechanicalBase(projectId)}/review`, {
    method: 'POST',
    body: JSON.stringify({ expected_revision: expectedRevision }),
  });
}

export function formatNumber(value: number | null | undefined, digits = 2): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'n/a';
  const rounded = value.toFixed(digits);
  const trimmed = rounded.includes('.') ? rounded.replace(/0+$/, '').replace(/\.$/, '') : rounded;
  return trimmed === '-0' ? '0' : trimmed;
}

export function formatMm(value: number | null | undefined, digits = 2): string {
  return `${formatNumber(value, digits)} mm`;
}

export function formatDimensions(dims: MechanicalDimensions, digits = 2): string {
  return `${formatNumber(dims.width_mm, digits)} x ${formatNumber(dims.depth_mm, digits)} x ${formatNumber(dims.height_mm, digits)} mm`;
}

export function severityLabel(severity: string): string {
  if (severity === 'ok') return 'Pass';
  if (severity === 'warn') return 'Warn';
  if (severity === 'error') return 'Error';
  return 'Unknown';
}

export function purposeLabel(purpose: string): string {
  if (purpose === 'usb') return 'USB';
  if (purpose === 'power') return 'Power';
  if (purpose === 'button') return 'Button';
  if (purpose === 'vent') return 'Vent';
  if (purpose === 'display') return 'Display';
  if (purpose === 'other') return 'Other';
  return purpose;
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
