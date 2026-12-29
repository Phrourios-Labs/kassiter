import { useProject } from '../state/project';
import { WIRE_COLORS } from '../state/docOps';

export function PartsTray() {
  const tool = useProject((state) => state.tool);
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

  return (
    <section className="dock-section">
      <h3>Parts and wire</h3>
      <div className="tool-row">
        <button
          type="button"
          className={tool === 'select' ? 'tool-btn active' : 'tool-btn'}
          onClick={() => cancelTool()}
        >
          Select
        </button>
        <button
          type="button"
          className={tool === 'wire' ? 'tool-btn active' : 'tool-btn'}
          onClick={() => (tool === 'wire' ? cancelTool() : beginWire())}
          title="Click any breadboard hole or board pin to start a wire"
        >
          Wire
        </button>
        <div className="wire-swatches" aria-label="Wire color">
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
          onClick={() => (isLed('red') ? cancelTool() : beginPlace({ kind: 'led', color: 'red' }))}
        >
          <span className="part-glyph led-glyph led-red" aria-hidden="true" />
          <span>Red LED</span>
        </button>
        <button
          type="button"
          className={isLed('green') ? 'part-btn active' : 'part-btn'}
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
          onClick={() =>
            tool === 'place' && placeDraft?.kind === 'button'
              ? cancelTool()
              : beginPlace({ kind: 'button' })
          }
        >
          <span className="part-glyph button-glyph" aria-hidden="true" />
          <span>Pushbutton</span>
        </button>
      </div>

      <p className="small-note">
        Pick a part, then click a breadboard hole. Esc cancels. Parts use terminal strips a–j; wires
        also connect the rails TR/TB/BR/BN and board pins.
      </p>
    </section>
  );
}
