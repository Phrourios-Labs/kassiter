export type HardwarePortProfile = 'uno' | 'esp32' | 'pico' | 'unknown';

export type HardwarePort = {
  device: string;
  description: string;
  manufacturer: string | null;
  vid: number | null;
  pid: number | null;
  serial_number: string | null;
  profile: HardwarePortProfile;
};

export type HardwarePortsResponse = {
  ports: HardwarePort[];
  pyserial: boolean;
  message?: string;
};

export type ProbeChannel = {
  id: string;
  label: string;
  role: string;
  millivolts: number;
  digital?: boolean;
  unit?: string;
};

export type ExpectedNet = {
  id: string;
  label: string;
  aliases: string[];
  role: string;
  millivolts: number;
  net: string;
  tolerance_millivolts: number;
};

export type FindingStatus = 'ok' | 'warn' | 'error';

export type ProbeFinding = {
  channel_id: string | null;
  label: string;
  role: string;
  expected: number | null;
  measured: number | null;
  delta: number | null;
  status: FindingStatus;
  suggestion: string;
};

export type ProbeSummary = {
  status: FindingStatus;
  ok: number;
  warn: number;
  error: number;
  matched: number;
  channels: number;
  expected: number;
};

export type HardwareProbeRequest = {
  project_id: string;
  port: string;
  baud?: number;
  timeout_ms?: number;
};

export type HardwareProbeResult = {
  port: string;
  protocol: number;
  firmware: string;
  board: string;
  sampled_at: string;
  channels: ProbeChannel[];
  expected: ExpectedNet[];
  findings: ProbeFinding[];
  summary: ProbeSummary;
};

export const HARDWARE_BAUD = 115200;
export const HARDWARE_TIMEOUT_MS = 1500;

export function formatMillivolts(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return 'n/a';
  return `${(value / 1000).toFixed(2)} V`;
}

export function formatDelta(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) return '';
  const volts = value / 1000;
  const sign = volts > 0 ? '+' : '';
  return `${sign}${volts.toFixed(2)} V`;
}

export function profileLabel(profile: HardwarePortProfile): string {
  if (profile === 'uno') return 'Uno';
  if (profile === 'esp32') return 'ESP32';
  if (profile === 'pico') return 'Pico';
  return 'Unknown';
}

export function formatHexId(value: number | null): string | null {
  if (value === null || !Number.isInteger(value) || value < 0) return null;
  return `0x${value.toString(16).padStart(4, '0')}`;
}

export function formatSampleTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function statusLabel(status: FindingStatus): string {
  if (status === 'ok') return 'OK';
  if (status === 'warn') return 'Warn';
  return 'Error';
}
