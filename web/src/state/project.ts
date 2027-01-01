import { create } from 'zustand';
import {
  ApiError,
  agentChat,
  checkCircuit,
  createProject,
  getChat,
  getHealth,
  getProject,
  importProjectArchive,
  listProjects,
  saveProject,
  uploadAttachment,
} from '../api';
import { normalizeFirmware } from '../firmware';
import { anchorExists, parseTerminalHole, projectBoard, setActiveScene } from '../scene/layout';
import { getModule, nextModuleId } from '../modules/catalog';
import type {
  BoardTemplateId,
  BreadboardSize,
  ModuleInstance,
  ModuleRotation,
  Vec3,
  AgentAction,
  AgentChatResponse,
  Attachment,
  BuzzerRatedV,
  ChatMessage,
  CircuitResult,
  DiodeModel,
  FocusAction,
  HighlightAction,
  LedColor,
  LessonId,
  Mode,
  OutputState,
  Part,
  PcbDesign,
  PatchAction,
  PlaceDraft,
  ProjectDoc,
  ProjectSummary,
  Selection,
  Tool,
  Wire,
} from '../types';
import {
  applyPatchOps,
  clampCapacitanceNf,
  clampElectrolyticUf,
  clampElectrolyticVoltage,
  freeModulePosition,
  makeLocalPreviewDoc,
  makePart,
  nextPartId,
  nextWireId,
  normalizeAnnotations,
  normalizeProjectDoc,
  occupiedHoles,
  partPinKeys,
  pinsAtHole,
  swapPartPinAnchors,
} from './docOps';

export type SaveState = 'idle' | 'saved' | 'dirty' | 'saving' | 'offline' | 'conflict' | 'error';

export type Notice = {
  kind: 'info' | 'good' | 'error';
  text: string;
};

export type Highlight = {
  kind: 'anchor' | 'part' | 'wire' | 'net' | 'module';
  id: string;
  label?: string;
};

export type Focus = {
  id: string;
  label?: string;
  level?: 'info' | 'work' | 'detail';
};

type ProjectState = {
  booted: boolean;
  loading: boolean;
  serverOnline: boolean;
  serverVersion: string | null;
  projects: ProjectSummary[];
  project: ProjectDoc | null;
  serverRevision: number;
  saveState: SaveState;
  saveError: string | null;
  notice: Notice | null;
  conflictProject: ProjectDoc | null;
  circuit: CircuitResult | null;
  circuitError: string | null;
  runtimeOutputs: Record<string, OutputState>;
  past: ProjectDoc[];
  future: ProjectDoc[];
  editSeq: number;
  lastSavedAt: string | null;

  tool: Tool;
  placeDraft: PlaceDraft | null;
  movePartId: string | null;
  wireStart: string | null;
  wireColor: string;
  hoverAnchor: { id: string; label: string } | null;
  selection: Selection;
  highlight: Highlight | null;
  focus: Focus | null;
  selectedAttachmentId: string | null;

  messages: ChatMessage[];
  agentPending: boolean;
  agentError: string | null;
  frameRequest: { reason?: string } | null;
  proposePatch: PatchAction | null;
  sessionId: string;

  bootstrap: () => Promise<void>;
  refreshProjects: () => Promise<void>;
  openProject: (id: string) => Promise<void>;
  newProject: (
    template: 'blink-uno' | 'blank',
    board?: BoardTemplateId,
    breadboard?: BreadboardSize,
  ) => Promise<void>;
  importProject: (file: File) => Promise<void>;
  renameProject: (name: string) => void;
  setMode: (mode: Mode) => void;
  setLesson: (lessonId: LessonId | null) => void;
  setNotice: (notice: Notice | null) => void;
  clearNotice: () => void;
  save: () => Promise<boolean>;
  flushSave: () => Promise<boolean>;
  resolveConflict: () => Promise<void>;

  undo: () => void;
  redo: () => void;
  setTool: (tool: Tool) => void;
  beginPlace: (draft: PlaceDraft) => void;
  beginWire: (color?: string) => void;
  beginMove: (partId: string) => void;
  cancelTool: () => void;
  setWireColor: (color: string) => void;
  setHoverAnchor: (hover: { id: string; label: string } | null) => void;
  handleAnchorClick: (anchor: string) => void;
  selectPart: (id: string) => void;
  selectWire: (id: string) => void;
  clearSelection: () => void;
  revealTarget: (kind: Highlight['kind'], id: string, label?: string, pin?: string) => void;
  selectModule: (id: string, pin?: string) => void;
  addModule: (template: string) => void;
  rotateModule: (id: string) => void;
  removeModule: (id: string) => void;
  moveModule: (id: string, position: Vec3) => void;
  removePart: (id: string) => void;
  removeWire: (id: string) => void;
  updateResistorValue: (id: string, value: number) => void;
  updateLedColor: (id: string, color: LedColor) => void;
  updateCapacitor: (id: string, capacitance_nf: number) => void;
  updateElectrolytic: (
    id: string,
    patch: { capacitance_uf?: number; voltage?: number },
  ) => void;
  updateDiodeModel: (id: string, model: DiodeModel) => void;
  updateBuzzerRatedV: (id: string, rated_v: BuzzerRatedV) => void;
  setPartPressed: (id: string, pressed: boolean) => void;
  swapPartPins: (id: string) => void;
  setWireColorById: (id: string, color: string) => void;
  setBenchPower: (on: boolean) => void;
  setOutput: (pin: string, state: 'high' | 'low' | 'off') => void;
  setRuntimeOutput: (pin: string, state: OutputState) => void;
  updateFirmwareFile: (path: string, content: string) => void;
  setPcbDesign: (design: PcbDesign) => void;
  resetPcbDesign: () => void;

  sendAgentMessage: (
    message: string,
    opts?: { image?: string; attachmentId?: string; resume?: boolean },
  ) => Promise<AgentChatResponse | null>;
  resumeAgentWithFrame: (image: string) => Promise<AgentChatResponse | null>;
  dismissFrameRequest: () => void;
  clearAgentError: () => void;
  applyProposedPatch: () => void;
  dismissProposedPatch: () => void;

  uploadPhoto: (file: File) => Promise<Attachment | null>;
  selectAttachment: (id: string | null) => void;
  removeAnnotation: (attachmentId: string, annotationId: string) => void;
};

function nowIso(): string {
  return new Date().toISOString();
}

function newSessionId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID();
  return `s-${Math.random().toString(36).slice(2)}-${Date.now().toString(36)}`;
}

function summaryOf(doc: ProjectDoc): ProjectSummary {
  return {
    id: doc.id,
    name: doc.name,
    mode: doc.mode,
    lesson: doc.lesson,
    updated_at: doc.updated_at,
    revision: doc.revision,
  };
}

function sortProjects(projects: ProjectSummary[]): ProjectSummary[] {
  return [...projects].sort((a, b) => (a.updated_at < b.updated_at ? 1 : -1));
}

function errorMessage(error: unknown, fallback: string): string {
  if (error instanceof Error && error.message) return error.message;
  return fallback;
}

function asWire(id: string, from: string, to: string, color: string): Wire {
  return { id, from, to, color };
}

export const useProject = create<ProjectState>((set, get) => {
  let saveTimer: ReturnType<typeof setTimeout> | null = null;
  let saveInFlight = false;
  let saveQueued = false;
  let retryTimer: ReturnType<typeof setTimeout> | null = null;
  let circuitTimer: ReturnType<typeof setTimeout> | null = null;
  let circuitRun = 0;

  function clearSaveTimers() {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = null;
    if (retryTimer) clearTimeout(retryTimer);
    retryTimer = null;
  }

  function scheduleSave(delay = 550) {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(() => {
      saveTimer = null;
      void get().save();
    }, delay);
  }

  function scheduleCircuit(delay = 100) {
    if (circuitTimer) clearTimeout(circuitTimer);
    circuitTimer = setTimeout(() => {
      circuitTimer = null;
      void runCircuit();
    }, delay);
  }

  async function runCircuit() {
    const project = get().project;
    if (!project) return;
    const runtime = get().runtimeOutputs;
    const checked =
      Object.keys(runtime).length > 0
        ? {
            ...project,
            bench: { ...project.bench, outputs: { ...project.bench.outputs, ...runtime } },
          }
        : project;
    const run = ++circuitRun;
    const projectId = project.id;
    try {
      const result = await checkCircuit(checked);
      if (run !== circuitRun) return;
      if (get().project?.id !== projectId) return;
      set({ circuit: result, circuitError: null });
    } catch (error) {
      if (run !== circuitRun) return;
      if (get().project?.id !== projectId) return;
      if (error instanceof ApiError && error.status === 404) {
        set({ circuit: null, circuitError: 'Circuit check endpoint is not available on the server.' });
      } else {
        set({
          circuit: null,
          circuitError: get().serverOnline
            ? errorMessage(error, 'Circuit check failed.')
            : 'Circuit check needs the local server.',
        });
      }
    }
  }

  function mutateProject(label: string, fn: (draft: ProjectDoc) => void, extra?: Partial<ProjectState>) {
    const current = get().project;
    if (!current) return;
    const snapshot = structuredClone(current);
    const draft = structuredClone(current);
    try {
      fn(draft);
    } catch (error) {
      set({ notice: { kind: 'error', text: errorMessage(error, `${label} failed.`) } });
      return;
    }
    draft.updated_at = nowIso();
    draft.revision = get().serverRevision;
    set({
      project: draft,
      past: [...get().past.slice(-39), snapshot],
      future: [],
      editSeq: get().editSeq + 1,
      saveState: get().project?.id === 'preview-blink' ? 'offline' : 'dirty',
      saveError: null,
      notice: null,
      conflictProject: null,
      ...extra,
    });
    if (draft.id !== 'preview-blink') scheduleSave();
    scheduleCircuit();
  }

  function applyProjectsSummary(doc: ProjectDoc) {
    const current = get().projects;
    const others = current.filter((item) => item.id !== doc.id);
    set({ projects: sortProjects([summaryOf(doc), ...others]) });
  }

  function applyHighlight(action: HighlightAction) {
    set({ highlight: { kind: action.target, id: action.id, label: action.label } });
  }

  function applyFocus(action: FocusAction) {
    const project = get().project;
    let highlight: Highlight | null = null;
    if (project?.parts.some((part) => part.id === action.id)) {
      highlight = { kind: 'part', id: action.id, label: action.label };
    } else if (project?.modules.some((module) => module.id === action.id)) {
      highlight = { kind: 'module', id: action.id, label: action.label };
    } else if (project?.wires.some((wire) => wire.id === action.id)) {
      highlight = { kind: 'wire', id: action.id, label: action.label };
    } else if (anchorExists(action.id, project)) {
      highlight = { kind: 'anchor', id: action.id, label: action.label };
    }
    set({
      focus: { id: action.id, label: action.label, level: action.level },
      ...(highlight ? { highlight } : {}),
    });
  }

  function applyAgentActions(actions: AgentAction[]) {
    let annotated = false;
    for (const action of actions) {
      if (action.type === 'highlight') {
        applyHighlight(action);
      } else if (action.type === 'focus') {
        applyFocus(action);
      } else if (action.type === 'propose_patch') {
        set({ proposePatch: action });
      } else if (action.type === 'annotate_photo') {
        const project = get().project;
        if (!project) continue;
        const attachment = project.attachments.find((item) => item.id === action.attachment_id);
        if (!attachment) continue;
        const marks = normalizeAnnotations(action.annotations, 'agent', 'agent');
        if (marks.length === 0) continue;
        mutateProject('annotate photo', (doc) => {
          const target = doc.attachments.find((item) => item.id === action.attachment_id);
          if (!target) return;
          target.annotations = [
            ...target.annotations.filter((mark) => mark.source !== 'agent'),
            ...marks,
          ];
        });
        annotated = true;
        set({ selectedAttachmentId: action.attachment_id });
      }
    }
    if (annotated) {
      set({ notice: { kind: 'info', text: 'Agent annotations saved to the photo.' } });
    }
  }

  async function saveInternal(): Promise<boolean> {
    const project = get().project;
    if (!project) return false;
    if (!get().serverOnline || project.id === 'preview-blink') {
      set({ saveState: 'offline' });
      return false;
    }
    if (get().saveState === 'conflict') return false;
    if (saveInFlight) {
      saveQueued = true;
      return false;
    }
    if (saveTimer) {
      clearTimeout(saveTimer);
      saveTimer = null;
    }
    const snapshot = structuredClone(get().project as ProjectDoc);
    const expected = get().serverRevision;
    const seq = get().editSeq;
    saveInFlight = true;
    set({ saveState: 'saving', saveError: null });
    let ok = false;
    try {
      const saved = await saveProject(snapshot.id, snapshot, expected);
      if (get().project?.id !== snapshot.id) {
        return true;
      }
      set({ serverRevision: saved.revision });
      applyProjectsSummary(saved);
      if (seq === get().editSeq) {
        set({
          project: saved,
          saveState: 'saved',
          saveError: null,
          lastSavedAt: saved.updated_at,
        });
        ok = true;
      } else {
        const current = get().project;
        if (current) current.revision = saved.revision;
        set({ saveState: 'dirty', project: current ?? undefined });
        scheduleSave(120);
      }
      if (saveQueued) {
        saveQueued = false;
        scheduleSave(0);
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        const payload = error.payload as { project?: ProjectDoc } | undefined;
        set({
          saveState: 'conflict',
          saveError: 'This project changed on the server.',
          conflictProject: payload?.project ?? null,
          notice: {
            kind: 'error',
            text: 'This project changed elsewhere. Reload the server copy to continue.',
          },
        });
      } else if (error instanceof ApiError && error.status < 500) {
        set({
          saveState: 'error',
          saveError: error.message,
          notice: { kind: 'error', text: error.message },
        });
      } else {
        set({
          saveState: 'offline',
          saveError: errorMessage(error, 'Server unreachable.'),
        });
        if (!retryTimer) {
          retryTimer = setTimeout(() => {
            retryTimer = null;
            if (get().saveState === 'offline' || get().saveState === 'dirty') void get().save();
          }, 4000);
        }
      }
    } finally {
      saveInFlight = false;
    }
    return ok;
  }

  async function waitForSaved(): Promise<boolean> {
    const initial = get();
    if (!initial.project || initial.project.id === 'preview-blink' || !initial.serverOnline) return false;
    for (let attempt = 0; attempt < 40; attempt += 1) {
      const current = get();
      if (current.saveState === 'saved' && !saveInFlight) return true;
      if (current.saveState === 'conflict' || current.saveState === 'error') return false;
      if (current.saveState === 'offline' && !saveInFlight) return false;
      if (!saveInFlight) {
        const ok = await saveInternal();
        if (ok) return true;
      }
      await new Promise((resolve) => setTimeout(resolve, 75));
    }
    return get().saveState === 'saved' && !saveInFlight;
  }

  async function flushBeforeSwitch() {
    const state = get();
    if (!state.project || state.project.id === 'preview-blink' || !state.serverOnline) return;
    if (state.saveState === 'saved' && !saveInFlight) return;
    await waitForSaved();
  }

  function adoptProject(doc: ProjectDoc, messages: ChatMessage[]) {
    doc = normalizeProjectDoc({ ...doc, firmware: normalizeFirmware(doc.firmware) });
    doc.modules = doc.modules ?? [];
    if (circuitTimer) clearTimeout(circuitTimer);
    circuitTimer = null;
    circuitRun += 1;
    clearSaveTimers();
    saveInFlight = false;
    saveQueued = false;
    set({
      project: doc,
      serverRevision: doc.revision,
      projects: sortProjects([summaryOf(doc), ...get().projects.filter((item) => item.id !== doc.id)]),
      messages,
      sessionId: newSessionId(),
      past: [],
      future: [],
      editSeq: get().editSeq + 1,
      saveState: get().serverOnline ? 'saved' : 'offline',
      saveError: null,
      conflictProject: null,
      notice: null,
      circuit: null,
      circuitError: null,
      runtimeOutputs: {},
      tool: 'select',
      placeDraft: null,
      movePartId: null,
      wireStart: null,
      selection: { kind: 'none' },
      hoverAnchor: null,
      highlight: null,
      focus: null,
      selectedAttachmentId: doc.attachments[doc.attachments.length - 1]?.id ?? null,
      frameRequest: null,
      proposePatch: null,
      agentError: null,
      agentPending: false,
      lastSavedAt: doc.revision > 0 ? doc.updated_at : null,
    });
    scheduleCircuit(0);
  }

  return {
    booted: false,
    loading: false,
    serverOnline: false,
    serverVersion: null,
    projects: [],
    project: null,
    serverRevision: 0,
    saveState: 'idle',
    saveError: null,
    notice: null,
    conflictProject: null,
    circuit: null,
    circuitError: null,
    runtimeOutputs: {},
    past: [],
    future: [],
    editSeq: 0,
    lastSavedAt: null,

    tool: 'select',
    placeDraft: null,
    movePartId: null,
    wireStart: null,
    wireColor: 'amber',
    hoverAnchor: null,
    selection: { kind: 'none' },
    highlight: null,
    focus: null,
    selectedAttachmentId: null,

    messages: [],
    agentPending: false,
    agentError: null,
    frameRequest: null,
    proposePatch: null,
    sessionId: newSessionId(),

    async bootstrap() {
      if (get().booted) return;
      set({ booted: true, loading: true });
      try {
        const health = await getHealth();
        let projects = await listProjects();
        let project: ProjectDoc;
        if (projects.length === 0) {
          project = await createProject('blink-uno');
          projects = await listProjects();
        } else {
          project = await getProject(projects[0].id);
        }
        const messages = await getChat(project.id).catch(() => []);
        set({
          serverOnline: true,
          serverVersion: health?.version ?? null,
          projects: sortProjects(projects),
          loading: false,
        });
        adoptProject(project, messages);
      } catch {
        const doc = makeLocalPreviewDoc();
        set({
          serverOnline: false,
          serverVersion: null,
          projects: [summaryOf(doc)],
          loading: false,
          circuitError: 'Circuit check needs the local server.',
          notice: { kind: 'error', text: 'Local server offline. Edits stay in this tab.' },
        });
        adoptProject(doc, []);
      }
    },

    async refreshProjects() {
      try {
        const projects = await listProjects();
        set({ projects: sortProjects(projects), serverOnline: true });
      } catch {
        // Keep the existing list. The save pill and notices show server trouble.
      }
    },

    async openProject(id: string) {
      if (!get().serverOnline) {
        set({ notice: { kind: 'error', text: 'The local server is offline.' } });
        return;
      }
      if (get().project?.id === id) return;
      set({ loading: true });
      await flushBeforeSwitch();
      try {
        const doc = await getProject(id);
        const messages = await getChat(id).catch(() => []);
        adoptProject(doc, messages);
        await get().refreshProjects();
      } catch (error) {
        set({ notice: { kind: 'error', text: errorMessage(error, 'Could not open project.') } });
      } finally {
        set({ loading: false });
      }
    },

    async newProject(
      template: 'blink-uno' | 'blank',
      board?: BoardTemplateId,
      breadboard?: BreadboardSize,
    ) {
      if (!get().serverOnline) {
        set({ notice: { kind: 'error', text: 'The local server is offline.' } });
        return;
      }
      set({ loading: true });
      await flushBeforeSwitch();
      try {
        const doc = await createProject(template, board, breadboard ?? '600');
        adoptProject(doc, []);
        await get().refreshProjects();
      } catch (error) {
        set({ notice: { kind: 'error', text: errorMessage(error, 'Could not create project.') } });
      } finally {
        set({ loading: false });
      }
    },

    async importProject(file: File) {
      if (!get().serverOnline) {
        set({ notice: { kind: 'error', text: 'The local server is offline.' } });
        return;
      }
      set({ loading: true });
      await flushBeforeSwitch();
      try {
        const doc = await importProjectArchive(file);
        const messages = await getChat(doc.id).catch(() => []);
        adoptProject(doc, messages);
        await get().refreshProjects();
        set({ notice: { kind: 'good', text: `Imported ${doc.name}.` } });
      } catch (error) {
        set({ notice: { kind: 'error', text: errorMessage(error, 'Could not import archive.') } });
      } finally {
        set({ loading: false });
      }
    },

    renameProject(name: string) {
      const trimmed = name.trim();
      if (!trimmed) return;
      mutateProject('rename project', (doc) => {
        doc.name = trimmed.slice(0, 80);
      });
      const project = get().project;
      if (project) applyProjectsSummary(project);
    },

    setMode(mode: Mode) {
      if (get().project?.mode === mode) return;
      mutateProject('change mode', (doc) => {
        doc.mode = mode;
      });
    },

    setLesson(lessonId: LessonId | null) {
      if (get().project?.lesson === lessonId) return;
      mutateProject(
        'change lesson',
        (doc) => {
          doc.lesson = lessonId;
        },
        {
          tool: 'select',
          placeDraft: null,
          movePartId: null,
          wireStart: null,
          selection: { kind: 'none' },
          hoverAnchor: null,
        },
      );
    },

    setNotice(notice: Notice | null) {
      set({ notice });
    },

    clearNotice() {
      set({ notice: null });
    },

    async save() {
      return saveInternal();
    },

    async flushSave() {
      return waitForSaved();
    },

    async resolveConflict() {
      let serverDoc = get().conflictProject;
      const project = get().project;
      if (!serverDoc && project) {
        try {
          serverDoc = await getProject(project.id);
        } catch (error) {
          set({ notice: { kind: 'error', text: errorMessage(error, 'Could not reload project.') } });
          return;
        }
      }
      if (!serverDoc) return;
      const messages = await getChat(serverDoc.id).catch(() => get().messages);
      adoptProject(serverDoc, messages);
      set({ notice: { kind: 'info', text: 'Loaded the server copy.' } });
    },

    undo() {
      const current = get().project;
      const past = get().past;
      if (!current || past.length === 0) return;
      const previous = past[past.length - 1];
      previous.revision = get().serverRevision;
      set({
        project: previous,
        past: past.slice(0, -1),
        future: [structuredClone(current), ...get().future].slice(0, 40),
        editSeq: get().editSeq + 1,
        saveState: 'dirty',
        notice: null,
        conflictProject: null,
      });
      scheduleSave();
      scheduleCircuit();
    },

    redo() {
      const current = get().project;
      const future = get().future;
      if (!current || future.length === 0) return;
      const next = future[0];
      next.revision = get().serverRevision;
      set({
        project: next,
        past: [...get().past.slice(-39), structuredClone(current)],
        future: future.slice(1),
        editSeq: get().editSeq + 1,
        saveState: 'dirty',
        notice: null,
        conflictProject: null,
      });
      scheduleSave();
      scheduleCircuit();
    },

    setTool(tool: Tool) {
      set({
        tool,
        placeDraft: null,
        movePartId: null,
        wireStart: null,
        selection: tool === 'select' ? get().selection : { kind: 'none' },
        notice: null,
      });
    },

    beginPlace(draft: PlaceDraft) {
      set({
        tool: 'place',
        placeDraft: draft,
        movePartId: null,
        wireStart: null,
        selection: { kind: 'none' },
        highlight: null,
        focus: null,
        notice: null,
      });
    },

    beginWire(color?: string) {
      set({
        tool: 'wire',
        wireStart: null,
        placeDraft: null,
        movePartId: null,
        selection: { kind: 'none' },
        wireColor: color ?? get().wireColor,
        highlight: null,
        focus: null,
        notice: null,
      });
    },

    beginMove(partId: string) {
      const part = get().project?.parts.find((item) => item.id === partId);
      if (!part) return;
      set({
        tool: 'move',
        movePartId: partId,
        placeDraft: null,
        wireStart: null,
        selection: { kind: 'part', id: partId },
        notice: null,
      });
    },

    cancelTool() {
      set({
        tool: 'select',
        placeDraft: null,
        movePartId: null,
        wireStart: null,
        notice: null,
      });
    },

    setWireColor(color: string) {
      set({ wireColor: color });
    },

    setHoverAnchor(hover: { id: string; label: string } | null) {
      const current = get().hoverAnchor;
      if ((current?.id ?? null) === (hover?.id ?? null)) return;
      set({ hoverAnchor: hover });
    },

    handleAnchorClick(anchor: string) {
      const state = get();
      const project = state.project;
      if (!project) return;

      if (state.tool === 'wire') {
        if (!anchorExists(anchor, project)) {
          set({ notice: { kind: 'error', text: 'That connection point does not exist.' } });
          return;
        }
        if (!state.wireStart) {
          set({ wireStart: anchor, notice: null });
          return;
        }
        if (state.wireStart === anchor) {
          set({ wireStart: null });
          return;
        }
        const from = state.wireStart;
        const color = state.wireColor;
        mutateProject('add wire', (doc) => {
          doc.wires.push(asWire(nextWireId(doc.wires), from, anchor, color));
        });
        set({ wireStart: null, notice: null });
        return;
      }

      if (state.tool === 'place' && state.placeDraft) {
        if (!parseTerminalHole(anchor)) {
          set({
            notice: {
              kind: 'error',
              text: 'Parts plug into breadboard terminal holes. Use a wire for the rails or board pins.',
            },
          });
          return;
        }
        const pins = pinsAtHole(state.placeDraft.kind, anchor);
        if (!pins) {
          set({ notice: { kind: 'error', text: 'Not enough room from that hole. Try another spot.' } });
          return;
        }
        const occupied = occupiedHoles(project.parts);
        if (Object.values(pins).some((hole) => occupied.has(hole))) {
          set({ notice: { kind: 'error', text: 'Another part already uses one of those holes.' } });
          return;
        }
        const { id, name } = nextPartId(project.parts, state.placeDraft.kind);
        const part = makePart(state.placeDraft, id, name, pins);
        mutateProject('place part', (doc) => {
          doc.parts.push(part);
        });
        set({
          tool: 'select',
          placeDraft: null,
          selection: { kind: 'part', id: part.id },
          hoverAnchor: null,
          notice: null,
        });
        return;
      }

      if (state.tool === 'move' && state.movePartId) {
        const part = project.parts.find((item) => item.id === state.movePartId);
        if (!part) {
          set({ tool: 'select', movePartId: null });
          return;
        }
        if (!parseTerminalHole(anchor)) {
          set({ notice: { kind: 'error', text: 'Parts plug into breadboard terminal holes.' } });
          return;
        }
        const pins = pinsAtHole(part.kind, anchor);
        if (!pins) {
          set({ notice: { kind: 'error', text: 'Not enough room from that hole. Try another spot.' } });
          return;
        }
        const occupied = occupiedHoles(project.parts, part.id);
        if (Object.values(pins).some((hole) => occupied.has(hole))) {
          set({ notice: { kind: 'error', text: 'Another part already uses one of those holes.' } });
          return;
        }
        mutateProject('move part', (doc) => {
          const target = doc.parts.find((item) => item.id === part.id);
          if (!target) return;
          const [firstPin, secondPin] = partPinKeys(target.kind);
          (target as unknown as { pins: Record<string, string> }).pins = {
            [firstPin]: pins[firstPin],
            [secondPin]: pins[secondPin],
          };
        });
        set({
          tool: 'select',
          movePartId: null,
          selection: { kind: 'part', id: part.id },
          hoverAnchor: null,
          notice: null,
        });
        return;
      }

      if (state.tool === 'select' && anchor.includes(':')) {
        const index = anchor.indexOf(':');
        const moduleId = anchor.slice(0, index);
        const module = project.modules.find((item) => item.id === moduleId);
        if (module) {
          set({
            selection: { kind: 'module', id: moduleId, pin: anchor.slice(index + 1) },
            highlight: null,
            focus: null,
            notice: null,
          });
          return;
        }
      }
      set({ selection: { kind: 'none' } });
    },

    selectPart(id: string) {
      const state = get();
      if (state.tool !== 'select') return;
      if (!state.project?.parts.some((part) => part.id === id)) return;
      set({
        selection: { kind: 'part', id },
        highlight: null,
        focus: null,
        notice: null,
      });
    },

    selectWire(id: string) {
      const state = get();
      if (state.tool !== 'select') return;
      if (!state.project?.wires.some((wire) => wire.id === id)) return;
      set({
        selection: { kind: 'wire', id },
        highlight: null,
        focus: null,
        notice: null,
      });
    },

    clearSelection() {
      if (get().selection.kind === 'none') return;
      set({ selection: { kind: 'none' }, focus: null });
    },

    revealTarget(kind, id, label, pin) {
      const project = get().project;
      if (!project) return;
      const state = get();
      let focus: Focus | null = null;
      let selection: Selection = { kind: 'none' };
      if (kind === 'part') {
        if (!project.parts.some((part) => part.id === id)) return;
        focus = { id, label };
        selection = { kind: 'part', id };
      } else if (kind === 'module') {
        if (!project.modules.some((module) => module.id === id)) return;
        focus = { id, label };
        selection = { kind: 'module', id, ...(pin ? { pin } : {}) };
      } else if (kind === 'wire') {
        if (!project.wires.some((wire) => wire.id === id)) return;
        focus = { id, label };
        selection = { kind: 'wire', id };
      } else if (kind === 'anchor') {
        if (!anchorExists(id, project)) return;
        focus = { id, label };
      } else if (kind === 'net') {
        const net = state.circuit?.nets.find((item) => item.id === id);
        const anchor = net?.anchors.find((item) => anchorExists(item, project));
        if (anchor) focus = { id: anchor, label: label ?? net?.label ?? id };
      }
      set({
        highlight: { kind, id, label },
        focus,
        selection,
        tool: 'select',
        placeDraft: null,
        movePartId: null,
        wireStart: null,
        notice: null,
      });
    },

    selectModule(id: string, pin?: string) {
      const state = get();
      if (state.tool !== 'select') return;
      if (!state.project?.modules.some((module) => module.id === id)) return;
      set({
        selection: { kind: 'module', id, ...(pin ? { pin } : {}) },
        highlight: null,
        focus: null,
        notice: null,
      });
    },

    addModule(template: string) {
      const def = getModule(template);
      const current = get().project;
      if (!def || !current) return;
      const reserved = [
        ...current.boards.map((board) => board.id),
        ...current.modules.map((module) => module.id),
      ];
      const id = nextModuleId(def.prefix, current.modules, reserved);
      const position = freeModulePosition(
        def.width_mm,
        def.height_mm,
        current.modules,
        current.breadboard ?? '600',
      );
      const module: ModuleInstance = { id, template: def.id, position, rotation: 0 };
      mutateProject(
        'add module',
        (doc) => {
          doc.modules.push(module);
        },
        {
          tool: 'select',
          placeDraft: null,
          movePartId: null,
          wireStart: null,
          selection: { kind: 'module', id },
          highlight: null,
          focus: null,
          notice: null,
        },
      );
    },

    rotateModule(id: string) {
      mutateProject('rotate module', (doc) => {
        const module = doc.modules.find((item) => item.id === id);
        if (!module) return;
        module.rotation = ((Number(module.rotation) + 90) % 360) as ModuleRotation;
      });
    },

    removeModule(id: string) {
      if (!get().project?.modules.some((module) => module.id === id)) return;
      mutateProject('remove module', (doc) => {
        doc.modules = doc.modules.filter((module) => module.id !== id);
        doc.wires = doc.wires.filter(
          (wire) => !wire.from.startsWith(`${id}:`) && !wire.to.startsWith(`${id}:`),
        );
      });
      const selection = get().selection;
      if (selection.kind === 'module' && selection.id === id) {
        set({ selection: { kind: 'none' } });
      }
      if (get().wireStart?.startsWith(`${id}:`)) set({ wireStart: null });
    },

    moveModule(id: string, position: Vec3) {
      if (position.some((value) => !Number.isFinite(value))) return;
      const x = Math.min(52, Math.max(-50, position[0]));
      const z = Math.min(40, Math.max(-35, position[2]));
      mutateProject('move module', (doc) => {
        const module = doc.modules.find((item) => item.id === id);
        if (!module) return;
        module.position = [x, 0, z];
      });
    },

    removePart(id: string) {
      mutateProject('remove part', (doc) => {
        doc.parts = doc.parts.filter((part) => part.id !== id);
      });
      const sel = get().selection;
      if (sel.kind === 'part' && sel.id === id) {
        set({ selection: { kind: 'none' } });
      }
      if (get().movePartId === id) set({ tool: 'select', movePartId: null });
    },

    removeWire(id: string) {
      mutateProject('remove wire', (doc) => {
        doc.wires = doc.wires.filter((wire) => wire.id !== id);
      });
      const sel = get().selection;
      if (sel.kind === 'wire' && sel.id === id) {
        set({ selection: { kind: 'none' } });
      }
      if (get().wireStart === id) set({ wireStart: null });
    },

    updateResistorValue(id: string, value: number) {
      if (!Number.isFinite(value)) return;
      const clamped = Math.min(10_000_000, Math.max(1, value));
      mutateProject('change resistor', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (part && part.kind === 'resistor') part.value = clamped;
      });
    },

    updateLedColor(id: string, color: LedColor) {
      mutateProject('change LED color', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (part && part.kind === 'led') part.color = color;
      });
    },

    updateCapacitor(id: string, capacitance_nf: number) {
      if (!Number.isFinite(capacitance_nf)) return;
      const clamped = clampCapacitanceNf(capacitance_nf);
      mutateProject('change capacitor', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (part && part.kind === 'capacitor') part.capacitance_nf = clamped;
      });
    },

    updateElectrolytic(id: string, patch: { capacitance_uf?: number; voltage?: number }) {
      const capacitance_uf = patch.capacitance_uf;
      const voltage = patch.voltage;
      if (capacitance_uf !== undefined && !Number.isFinite(capacitance_uf)) return;
      if (voltage !== undefined && !Number.isFinite(voltage)) return;
      if (capacitance_uf === undefined && voltage === undefined) return;
      mutateProject('change electrolytic capacitor', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (!part || part.kind !== 'electrolytic') return;
        if (capacitance_uf !== undefined) {
          part.capacitance_uf = clampElectrolyticUf(capacitance_uf);
        }
        if (voltage !== undefined) {
          part.voltage = clampElectrolyticVoltage(voltage);
        }
      });
    },

    updateDiodeModel(id: string, model: DiodeModel) {
      if (model !== '1N4148' && model !== '1N4007') return;
      mutateProject('change diode model', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (part && part.kind === 'diode') part.model = model;
      });
    },

    updateBuzzerRatedV(id: string, rated_v: BuzzerRatedV) {
      if (rated_v !== 3.3 && rated_v !== 5 && rated_v !== 12) return;
      mutateProject('change buzzer rating', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (part && part.kind === 'buzzer') part.rated_v = rated_v;
      });
    },

    setPartPressed(id: string, pressed: boolean) {
      mutateProject('press button', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (part && part.kind === 'button') part.pressed = pressed;
      });
    },

    swapPartPins(id: string) {
      mutateProject('swap pins', (doc) => {
        const part = doc.parts.find((item) => item.id === id);
        if (!part) return;
        swapPartPinAnchors(part);
      });
    },

    setWireColorById(id: string, color: string) {
      mutateProject('change wire color', (doc) => {
        const wire = doc.wires.find((item) => item.id === id);
        if (wire) wire.color = color;
      });
    },

    setBenchPower(on: boolean) {
      mutateProject('set bench power', (doc) => {
        doc.bench.power = on;
      });
    },

    setOutput(pin: string, state: 'high' | 'low' | 'off') {
      if (!projectBoard(get().project).outputs.includes(pin)) return;
      mutateProject('set output', (doc) => {
        if (state === 'off') delete doc.bench.outputs[pin];
        else doc.bench.outputs[pin] = state;
      });
    },

    setRuntimeOutput(pin: string, state: OutputState) {
      if (!projectBoard(get().project).outputs.includes(pin)) return;
      const current = get().runtimeOutputs;
      if (state === 'off') {
        if (!(pin in current)) return;
        const runtimeOutputs = { ...current };
        delete runtimeOutputs[pin];
        set({ runtimeOutputs });
      } else {
        if (current[pin] === state) return;
        set({ runtimeOutputs: { ...current, [pin]: state } });
      }
      scheduleCircuit(30);
    },

    updateFirmwareFile(path: string, content: string) {
      const target = get().project?.firmware?.files.find((item) => item.path === path);
      if (target && target.content === content) return;
      mutateProject('edit firmware', (doc) => {
        const firmware = normalizeFirmware(doc.firmware);
        const file = firmware.files.find((item) => item.path === path);
        if (!file) throw new Error(`Firmware file ${path} was not found.`);
        file.content = content;
        doc.firmware = firmware;
      });
    },

    setPcbDesign(design: PcbDesign) {
      mutateProject('edit board', (doc) => {
        doc.pcb = structuredClone(design);
      });
    },

    resetPcbDesign() {
      mutateProject('reset board', (doc) => {
        delete doc.pcb;
      });
    },

    async sendAgentMessage(message, opts) {
      const project = get().project;
      if (!project) return null;
      if (!get().serverOnline) {
        set({ agentError: 'The local server is offline.' });
        return null;
      }
      const trimmed = message.trim();
      if (!trimmed && !opts?.image) return null;
      const previousMessages = get().messages;
      if (trimmed && !opts?.resume) {
        set({
          messages: [
            ...previousMessages,
            { role: 'user', content: trimmed, created_at: nowIso() },
          ],
        });
      }
      set({ agentPending: true, agentError: null, notice: null });
      const saved = await waitForSaved();
      if (!saved) {
        set({
          agentPending: false,
          agentError:
            get().saveState === 'conflict'
              ? 'Resolve the project conflict before asking the agent.'
              : 'Could not save the project before asking the agent.',
        });
        return null;
      }
      try {
        const response = await agentChat({
          project_id: project.id,
          session_id: get().sessionId,
          ...(trimmed ? { message: trimmed } : {}),
          ...(opts?.image ? { image: opts.image } : {}),
          ...(opts?.resume ? { resume_frame: true } : {}),
          ...(opts?.attachmentId ? { attachment_id: opts.attachmentId } : {}),
        });
        if (get().project?.id !== project.id) return null;
        set({
          messages: response.messages,
          agentPending: false,
          agentError: null,
          frameRequest: response.frame_request
            ? { reason: response.reply }
            : null,
        });
        applyAgentActions(response.actions);
        return response;
      } catch (error) {
        if (get().project?.id !== project.id) return null;
        set({
          agentPending: false,
          agentError: errorMessage(error, 'The local agent did not answer.'),
        });
        return null;
      }
    },

    async resumeAgentWithFrame(image: string) {
      return get().sendAgentMessage('', { image, resume: true });
    },

    dismissFrameRequest() {
      set({ frameRequest: null });
    },

    clearAgentError() {
      set({ agentError: null });
    },

    applyProposedPatch() {
      const action = get().proposePatch;
      const project = get().project;
      if (!action || !project) return;
      const preview = structuredClone(project);
      const check = applyPatchOps(preview, action.ops);
      if (check.applied === 0) {
        set({
          proposePatch: null,
          notice: {
            kind: 'error',
            text: check.errors[0] ?? 'The agent patch had no valid changes.',
          },
        });
        return;
      }
      mutateProject('apply agent patch', (doc) => {
        applyPatchOps(doc, action.ops);
      });
      set({
        proposePatch: null,
        notice: {
          kind: check.errors.length ? 'info' : 'good',
          text: check.errors.length
            ? `Applied ${check.applied} change(s); skipped ${check.errors.length}.`
            : `Applied ${check.applied} agent change(s).`,
        },
      });
    },

    dismissProposedPatch() {
      set({ proposePatch: null });
    },

    async uploadPhoto(file: File) {
      const initial = get().project;
      if (!initial) return null;
      if (!get().serverOnline) {
        set({ notice: { kind: 'error', text: 'The local server is offline.' } });
        return null;
      }
      set({ notice: null });
      const saved = await waitForSaved();
      if (!saved) {
        set({ notice: { kind: 'error', text: 'Could not save the project before uploading the photo.' } });
        return null;
      }
      try {
        const current = get().project;
        if (!current) return null;
        const snapshot = structuredClone(current);
        const { attachment, project: updated } = await uploadAttachment(current.id, file);
        if (get().project?.id !== current.id) return attachment;
        const normalized = normalizeProjectDoc(updated);
        set({
          project: normalized,
          serverRevision: normalized.revision,
          past: [...get().past.slice(-39), snapshot],
          future: [],
          editSeq: get().editSeq + 1,
          saveState: 'saved',
          saveError: null,
          selectedAttachmentId: attachment.id,
          notice: { kind: 'good', text: 'Photo saved to the project.' },
        });
        applyProjectsSummary(normalized);
        scheduleCircuit();
        return attachment;
      } catch (error) {
        set({ notice: { kind: 'error', text: errorMessage(error, 'Photo upload failed.') } });
        return null;
      }
    },

    selectAttachment(id: string | null) {
      set({ selectedAttachmentId: id });
    },

    removeAnnotation(attachmentId: string, annotationId: string) {
      mutateProject('remove annotation', (doc) => {
        const attachment = doc.attachments.find((item) => item.id === attachmentId);
        if (!attachment) return;
        attachment.annotations = attachment.annotations.filter((mark) => mark.id !== annotationId);
      });
    },
  };
});

useProject.subscribe((state) => {
  setActiveScene(state.project);
});
if (useProject.getState().project) setActiveScene(useProject.getState().project);

export function selectedPart(project: ProjectDoc | null, selection: Selection): Part | null {
  if (!project || selection.kind !== 'part') return null;
  return project.parts.find((part) => part.id === selection.id) ?? null;
}

export function selectedWire(project: ProjectDoc | null, selection: Selection): Wire | null {
  if (!project || selection.kind !== 'wire') return null;
  return project.wires.find((wire) => wire.id === selection.id) ?? null;
}
