import { useEffect, useRef, useState, type CSSProperties } from 'react';
import { AgentPanel } from './components/AgentPanel';
import { BenchBoundary } from './components/BenchBoundary';
import { Diagnostics } from './components/Diagnostics';
import { ExportsPanel } from './components/ExportsPanel';
import { FirmwarePanel } from './components/FirmwarePanel';
import { HardwarePanel } from './components/HardwarePanel';
import { Inspector } from './components/Inspector';
import { LearnPanel } from './components/LearnPanel';
import { Mark } from './components/Mark';
import { MechanicalPanel } from './components/MechanicalPanel';
import { MeterPanel } from './components/MeterPanel';
import { MobileDockTabs, type MobileDockTab } from './components/MobileDockTabs';
import { formatCapacitanceNf, formatElectrolyticValue } from './state/docOps';
import { PartsTray } from './components/PartsTray';
import { PcbPanel } from './components/PcbPanel';
import { PhotoPanel } from './components/PhotoPanel';
import { BuildPanel } from './components/BuildPanel';
import { ProjectList } from './components/ProjectList';
import { ReadinessPanel } from './components/ReadinessPanel';
import { SchematicPanel } from './components/SchematicPanel';
import { projectBoard } from './scene/layout';
import { CloseIcon } from './components/Icons';
import { initInstallPrompt, promptInstall, subscribeInstallState } from './pwa';
import { Bench } from './scene/Bench';
import { useProject, type SaveState } from './state/project';

function saveLabel(state: SaveState): string {
  switch (state) {
    case 'saved':
      return 'Saved';
    case 'dirty':
      return 'Unsaved';
    case 'saving':
      return 'Saving';
    case 'offline':
      return 'Offline';
    case 'conflict':
      return 'Conflict';
    case 'error':
      return 'Save error';
    default:
      return 'Loading';
  }
}

function ProjectNameField() {
  const project = useProject((state) => state.project);
  const saveState = useProject((state) => state.saveState);
  const saveError = useProject((state) => state.saveError);
  const renameProject = useProject((state) => state.renameProject);
  const [name, setName] = useState(project?.name ?? '');

  useEffect(() => {
    setName(project?.name ?? '');
  }, [project?.id, project?.name]);

  if (!project) {
    return (
      <div className="project-head">
        <span className="project-name-placeholder">Loading project</span>
      </div>
    );
  }

  const commit = () => {
    const trimmed = name.trim();
    if (!trimmed) {
      setName(project.name);
      return;
    }
    if (trimmed !== project.name) renameProject(trimmed);
  };

  const nameChars = Math.min(Math.max(name.trim().length, 6), 30);

  return (
    <div className="project-head">
      <input
        className="project-name"
        style={{ '--project-name-chars': nameChars } as CSSProperties}
        aria-label="Project name"
        value={name}
        disabled={project.id === 'preview-blink'}
        title={project.id === 'preview-blink' ? 'Preview project names cannot be edited' : undefined}
        onChange={(event) => setName(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === 'Enter') event.currentTarget.blur();
          if (event.key === 'Escape') {
            setName(project.name);
            event.currentTarget.blur();
          }
        }}
      />
      <span
        className={`save-state save-${saveState}`}
        title={saveError ?? `Project ${saveLabel(saveState).toLowerCase()}`}
      >
        {saveLabel(saveState)}
      </span>
    </div>
  );
}

function NoticeBar() {
  const notice = useProject((state) => state.notice);
  const saveState = useProject((state) => state.saveState);
  const clearNotice = useProject((state) => state.clearNotice);
  const resolveConflict = useProject((state) => state.resolveConflict);
  if (!notice) return null;
  return (
    <div className={`notice-bar notice-${notice.kind}`} role="status">
      <span>{notice.text}</span>
      {saveState === 'conflict' && (
        <button type="button" className="btn notice-action" onClick={() => void resolveConflict()}>
          Reload server copy
        </button>
      )}
      <button type="button" className="notice-close" aria-label="Dismiss notice" onClick={clearNotice}>
        <CloseIcon />
      </button>
    </div>
  );
}

function StageOverlay() {
  const project = useProject((state) => state.project);
  const circuit = useProject((state) => state.circuit);
  const tool = useProject((state) => state.tool);
  const placeDraft = useProject((state) => state.placeDraft);
  const wireStart = useProject((state) => state.wireStart);
  const hoverAnchor = useProject((state) => state.hoverAnchor);
  const setBenchPower = useProject((state) => state.setBenchPower);
  const cancelTool = useProject((state) => state.cancelTool);

  const power = project?.bench.power ?? false;

  let hintFine = 'Select a part or wire';
  let hintCoarse = 'Tap a part or wire to select';
  if (tool === 'place' && placeDraft) {
    const label =
      placeDraft.kind === 'resistor'
        ? `${placeDraft.value ?? 220} Ω resistor`
        : placeDraft.kind === 'led'
          ? `${placeDraft.color ?? 'red'} LED`
          : placeDraft.kind === 'capacitor'
            ? `${formatCapacitanceNf(placeDraft.capacitance_nf ?? 100)} capacitor`
            : placeDraft.kind === 'electrolytic'
              ? `${formatElectrolyticValue(placeDraft.capacitance_uf ?? 10, placeDraft.voltage ?? 25)} electrolytic capacitor`
              : placeDraft.kind === 'diode'
                ? `${placeDraft.model ?? '1N4007'} diode`
                : placeDraft.kind === 'buzzer'
                  ? `${placeDraft.rated_v ?? 5} V buzzer`
                  : 'pushbutton';
    hintFine = `Click a hole to place the ${label}`;
    hintCoarse = `Tap a hole to place the ${label}`;
  } else if (tool === 'wire') {
    if (wireStart) {
      hintFine = 'Click a second point to finish the wire';
      hintCoarse = 'Tap a second point to finish the wire';
    } else {
      hintFine = 'Click a hole or pin to start a wire';
      hintCoarse = 'Tap a hole or pin to start a wire';
    }
  } else if (tool === 'move') {
    hintFine = 'Click a hole to move the part';
    hintCoarse = 'Tap a hole to move the part';
  }

  const onLed = circuit?.leds.find((led) => led.on);
  const dcLabel =
    circuit === null
      ? 'DC check waiting'
      : circuit.status === 'off'
        ? 'DC: power off'
        : onLed
          ? `DC ${circuit.status}, ${onLed.name} ${onLed.current_ma.toFixed(1)} mA`
          : `DC ${circuit.status}`;

  return (
    <>
      <div className="stage-controls">
        <button
          type="button"
          className={`power-btn${power ? ' is-on' : ''}`}
          aria-pressed={power}
          onClick={() => setBenchPower(!power)}
          title="Toggle bench power for the DC circuit check"
        >
          <span className="power-dot" aria-hidden="true" />
          {power ? 'Power on' : 'Power off'}
        </button>
        {tool !== 'select' && (
          <button type="button" className="stage-cancel" onClick={cancelTool}>
            Cancel <kbd className="keycap">Esc</kbd>
          </button>
        )}
      </div>
      <div className="stage-meta">
        <div className="stage-guide">
          <span className="meta-chip stage-hint">
            <span className="hint-fine">{hintFine}</span>
            <span className="hint-coarse">{hintCoarse}</span>
          </span>
          <span className="stage-camera-hint">
            <span className="hint-fine">Drag to orbit, scroll to zoom, right-drag to pan</span>
            <span className="hint-coarse">Drag to orbit, pinch to zoom, two-finger pan</span>
          </span>
        </div>
        <div className="stage-status">
          {hoverAnchor && (
            <span className="meta-hover mono">
              {hoverAnchor.id.includes(':') ? 'pin' : 'hole'} {hoverAnchor.label}
            </span>
          )}
          <span className={`meta-dc meta-dc-${circuit?.status ?? 'off'}`}>{dcLabel}</span>
        </div>
      </div>
    </>
  );
}

/** Stands in for a tool that only knows the Uno. */
function UnoOnly({ eyebrow, title, text }: { eyebrow: string; title: string; text: string }) {
  return (
    <section className="dock-section">
      <p className="eyebrow">{eyebrow}</p>
      <h3>{title}</h3>
      <p className="small-note">{text}</p>
    </section>
  );
}

export default function App() {
  const bootstrap = useProject((state) => state.bootstrap);
  const project = useProject((state) => state.project);
  const loading = useProject((state) => state.loading);
  const serverOnline = useProject((state) => state.serverOnline);
  const serverVersion = useProject((state) => state.serverVersion);
  const setMode = useProject((state) => state.setMode);
  const mode = project?.mode ?? 'learn';
  const board = projectBoard(project);
  const uno = board.template === 'arduino-uno-r3';
  const esp32 =
    board.template === 'esp32-devkitc-v4' || board.template === 'esp32-devkit-v1';
  const showPcbPanel = uno || esp32;
  const projectId = project?.id ?? null;
  const [mobileTab, setMobileTab] = useState<MobileDockTab>('parts');
  const [installAvailable, setInstallAvailable] = useState(false);
  const docksRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  useEffect(() => {
    const stopListening = initInstallPrompt();
    const unsubscribe = subscribeInstallState(setInstallAvailable);
    return () => {
      unsubscribe();
      stopListening();
    };
  }, []);

  useEffect(() => {
    setMobileTab('parts');
  }, [projectId]);

  useEffect(() => {
    const docks = docksRef.current;
    if (docks) docks.scrollTop = 0;
  }, [mobileTab, projectId]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing = Boolean(
        target &&
          (target.tagName === 'INPUT' ||
            target.tagName === 'TEXTAREA' ||
            target.tagName === 'SELECT' ||
            target.isContentEditable),
      );
      if (typing) return;
      const state = useProject.getState();
      if (event.key === 'Escape') {
        if (state.tool !== 'select') state.cancelTool();
        else state.clearSelection();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'z') {
        event.preventDefault();
        if (event.shiftKey) state.redo();
        else state.undo();
        return;
      }
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'y') {
        event.preventDefault();
        state.redo();
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const serverLabel = serverOnline
    ? serverVersion
      ? `Server online, version ${serverVersion}`
      : 'Server online'
    : 'Server offline';

  return (
    <div className="app" data-mode={mode} data-mobile-tab={mobileTab}>
      <header className="topbar">
        <div className="brand">
          <Mark size={24} />
          <span className="brand-name">Kassiter</span>
          <span className="brand-tag">engineering lab</span>
        </div>

        <ProjectNameField />

        <div className="mode-switch" role="group" aria-label="Workspace mode">
          {(['learn', 'lab'] as const).map((item) => (
            <button
              key={item}
              type="button"
              className={mode === item ? 'mode active' : 'mode'}
              aria-pressed={mode === item}
              disabled={!project}
              onClick={() => setMode(item)}
            >
              {item === 'learn' ? 'Learn' : 'Lab'}
            </button>
          ))}
        </div>

        <div className="topbar-tail">
          {installAvailable && (
            <button
              type="button"
              className="install-btn"
              title="Install Kassiter as an app"
              onClick={() => void promptInstall()}
            >
              Install
            </button>
          )}
          <div
            className={serverOnline ? 'server-status is-live' : 'server-status'}
            title="Local server status"
            aria-live="polite"
            aria-label={serverLabel}
          >
            <span className="dot" aria-hidden="true" />
            <span className="server-label">{serverOnline ? 'Server ok' : 'Server offline'}</span>
            {serverOnline && serverVersion ? (
              <span className="server-version">v{serverVersion}</span>
            ) : null}
          </div>
        </div>
      </header>

      <div className="docks" ref={docksRef}>
        <MobileDockTabs active={mobileTab} mode={mode} onChange={setMobileTab} />

        <aside className="dock dock-left" aria-label="Projects, guide and parts">
          <div className="dock-group" data-group="project">
            <ProjectList />
            <ExportsPanel />
            <ReadinessPanel />
            <BuildPanel />
          </div>
          <div className="dock-group" data-group="guide">
            {mode === 'learn' && (uno ? <LearnPanel /> : <UnoOnly eyebrow="Guided lesson" title="Lessons" text="The five guided lessons use the Arduino Uno. Start a Blink lesson from Projects." />)}
            {mode === 'lab' && (
              <section className="dock-section lab-guide">
                <p className="eyebrow">Lab mode</p>
                <h2>Free bench</h2>
                <p className="lede">
                  Build freely, inspect the circuit, and approve agent patches before they change
                  the project.
                </p>
              </section>
            )}
          </div>
          <div className="dock-group" data-group="parts">
            <PartsTray />
          </div>
        </aside>

        <aside className="dock dock-right" aria-label="Inspector, schematic, firmware, diagnostics and local agent">
          <div className="dock-group" data-group="parts">
            <Inspector />
          </div>
          <div className="dock-group" data-group="guide">
            <SchematicPanel />
          </div>
          <div className="dock-group" data-group="firmware">
            <FirmwarePanel />
          </div>
          <div className="dock-group" data-group="guide">
            <Diagnostics />
            <MeterPanel />
            <HardwarePanel />
          </div>
          <div className="dock-group" data-group="project">
            {showPcbPanel ? (
              <>
                <PcbPanel />
                {uno && <MechanicalPanel />}
              </>
            ) : (
              <UnoOnly
                eyebrow="Build"
                title="Shield and case"
                text={`Kassiter makes carrier boards for the ESP32 DevKit boards and shields and cases for the Arduino Uno so far. Nothing here fits the ${board.name}. The netlist, parts list and build sheet in Exports still work.`}
              />
            )}
          </div>
          <div className="dock-group" data-group="agent">
            <AgentPanel />
            <PhotoPanel />
          </div>
        </aside>
      </div>

      <main className="stage">
        <div className="canvas-wrap">
          {project ? (
            <BenchBoundary key={project.id}>
              <Bench />
            </BenchBoundary>
          ) : (
            <div className="stage-empty">
              <Mark size={28} />
              <span className="stage-empty-title">
                {loading ? 'Loading the bench' : 'No project open'}
              </span>
              {!loading && (
                <span className="stage-empty-note">Start or open a project to begin.</span>
              )}
            </div>
          )}
        </div>
        <NoticeBar />
        {project && <StageOverlay />}
      </main>

      <footer className="statusbar">
        <span className="status-left">Local engineering bench</span>
        <span className="status-mid">
          {mode === 'learn' ? 'Learn mode' : 'Lab mode'}
          {project
            ? `, ${project.name}, ${project.modules?.length ?? 0} module${(project.modules?.length ?? 0) === 1 ? '' : 's'}, ${project.parts.length} part${project.parts.length === 1 ? '' : 's'}, ${project.wires.length} wire${project.wires.length === 1 ? '' : 's'}, ${project.breadboard === '400' ? '400-point' : '600-point'} breadboard`
            : ''}
        </span>
        <span className="status-host">{window.location.host}</span>
      </footer>
    </div>
  );
}
