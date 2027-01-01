import { useProject } from '../state/project';
import { WIRE_COLORS } from '../state/docOps';
import { MODULES, MODULE_CATEGORIES } from '../modules/catalog';

export function PartsTray() {
  const tool = useProject((state) => state.tool);
  const project = useProject((state) => state.project);
  const selection = useProject((state) => state.selection);
  const addModule = useProject((state) => state.addModule);
  const placeDraft = useProject((state) => state.placeDraft);
  const wireColor = useProject((state) => state.wireColor);
  const beginPlace = useProject((state) => state.beginPlace);
  const beginWire = useProject((state) => state.beginWire);
  const cancelTool = useProject((state) => state.cancelTool);
  const setWireColor = useProject((state) => state.setWireColor);

  const isResistor = (value: number) =>
    tool === 'place' && placeDraft?.kind === 'resistor' && placeDraft.value === value;
  const isLed = (color: 'red' | 'green') =>
    tool === 'place' && placeDraft?.kind === 'led' && placeDraft.color === color;
  const isKind = (kind: 'capacitor' | 'electrolytic' | 'diode' | 'buzzer') =>
    tool === 'place' && placeDraft?.kind === kind;

  return (
    <section className="dock-section parts-tray">
      <h3>Parts and wire</h3>
      <div className="tool-row">
        <button
          type="button"
          className={tool === 'select' ? 'tool-btn active' : 'tool-btn'}
          aria-pressed={tool === 'select'}
          onClick={() => cancelTool()}
        >
          Select
        </button>
        <button
          type="button"
          className={tool === 'wire' ? 'tool-btn active' : 'tool-btn'}
          aria-pressed={tool === 'wire'}
          onClick={() => (tool === 'wire' ? cancelTool() : beginWire())}
          title="Click any breadboard hole or board pin to start a wire"
        >
          Wire
        </button>
        <div className="wire-swatches" role="group" aria-labelledby="tray-wire-color-label">
          <span id="tray-wire-color-label" className="swatch-label">
            Wire color
          </span>
          {WIRE_COLORS.map((color) => (
            <button
              key={color.name}
              type="button"
              className={wireColor === color.name ? 'swatch active' : 'swatch'}
              style={{ background: color.value }}
              title={color.name}
              aria-label={`${color.name} wire`}
              aria-pressed={wireColor === color.name}
              onClick={() => {
                setWireColor(color.name);
                if (tool !== 'wire') beginWire(color.name);
              }}
            />
          ))}
        </div>
      </div>

      <div className="parts-grid">
        <button
          type="button"
          className={isResistor(220) ? 'part-btn active' : 'part-btn'}
          aria-pressed={isResistor(220)}
          onClick={() =>
            isResistor(220) ? cancelTool() : beginPlace({ kind: 'resistor', value: 220 })
          }
        >
          <span className="part-glyph resistor-glyph" aria-hidden="true" />
          <span>Resistor 220 Ω</span>
        </button>
        <button
          type="button"
          className={isResistor(1000) ? 'part-btn active' : 'part-btn'}
          aria-pressed={isResistor(1000)}
          onClick={() =>
            isResistor(1000) ? cancelTool() : beginPlace({ kind: 'resistor', value: 1000 })
          }
        >
          <span className="part-glyph resistor-glyph" aria-hidden="true" />
          <span>Resistor 1 kΩ</span>
        </button>
        <button
          type="button"
          className={isLed('red') ? 'part-btn active' : 'part-btn'}
          aria-pressed={isLed('red')}
          onClick={() => (isLed('red') ? cancelTool() : beginPlace({ kind: 'led', color: 'red' }))}
        >
          <span className="part-glyph led-glyph led-red" aria-hidden="true" />
          <span>Red LED</span>
        </button>
        <button
          type="button"
          className={isLed('green') ? 'part-btn active' : 'part-btn'}
          aria-pressed={isLed('green')}
          onClick={() =>
            isLed('green') ? cancelTool() : beginPlace({ kind: 'led', color: 'green' })
          }
        >
          <span className="part-glyph led-glyph led-green" aria-hidden="true" />
          <span>Green LED</span>
        </button>
        <button
          type="button"
          className={tool === 'place' && placeDraft?.kind === 'button' ? 'part-btn active' : 'part-btn'}
          aria-pressed={tool === 'place' && placeDraft?.kind === 'button'}
          onClick={() =>
            tool === 'place' && placeDraft?.kind === 'button'
              ? cancelTool()
              : beginPlace({ kind: 'button' })
          }
        >
          <span className="part-glyph button-glyph" aria-hidden="true" />
          <span>Pushbutton</span>
        </button>
        <button
          type="button"
          className={isKind('capacitor') ? 'part-btn active' : 'part-btn'}
          aria-pressed={isKind('capacitor')}
          onClick={() =>
            isKind('capacitor') ? cancelTool() : beginPlace({ kind: 'capacitor', capacitance_nf: 100 })
          }
        >
          <span className="part-glyph capacitor-glyph" aria-hidden="true" />
          <span>Capacitor 100 nF</span>
        </button>
        <button
          type="button"
          className={isKind('electrolytic') ? 'part-btn active' : 'part-btn'}
          aria-pressed={isKind('electrolytic')}
          onClick={() =>
            isKind('electrolytic')
              ? cancelTool()
              : beginPlace({ kind: 'electrolytic', capacitance_uf: 10, voltage: 25 })
          }
        >
          <span className="part-glyph electrolytic-glyph" aria-hidden="true" />
          <span>Electrolytic 10 µF</span>
        </button>
        <button
          type="button"
          className={isKind('diode') ? 'part-btn active' : 'part-btn'}
          aria-pressed={isKind('diode')}
          onClick={() =>
            isKind('diode') ? cancelTool() : beginPlace({ kind: 'diode', model: '1N4007' })
          }
        >
          <span className="part-glyph diode-glyph" aria-hidden="true" />
          <span>Diode 1N4007</span>
        </button>
        <button
          type="button"
          className={isKind('buzzer') ? 'part-btn active' : 'part-btn'}
          aria-pressed={isKind('buzzer')}
          onClick={() =>
            isKind('buzzer') ? cancelTool() : beginPlace({ kind: 'buzzer', rated_v: 5 })
          }
        >
          <span className="part-glyph buzzer-glyph" aria-hidden="true" />
          <span>Buzzer 5 V</span>
        </button>
      </div>

      <p className="small-note">
        Pick a part, then click a breadboard hole. Esc cancels. Parts sit on terminal rows a to j.
        Wires also reach the rails TR, TB, BR and BN and the board pins.
      </p>

      <div className="module-tray" data-testid="module-tray">
        <div className="module-tray-head">
          <h4>Modules</h4>
          <span className="small-note">
            {MODULES.length} in catalog, {project?.modules.length ?? 0} on the mat
          </span>
        </div>
        {MODULES.length === 0 ? (
          <p className="small-note">No module definitions are loaded.</p>
        ) : (
          MODULE_CATEGORIES.map((category) => (
            <div key={category} className="module-group">
              <span className="module-group-label">{category}</span>
              <div className="module-list">
                {MODULES.filter((def) => def.category === category).map((def) => {
                  const selectedTemplate =
                    selection.kind === 'module'
                      ? project?.modules.find((item) => item.id === selection.id)?.template
                      : undefined;
                  const active = selectedTemplate === def.id;
                  return (
                    <button
                      key={def.id}
                      type="button"
                      className={active ? 'module-btn active' : 'module-btn'}
                      aria-pressed={active}
                      title={`${def.name}: ${def.summary}`}
                      onClick={() => addModule(def.id)}
                    >
                      <span
                        className="module-chip"
                        style={{ background: def.pcb_color }}
                        aria-hidden="true"
                      />
                      <span className="module-btn-text">
                        <span className="module-btn-name">
                          {def.short_name}
                          <span className="module-btn-cat">{def.category}</span>
                        </span>
                        <span className="module-btn-summary">{def.summary}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))
        )}
        <p className="small-note">
          Modules sit on the mat beside the breadboard. Add one, then wire its pins to holes,
          rails or board pins.
        </p>
      </div>
    </section>
  );
}
