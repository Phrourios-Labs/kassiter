import type { PcbDesign } from './types';

export type {
  PcbDesign,
  PcbDesignModule,
  PcbMountingHoleDesign,
  PcbPartPlacement,
  PcbRotation,
} from './types';

export type PcbMountingHole = {
  id: string;
  x_mm: number;
  y_mm: number;
  diameter_mm: number;
};

export type PcbHeaderPin = {
  pin: number;
  name: string;
  x_mm: number;
  y_mm: number;
  anchor: string;
};

export type PcbHeader = {
  id: string;
  name: string;
  label: string;
  role?: string;
  gender?: string;
  side: string;
  pin_count: number;
  pitch_mm: number;
  x_mm: number;
  y_mm: number;
  rotation_deg: number;
  pins: PcbHeaderPin[];
};

export type PcbPart = {
  id: string;
  ref: string;
  name: string;
  kind: string;
  value: number | string | null;
  color: string | null;
  pins: Record<string, string>;
  pin_anchors: Record<string, string>;
  pcb_pins: Record<string, string>;
  footprint: string;
  height_mm: number;
  x_mm: number;
  y_mm: number;
  rotation_deg: number;
  pads?: Record<string, { x_mm: number; y_mm: number }>;
  capacitance_nf?: number;
  capacitance_uf?: number;
  voltage?: number;
  model?: string;
  rated_v?: number;
};

export type PcbNetNode = {
  kind: 'header' | 'part';
  ref: string;
  pin: string;
  pcb_pin?: string;
  anchor?: string;
  part_id?: string;
};

export type PcbNet = {
  id: string;
  label: string | null;
  anchors: string[];
  board_pins: string[];
  board_pin_labels: string[];
  nodes: PcbNetNode[];
  traceable: boolean;
};

export type PcbWarning = {
  code: string;
  severity: string;
  message: string;
  part_id?: string | null;
  net_id?: string | null;
};

export type PcbConnector = {
  id: string;
  name: string;
  silkscreen_label?: string;
  side: string;
  x_mm: number;
  y_mm: number;
  modeled: boolean;
  note?: string;
};

export type PcbModule = {
  board_id: string;
  template: string;
  name: string;
  width_mm: number;
  height_mm: number;
  x_mm: number;
  y_mm: number;
  rotation_deg: number;
  headers: string[];
};

export type PcbCheckSeverity = 'error' | 'warning' | 'info';

export type PcbCheck = {
  code: string;
  severity: PcbCheckSeverity;
  message: string;
  part_id?: string;
  net_id?: string;
};

export type PcbSpec = {
  version: number;
  project: { id: string | null; name: string | null };
  template: string;
  editable?: boolean;
  board_id: string;
  width_mm: number;
  height_mm: number;
  thickness_mm: number;
  corner_radius_mm?: number;
  units: string;
  module?: PcbModule;
  mounting_holes: PcbMountingHole[];
  headers: PcbHeader[];
  parts: PcbPart[];
  nets: PcbNet[];
  anchor_to_net: Record<string, string>;
  board_pin_labels: Record<string, string>;
  connectors: PcbConnector[];
  warnings: PcbWarning[];
  checks?: PcbCheck[];
  design?: PcbDesign;
};

export type PcbExportKey =
  | 'gerbers'
  | 'kicad-zip'
  | 'pcb-svg'
  | 'schematic-svg'
  | 'json'
  | 'readable-netlist'
  | 'bom-csv'
  | 'placement-csv';

export type PcbExportInfo = {
  key: PcbExportKey;
  label: string;
  format: string;
};

export const PCB_EXPORTS: PcbExportInfo[] = [
  { key: 'gerbers', label: 'Gerbers ZIP', format: 'ZIP' },
  { key: 'kicad-zip', label: 'KiCad ZIP', format: 'ZIP' },
  { key: 'pcb-svg', label: 'PCB SVG', format: 'SVG' },
  { key: 'schematic-svg', label: 'Schematic SVG', format: 'SVG' },
  { key: 'json', label: 'Circuit JSON', format: 'JSON' },
  { key: 'readable-netlist', label: 'Readable netlist', format: 'TXT' },
  { key: 'bom-csv', label: 'BOM CSV', format: 'CSV' },
  { key: 'placement-csv', label: 'Placement CSV', format: 'CSV' },
];

export class PcbRequestError extends Error {
  status: number;
  code?: string;
  stderr?: string;

  constructor(message: string, status: number, code?: string, stderr?: string) {
    super(message);
    this.name = 'PcbRequestError';
    this.status = status;
    this.code = code;
    this.stderr = stderr;
  }
}

async function parseError(response: Response): Promise<PcbRequestError> {
  let message = `${response.status} ${response.statusText}`.trim();
  let code: string | undefined;
  let stderr: string | undefined;
  try {
    const data = (await response.json()) as {
      error?: string;
      message?: string;
      stderr?: string;
    };
    if (typeof data.message === 'string' && data.message) message = data.message;
    if (typeof data.error === 'string') code = data.error;
    if (typeof data.stderr === 'string') stderr = data.stderr;
  } catch {
    // Not JSON. Keep the HTTP status message.
  }
  return new PcbRequestError(message, response.status, code, stderr);
}

export function pcbSpecUrl(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/pcb`;
}

export function pcbTsxUrl(projectId: string): string {
  return `/api/projects/${encodeURIComponent(projectId)}/pcb/tscircuit.tsx`;
}

export function pcbExportUrl(projectId: string, format: PcbExportKey): string {
  return `/api/projects/${encodeURIComponent(projectId)}/pcb/export/${format}`;
}

export type FitCheckView = 'board' | 'letter' | 'a4';

/** True-scale drawing. The revision keeps the browser from showing an old one. */
export function pcbFitCheckUrl(projectId: string, view: FitCheckView, revision?: number | null): string {
  const query = new URLSearchParams({ view });
  if (revision !== undefined && revision !== null) query.set('rev', String(revision));
  return `/api/projects/${encodeURIComponent(projectId)}/pcb/fit-check.svg?${query}`;
}

export async function downloadFitCheck(projectId: string, view: FitCheckView): Promise<PcbDownload> {
  const response = await fetch(pcbFitCheckUrl(projectId, view), {
    headers: { Accept: 'image/svg+xml' },
  });
  if (!response.ok) throw await parseError(response);
  return {
    blob: await response.blob(),
    filename: filenameFromDisposition(
      response.headers.get('content-disposition'),
      `${projectId}-fit-check-${view}.svg`,
    ),
  };
}

export async function fetchPcbSpec(
  projectId: string,
  signal?: AbortSignal,
): Promise<PcbSpec> {
  const response = await fetch(pcbSpecUrl(projectId), {
    signal,
    headers: { Accept: 'application/json' },
  });
  if (!response.ok) throw await parseError(response);
  return (await response.json()) as PcbSpec;
}

export async function fetchPcbTsx(
  projectId: string,
  signal?: AbortSignal,
): Promise<string> {
  const response = await fetch(pcbTsxUrl(projectId), {
    signal,
    headers: { Accept: 'text/plain' },
  });
  if (!response.ok) throw await parseError(response);
  return await response.text();
}

export async function fetchPcbSvg(
  projectId: string,
  signal?: AbortSignal,
): Promise<string> {
  const response = await fetch(pcbExportUrl(projectId, 'pcb-svg'), {
    signal,
    headers: { Accept: 'image/svg+xml,text/plain' },
  });
  if (!response.ok) throw await parseError(response);
  return await response.text();
}

export type PcbDownload = {
  blob: Blob;
  filename: string;
};

function filenameFromDisposition(
  header: string | null,
  fallback: string,
): string {
  if (!header) return fallback;
  const match = /filename="?([^";]+)"?/i.exec(header);
  if (!match) return fallback;
  const name = match[1].trim().split(/[\\/]/).pop() ?? '';
  return name || fallback;
}

export async function downloadPcbExport(
  projectId: string,
  format: PcbExportKey,
  signal?: AbortSignal,
): Promise<PcbDownload> {
  const response = await fetch(pcbExportUrl(projectId, format), {
    signal,
    headers: { Accept: '*/*' },
  });
  if (!response.ok) throw await parseError(response);
  const blob = await response.blob();
  const filename = filenameFromDisposition(
    response.headers.get('content-disposition'),
    `${projectId}-${format}`,
  );
  return { blob, filename };
}

export function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
