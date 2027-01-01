import { useMemo } from 'react';
import '../diagnostics.css';
import { anchorLabel, projectBoard } from '../scene/layout';
import { getModule } from '../modules/catalog';
import { useProject } from '../state/project';
import type { CircuitResult, CircuitWarning, ProjectDoc } from '../types';

const STATUS_LABEL: Record<string, string> = {
  off: 'Power off',
  ok: 'OK',
  warning: 'Warning',
  error: 'Error',
};

const SEVERITY_GROUPS: Array<{ severity: 'error' | 'warning' | 'info'; label: string }> = [
  { severity: 'error', label: 'Errors' },
  { severity: 'warning', label: 'Warnings' },
  { severity: 'info', label: 'Notes' },
];

type RevealKind = 'part' | 'wire' | 'net' | 'anchor' | 'module';

type IssueTarget = {
  kind: RevealKind;
  id: string;
  label?: string;
  pin?: string;
};

function formatCurrent(ma: number): string {
  const abs = Math.abs(ma);
  if (abs < 0.0005) return '0 mA';
  if (abs < 1) return `${(ma * 1000).toFixed(1)} µA`;
  if (abs < 100) return `${ma.toFixed(2)} mA`;
  return `${ma.toFixed(1)} mA`;
}

function formatVoltage(value: number): string {
  if (Math.abs(value) < 0.0005) return '0 V';
  if (Math.abs(value) < 10) return `${value.toFixed(3)} V`;
  return `${value.toFixed(2)} V`;
}

function netLabelFor(circuit: CircuitResult | null, netId: string | null | undefined): string | null {
  if (!circuit || !netId) return null;
  const net = circuit.nets.find((item) => item.id === netId);
  return net?.label ?? netId;
}

function warningModuleId(issue: CircuitWarning, project: ProjectDoc): string | null {
  if (issue.module_id && project.modules.some((item) => item.id === issue.module_id)) {
    return issue.module_id;
  }
  if (
    issue.part_id &&
    project.modules.some((item) => item.id === issue.part_id)
  ) {
    return issue.part_id;
  }
  const anchors = issue.anchors ?? [];
  const moduleAnchor = anchors.find((anchor) => anchor.includes(':'));
  if (moduleAnchor) {
    const id = moduleAnchor.slice(0, moduleAnchor.indexOf(':'));
    if (project.modules.some((item) => item.id === id)) return id;
  }
  if (issue.code.startsWith('module_')) {
    const text = `${issue.title} ${issue.message}`;
    for (const module of project.modules) {
      const def = getModule(module.template);
      if (
        text.includes(module.id) ||
        (def && (text.includes(def.short_name) || text.includes(def.name)))
      ) {
        return module.id;
      }
    }
  }
  return null;
}

function issueTarget(
  issue: CircuitWarning,
  circuit: CircuitResult,
  project: ProjectDoc,
): IssueTarget | null {
  const anchors = issue.anchors ?? [];
  const wireIds = issue.wire_ids ?? [];
  const moduleId = warningModuleId(issue, project);
  if (moduleId) {
    const module = project.modules.find((item) => item.id === moduleId);
    const def = module ? getModule(module.template) : null;
    const pinAnchor = anchors.find((anchor) => anchor.startsWith(`${moduleId}:`));
    const pin = pinAnchor ? pinAnchor.slice(moduleId.length + 1) : undefined;
    return {
      kind: 'module',
      id: moduleId,
      label: def?.name ?? moduleId,
      ...(pin ? { pin } : {}),
    };
  }
  if (issue.code === 'floating_pin' && anchors.length > 0) {
    return { kind: 'anchor', id: anchors[0], label: anchorLabel(anchors[0]) };
  }
  if (issue.part_id) {
    const part = project.parts.find((item) => item.id === issue.part_id);
    if (part) return { kind: 'part', id: part.id, label: part.name };
  }
  if (issue.code === 'orphan_wire' && wireIds.length > 0) {
    return { kind: 'wire', id: wireIds[0], label: wireIds[0] };
  }
  if (issue.net_id) {
    const label = netLabelFor(circuit, issue.net_id) ?? issue.net_id;
    return { kind: 'net', id: issue.net_id, label };
  }
  if (wireIds.length > 0) {
    return { kind: 'wire', id: wireIds[0], label: wireIds[0] };
  }
  if (anchors.length > 0) {
    return { kind: 'anchor', id: anchors[0], label: anchorLabel(anchors[0]) };
  }
  return null;
}

function issueMeta(
  issue: CircuitWarning,
  circuit: CircuitResult,
  project: ProjectDoc,
): string {
  const bits: string[] = [];
  if (issue.part_id) {
    const part = project.parts.find((item) => item.id === issue.part_id);
    if (part) bits.push(part.name);
  }
  const metaModuleId = warningModuleId(issue, project);
  if (metaModuleId) {
    const module = project.modules.find((item) => item.id === metaModuleId);
    const def = module ? getModule(module.template) : null;
    if (def) bits.push(def.short_name);
  }
  if (issue.net_id) {
    bits.push(`net ${netLabelFor(circuit, issue.net_id) ?? issue.net_id}`);
  }
  const wireIds = issue.wire_ids ?? [];
  if (wireIds.length > 0) {
    const shown = wireIds.slice(0, 2).join(', ');
    bits.push(`wire ${shown}${wireIds.length > 2 ? ` +${wireIds.length - 2}` : ''}`);
  }
  if (bits.length === 0) {
    const anchors = issue.anchors ?? [];
    if (anchors.length > 0) {
      const shown = anchors.slice(0, 2).map((anchor) => anchorLabel(anchor));
      bits.push(shown.join(', '));
    }
  }
  return bits.slice(0, 3).join(', ');
}

export function Diagnostics() {
  const project = useProject((state) => state.project);
  const board = projectBoard(project);
  const circuit = useProject((state) => state.circuit);
  const circuitError = useProject((state) => state.circuitError);
  const highlight = useProject((state) => state.highlight);
  const revealTarget = useProject((state) => state.revealTarget);

  const probeNets = useMemo(() => {
    if (!circuit) return [];
    return circuit.nets.filter((net) => {
      const voltage = circuit.net_voltages[net.id] ?? 0;
      if (net.kind === 'ground' || net.kind === 'supply') return true;
      if (Math.abs(voltage) > 1e-6) return true;
      return net.anchors.length > 1;
    });
  }, [circuit]);

  if (!project) return null;

  const warnings = circuit?.warnings ?? [];
  const errors = warnings.filter((item) => item.severity === 'error');
  const warns = warnings.filter((item) => item.severity === 'warning');
  const infos = warnings.filter((item) => item.severity === 'info');
  const counts = [errors.length, warns.length, infos.length];
  const summaryParts: string[] = [];
  if (counts[0] > 0) summaryParts.push(`${counts[0]} error${counts[0] === 1 ? '' : 's'}`);
  if (counts[1] > 0) summaryParts.push(`${counts[1]} warning${counts[1] === 1 ? '' : 's'}`);
  if (counts[2] > 0) summaryParts.push(`${counts[2]} note${counts[2] === 1 ? '' : 's'}`);
  const issueSummary = warnings.length === 0 ? 'No issues' : summaryParts.join(', ');
  const severityCounts: Record<'error' | 'warning' | 'info', number> = {
    error: errors.length,
    warning: warns.length,
    info: infos.length,
  };
  const activeNetId = highlight?.kind === 'net' ? highlight.id : null;
  const driven = Object.entries(circuit?.supply.output_currents_ma ?? {});
  const outputRows: Array<[string, number]> =
    driven.length > 0 ? driven : [[board.defaultOutput, 0]];

  return (
    <section className="dock-section diagnostics dx-panel">
      <h3>Circuit check</h3>
      {circuitError && (
        <p className="inline-error" role="status">
          {circuitError}
        </p>
      )}
      {!circuit && !circuitError && <p className="small-note">Checking the bench</p>}
      {circuit && (
        <>
          <div className="dx-head">
            <span className={`dx-status dx-status-${circuit.status}`}>
              {STATUS_LABEL[circuit.status] ?? circuit.status}
            </span>
            <span className="dx-count">{issueSummary}</span>
            {circuit.short && <span className="dx-short">Short</span>}
            {!circuit.powered && <span className="dx-note">Power off, readings zero.</span>}
          </div>

          {warnings.length === 0 && (
            <div className="dx-pass" role="status">
              <span className="dx-pass-mark" aria-hidden="true">
                ✓
              </span>
              <div>
                <strong>
                  {circuit.status === 'off' ? 'No wiring faults found' : 'Bench checks passed'}
                </strong>
                <p>
                  {circuit.status === 'off'
                    ? 'Power is off, so voltages and currents read zero.'
                    : 'No wiring faults or warnings in the DC model.'}
                </p>
              </div>
            </div>
          )}

          {warnings.length > 0 && (
            <div className="dx-issue-groups">
              {SEVERITY_GROUPS.map((group) => {
                const items = warnings.filter((item) => item.severity === group.severity);
                if (items.length === 0) return null;
                return (
                  <section key={group.severity} className={`dx-group dx-group-${group.severity}`}>
                    <h4 className="dx-group-title">
                      {group.label} ({severityCounts[group.severity]})
                    </h4>
                    <ul className="dx-issue-list">
                      {items.map((issue, index) => {
                        const target = issueTarget(issue, circuit, project);
                        const meta = issueMeta(issue, circuit, project);
                        return (
                          <li
                            key={`${issue.code}-${issue.part_id ?? 'x'}-${index}`}
                            className={`dx-issue dx-issue-${issue.severity}`}
                          >
                            <button
                              type="button"
                              className="dx-issue-btn"
                              disabled={!target}
                              title={target ? 'Show this on the bench' : undefined}
                              onClick={() => {
                                if (target) {
                                  revealTarget(
                                    target.kind,
                                    target.id,
                                    target.label,
                                    target.pin,
                                  );
                                }
                              }}
                            >
                              <span className="dx-issue-top">
                                <span
                                  className={`dx-dot dx-dot-${issue.severity}`}
                                  aria-hidden="true"
                                />
                                <span className="dx-issue-title">{issue.title || issue.severity}</span>
                                {meta && <span className="dx-issue-meta">{meta}</span>}
                              </span>
                              <span className="dx-issue-msg">{issue.message}</span>
                              {issue.suggestion && (
                                <span className="dx-issue-fix">
                                  <span className="dx-fix-label">Fix</span>
                                  <span>{issue.suggestion}</span>
                                </span>
                              )}
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  </section>
                );
              })}
            </div>
          )}

          <div className="dx-section-head">
            <h4>Readings</h4>
            <span className="dx-subcount">
              {circuit.leds.length + circuit.resistors.length + circuit.buttons.length} parts
            </span>
          </div>
          {(circuit.leds.length > 0 || circuit.resistors.length > 0 || circuit.buttons.length > 0) && (
            <div className="dx-readouts">
              {circuit.leds.map((led) => (
                <div key={led.part_id} className="dx-readout">
                  <span className="dx-readout-main">
                    <span className="dx-readout-name">{led.name}</span>
                    <span className="dx-readout-detail">
                      LED, Vf {formatVoltage(led.voltage_drop_v)}
                    </span>
                  </span>
                  <span className={led.on ? 'dx-readout-value is-good' : 'dx-readout-value'}>
                    {led.on ? 'Lit' : 'Off'}, {formatCurrent(led.current_ma)}
                  </span>
                </div>
              ))}
              {circuit.resistors.map((resistor) => (
                <div key={resistor.part_id} className="dx-readout">
                  <span className="dx-readout-main">
                    <span className="dx-readout-name">{resistor.name}</span>
                    <span className="dx-readout-detail">
                      Resistor, {formatVoltage(resistor.voltage_drop_v)} drop
                    </span>
                  </span>
                  <span className="dx-readout-value">
                    {formatCurrent(resistor.current_ma)}
                  </span>
                </div>
              ))}
              {circuit.buttons.map((button) => (
                <div key={button.part_id} className="dx-readout">
                  <span className="dx-readout-main">
                    <span className="dx-readout-name">{button.name}</span>
                    <span className="dx-readout-detail">Pushbutton</span>
                  </span>
                  <span className="dx-readout-value">
                    {button.pressed ? 'Closed' : 'Open'}
                  </span>
                </div>
              ))}
            </div>
          )}
          {circuit.leds.length === 0 && circuit.resistors.length === 0 && circuit.buttons.length === 0 && (
            <p className="small-note">No parts on the breadboard yet. Pick one from the parts tray.</p>
          )}
          <div className="dx-readouts">
            <div className="dx-readout">
              <span className="dx-readout-main">
                <span className="dx-readout-name">Board supply</span>
              </span>
              <span className="dx-readout-value">{formatCurrent(circuit.supply.current_ma)}</span>
            </div>
            {outputRows.map(([pin, current]) => (
              <div key={pin} className="dx-readout">
                <span className="dx-readout-main">
                  <span className="dx-readout-name">{pin} output</span>
                </span>
                <span className="dx-readout-value">{formatCurrent(current)}</span>
              </div>
            ))}
          </div>

          <div className="dx-section-head">
            <h4>Net voltages</h4>
            <span className="dx-subcount">{probeNets.length} nets</span>
          </div>
          {probeNets.length > 0 ? (
            <div className="dx-probes">
              {probeNets.map((net) => (
                <button
                  key={net.id}
                  type="button"
                  className={`dx-probe${activeNetId === net.id ? ' is-active' : ''}`}
                  title={`Show net ${net.label} on the bench`}
                  onClick={() => revealTarget('net', net.id, net.label)}
                >
                  <span className="dx-probe-name">{net.label}</span>
                  <span className={`dx-kind dx-kind-${net.kind}`}>{net.kind}</span>
                  <span className="dx-probe-v">
                    {formatVoltage(circuit.net_voltages[net.id] ?? 0)}
                  </span>
                </button>
              ))}
            </div>
          ) : (
            <p className="small-note">No nets to probe yet.</p>
          )}

          <p className="dx-limits">
            DC model only: board supplies, output pins at {board.logicV} V, resistors, LEDs and
            buttons. It does not model firmware timing, transients, wire resistance or part
            tolerances.
          </p>
        </>
      )}
    </section>
  );
}
