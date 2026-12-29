export type Health = {
  name: string;
  version: string;
  status: string;
  phase: number;
  local_only: boolean;
};

export async function getHealth(signal?: AbortSignal): Promise<Health | null> {
  try {
    const response = await fetch('/api/health', {
      signal,
      headers: { Accept: 'application/json' },
    });
    if (!response.ok) return null;
    return (await response.json()) as Health;
  } catch {
    return null;
  }
}
