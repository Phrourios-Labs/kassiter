import { useSyncExternalStore } from 'react';

export type SceneProfile = {
  coarse: boolean;
  compact: boolean;
  lowPower: boolean;
  tapSlop: number;
};

function match(query: string): boolean {
  if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return false;
  return window.matchMedia(query).matches;
}

function readSceneProfile(): SceneProfile {
  if (typeof window === 'undefined') {
    return { coarse: false, compact: false, lowPower: false, tapSlop: 4 };
  }
  const coarse = match('(pointer: coarse)') || match('(hover: none)');
  const compact = window.innerWidth <= 760;
  const lowPower = coarse || compact;
  return { coarse, compact, lowPower, tapSlop: coarse ? 10 : 4 };
}

let snapshot = readSceneProfile();
const listeners = new Set<() => void>();
const mediaQueries: MediaQueryList[] = [];
let listening = false;

function sameProfile(a: SceneProfile, b: SceneProfile): boolean {
  return (
    a.coarse === b.coarse &&
    a.compact === b.compact &&
    a.lowPower === b.lowPower &&
    a.tapSlop === b.tapSlop
  );
}

function refreshProfile(): void {
  const next = readSceneProfile();
  if (sameProfile(snapshot, next)) return;
  snapshot = next;
  listeners.forEach((listener) => listener());
}

function ensureListening(): void {
  if (listening || typeof window === 'undefined') return;
  listening = true;
  if (typeof window.matchMedia === 'function') {
    for (const query of ['(pointer: coarse)', '(hover: none)', '(max-width: 760px)']) {
      const list = window.matchMedia(query);
      list.addEventListener?.('change', refreshProfile);
      mediaQueries.push(list);
    }
  }
  window.addEventListener('resize', refreshProfile, { passive: true });
  window.addEventListener('orientationchange', refreshProfile);
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  ensureListening();
  return () => {
    listeners.delete(listener);
  };
}

function getSnapshot(): SceneProfile {
  return snapshot;
}

export function useSceneProfile(): SceneProfile {
  return useSyncExternalStore(subscribe, getSnapshot, getSnapshot);
}

export function isTouchPointer(event: { nativeEvent?: unknown }): boolean {
  const native = event.nativeEvent as { pointerType?: string } | undefined;
  return native?.pointerType === 'touch';
}
