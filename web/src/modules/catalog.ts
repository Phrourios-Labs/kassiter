import type { ModuleDef, ModuleInstance, ModulePin } from '../types';

const rawModules = import.meta.glob<ModuleDef>(
  '../../../server/kassiter_server/modules/*.json',
  { eager: true, import: 'default' },
);

function normalizeDef(raw: unknown): ModuleDef | null {
  if (!raw || typeof raw !== 'object') return null;
  const def = raw as Partial<ModuleDef>;
  if (typeof def.id !== 'string' || !/^[a-z0-9-]+$/.test(def.id)) return null;
  if (typeof def.name !== 'string' || typeof def.prefix !== 'string') return null;
  if (!Array.isArray(def.pins) || def.pins.length < 2) return null;
  const pins: ModulePin[] = def.pins
    .filter((pin) => pin && typeof pin.name === 'string')
    .map((pin) => ({
      ...pin,
      label: typeof pin.label === 'string' && pin.label ? pin.label : pin.name,
    }));
  if (pins.length < 2) return null;
  const width_mm = Number(def.width_mm) || 10;
  const height_mm = Number(def.height_mm) || 10;
  const supply = def.supply ?? { min_v: 3.3, max_v: 5, nominal_v: 5 };
  return {
    id: def.id,
    name: def.name,
    short_name: def.short_name || def.name,
    prefix: def.prefix,
    category: def.category || 'Modules',
    summary: def.summary || '',
    interface: def.interface || 'GPIO',
    width_mm,
    height_mm,
    thickness_mm: Number(def.thickness_mm) || 1.6,
    pcb_color: typeof def.pcb_color === 'string' ? def.pcb_color : '#1f6f43',
    logic_v: Number(def.logic_v) || 3.3,
    inputs_5v_tolerant: Boolean(def.inputs_5v_tolerant),
    supply: {
      min_v: Number(supply.min_v),
      max_v: Number(supply.max_v),
      nominal_v: Number(supply.nominal_v),
    },
    current_ma: def.current_ma ?? null,
    pins,
    source: def.source || '',
    source_urls: Array.isArray(def.source_urls) ? def.source_urls : [],
    notes: Array.isArray(def.notes) ? def.notes : [],
  };
}

export const MODULES: ModuleDef[] = Object.values(rawModules)
  .map(normalizeDef)
  .filter((item): item is ModuleDef => item !== null)
  .sort((a, b) => a.name.localeCompare(b.name));

export const MODULE_BY_ID: Record<string, ModuleDef> = Object.fromEntries(
  MODULES.map((item) => [item.id, item]),
);

export const MODULE_CATEGORIES: string[] = [...new Set(MODULES.map((item) => item.category))];

export function getModule(template: string | null | undefined): ModuleDef | null {
  if (!template) return null;
  return MODULE_BY_ID[template] ?? null;
}

export function modulePin(def: ModuleDef, pinName: string): ModulePin | null {
  return def.pins.find((pin) => pin.name === pinName) ?? null;
}

export function nextModuleId(
  prefix: string,
  modules: ModuleInstance[],
  reserved: Iterable<string> = [],
): string {
  const used = new Set<string>(reserved);
  for (const module of modules) used.add(module.id);
  for (let n = 1; n < 1000; n += 1) {
    const id = `${prefix}-${n}`;
    if (!used.has(id)) return id;
  }
  return `${prefix}-${Date.now()}`;
}
