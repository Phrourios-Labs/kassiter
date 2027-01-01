export type Mode = 'learn' | 'lab';

export type LessonId =
  | 'blink-uno'
  | 'ohms-law'
  | 'series-resistors'
  | 'parallel-resistors'
  | 'led-current';

export type BoardTemplateId =
  | 'arduino-uno-r3'
  | 'arduino-nano'
  | 'xiao-esp32s3'
  | 'lilygo-t-display-s3-amoled'
  | 'esp32-s3-n16r8'
  | 'raspberry-pi-pico'
  | 'esp32-devkitc-v4'
  | 'esp32-devkit-v1';

export type Vec3 = [number, number, number];

export type BreadboardSize = '600' | '400';

export type ModuleRotation = 0 | 90 | 180 | 270;

export type ModuleInstance = {
  id: string;
  template: string;
  position: Vec3;
  rotation: ModuleRotation;
};

export type ModulePinUse = 'gnd' | 'supply' | 'input' | 'output' | 'bidirectional' | 'other';

export type ModulePin = {
  name: string;
  label?: string;
  x_mm: number;
  y_mm: number;
  use: ModulePinUse;
  role: string;
};

export type ModuleSupply = {
  min_v: number;
  max_v: number;
  nominal_v: number;
};

export type ModuleDef = {
  id: string;
  name: string;
  short_name: string;
  prefix: string;
  category: string;
  summary: string;
  interface: string;
  width_mm: number;
  height_mm: number;
  thickness_mm: number;
  pcb_color: string;
  logic_v: number;
  inputs_5v_tolerant: boolean;
  supply: ModuleSupply;
  current_ma?: number | null;
  pins: ModulePin[];
  source: string;
  source_urls: string[];
  notes?: string[];
};

export type BoardInstance = {
  id: string;
  template: BoardTemplateId;
  position: Vec3;
  rotation: Vec3;
};

export type ResistorPart = {
  id: string;
  kind: 'resistor';
  name: string;
  value: number;
  pins: { a: string; b: string };
};

export type LedColor = 'red' | 'yellow' | 'green' | 'blue' | 'white';

export type LedPart = {
  id: string;
  kind: 'led';
  name: string;
  color: LedColor;
  pins: { anode: string; cathode: string };
};

export type ButtonPart = {
  id: string;
  kind: 'button';
  name: string;
  pins: { a: string; b: string };
  pressed: boolean;
};

export type CapacitorPart = {
  id: string;
  kind: 'capacitor';
  name: string;
  capacitance_nf: number;
  pins: { a: string; b: string };
};

export type ElectrolyticPart = {
  id: string;
  kind: 'electrolytic';
  name: string;
  capacitance_uf: number;
  voltage: number;
  pins: { plus: string; minus: string };
};

export type DiodeModel = '1N4148' | '1N4007';

export type DiodePart = {
  id: string;
  kind: 'diode';
  name: string;
  model: DiodeModel;
  pins: { anode: string; cathode: string };
};

export type BuzzerRatedV = 3.3 | 5 | 12;

export type BuzzerPart = {
  id: string;
  kind: 'buzzer';
  name: string;
  rated_v: BuzzerRatedV;
  pins: { plus: string; minus: string };
};

export type Part =
  | ResistorPart
  | LedPart
  | ButtonPart
  | CapacitorPart
  | ElectrolyticPart
  | DiodePart
  | BuzzerPart;
export type PartKind = Part['kind'];

export type Wire = {
  id: string;
  from: string;
  to: string;
  color: string;
};

export type OutputState = 'high' | 'low' | 'off';

export type BenchState = {
  power: boolean;
  outputs: Record<string, OutputState>;
};

export type AnnotationKind = 'box' | 'pin' | 'arrow' | 'text';

export type Annotation = {
  id: string;
  kind: AnnotationKind;
  x: number;
  y: number;
  w?: number;
  h?: number;
  x2?: number;
  y2?: number;
  r?: number;
  label?: string;
  color?: string;
  source: 'user' | 'agent';
  certainty: 'observed' | 'inferred' | 'unknown';
};

export type FirmwareFile = {
  path: string;
  content: string;
};

export type Firmware = {
  entry: string;
  files: FirmwareFile[];
};

export type FirmwareCompileResult = {
  ok: boolean;
  hex?: string;
  board: string;
  fqbn: string;
  format: 'hex' | 'bin' | 'uf2';
  file: string;
  size: number;
  bytes: number;
  compiler: string;
  warnings: string[];
  output: string;
};

export type FirmwareUploadResult = {
  ok: boolean;
  port: string;
  board: string;
  fqbn: string;
  file: string;
  files: string[];
  bytes: number;
  output: string;
};

export type PcbRotation = 0 | 90 | 180 | 270;

export type PcbDesignModule = {
  x_mm: number;
  y_mm: number;
  rotation_deg: PcbRotation;
};

export type PcbMountingHoleDesign = {
  id: string;
  x_mm: number;
  y_mm: number;
  diameter_mm: number;
};

export type PcbPartPlacement = {
  x_mm: number;
  y_mm: number;
  rotation_deg: PcbRotation;
};

export type PcbDesign = {
  version: 1;
  width_mm: number;
  height_mm: number;
  thickness_mm: number;
  corner_radius_mm: number;
  mounting_holes: PcbMountingHoleDesign[];
  module: PcbDesignModule;
  parts: Record<string, PcbPartPlacement>;
};

export type Attachment = {
  id: string;
  file: string;
  kind: string;
  mime: string;
  bytes: number;
  sha256: string;
  created_at: string;
  annotations: Annotation[];
};

export type ProjectDoc = {
  version: 1;
  id: string;
  name: string;
  mode: Mode;
  lesson: LessonId | null;
  created_at: string;
  updated_at: string;
  revision: number;
  boards: BoardInstance[];
  modules: ModuleInstance[];
  breadboard: BreadboardSize;
  parts: Part[];
  wires: Wire[];
  bench: BenchState;
  firmware?: Firmware;
  pcb?: PcbDesign;
  attachments: Attachment[];
  notes: unknown[];
};

export type ProjectSummary = {
  id: string;
  name: string;
  mode: Mode;
  lesson: LessonId | null;
  updated_at: string;
  revision: number;
};

export type CircuitStatus = 'off' | 'ok' | 'warning' | 'error';

export type CircuitWarning = {
  code: string;
  severity: 'error' | 'warning' | 'info';
  title: string;
  message: string;
  suggestion: string;
  part_id?: string | null;
  wire_ids?: string[];
  net_id?: string | null;
  module_id?: string | null;
  anchors?: string[];
};

export type NetKind = 'ground' | 'supply' | 'signal' | 'net';

export type CircuitNet = {
  id: string;
  label: string;
  kind: NetKind;
  anchors: string[];
};

export type CircuitProbe = {
  anchor: string;
  net_id: string;
  net_label: string;
  kind: NetKind;
  voltage: number;
  source: string;
};

export type LedReading = {
  part_id: string;
  name: string;
  current_ma: number;
  on: boolean;
  vf: number;
  voltage_drop_v: number;
};

export type ResistorReading = {
  part_id: string;
  name: string;
  current_ma: number;
  voltage_drop_v: number;
};

export type ButtonReading = {
  part_id: string;
  name: string;
  pressed: boolean;
};

export type CapacitorReading = {
  part_id: string;
  name: string;
  kind: 'capacitor' | 'electrolytic';
  capacitance_nf?: number;
  voltage_drop_v: number;
  reverse?: boolean;
  overvoltage?: boolean;
};

export type DiodeReading = {
  part_id: string;
  name: string;
  model?: string;
  forward: boolean;
  current_ma: number;
  voltage_drop_v: number;
};

export type BuzzerReading = {
  part_id: string;
  name: string;
  rated_v?: number;
  sounding: boolean;
  voltage_v: number;
  current_ma: number;
};

export type LessonStep = {
  id: string;
  title: string;
  done: boolean;
  hint: string;
};

export type LessonProgress = {
  id: LessonId;
  title?: string;
  summary?: string;
  complete: boolean;
  steps: LessonStep[];
};

export type CircuitModulePin = {
  pin: string;
  label: string;
  net_id: string | null;
  voltage: number | null;
};

export type CircuitModule = {
  module_id: string;
  template: string;
  name: string;
  powered: boolean;
  supply_v: number | null;
  ground_v: number | null;
  pins: CircuitModulePin[];
};

export type CircuitResult = {
  status: CircuitStatus;
  powered: boolean;
  short: boolean;
  warnings: CircuitWarning[];
  nets: CircuitNet[];
  net_of: Record<string, string>;
  leds: LedReading[];
  resistors: ResistorReading[];
  buttons: ButtonReading[];
  capacitors: CapacitorReading[];
  diodes: DiodeReading[];
  buzzers: BuzzerReading[];
  modules?: CircuitModule[];
  supply: { current_ma: number; d13_current_ma: number; output_currents_ma: Record<string, number> };
  net_voltages: Record<string, number>;
  probes: CircuitProbe[];
  lesson: LessonProgress | null;
};

export type ChatMessage = {
  role: 'user' | 'assistant';
  content: string;
  created_at: string;
};

export type HighlightAction = {
  type: 'highlight';
  target: 'anchor' | 'part' | 'wire' | 'net';
  id: string;
  label?: string;
};

export type FocusAction = {
  type: 'focus';
  id: string;
  label?: string;
  level?: 'info' | 'work' | 'detail';
};

export type PatchAction = {
  type: 'propose_patch';
  summary: string;
  ops: PatchOp[];
};

export type AnnotatePhotoAction = {
  type: 'annotate_photo';
  attachment_id: string;
  annotations: Annotation[];
};

export type AgentAction = HighlightAction | FocusAction | PatchAction | AnnotatePhotoAction;

export type DistributiveOmit<T, K extends PropertyKey> = T extends unknown ? Omit<T, K> : never;

export type PatchOp =
  | { op: 'add_part'; part: DistributiveOmit<Part, 'id'> & { id?: string } }
  | { op: 'move_part'; part_id: string; pins: Record<string, string> }
  | { op: 'remove_part'; part_id: string }
  | { op: 'add_wire'; wire: Omit<Wire, 'id'> & { id?: string } }
  | { op: 'remove_wire'; wire_id: string }
  | { op: 'set_power'; on: boolean }
  | { op: 'set_output'; pin: string; state: OutputState }
  | { op: 'swap_led_pins'; part_id: string };

export type AgentChatRequest = {
  project_id: string;
  message?: string;
  session_id?: string;
  image?: string;
  resume_frame?: boolean;
  attachment_id?: string;
};

export type AgentChatResponse = {
  reply: string;
  actions: AgentAction[];
  frame_request: boolean;
  messages: ChatMessage[];
  model: string;
};

export type Selection =
  | { kind: 'part'; id: string }
  | { kind: 'wire'; id: string }
  | { kind: 'module'; id: string; pin?: string }
  | { kind: 'none' };

export type Tool = 'select' | 'place' | 'wire' | 'move';

export type PlaceDraft = {
  kind: PartKind;
  value?: number;
  color?: LedColor;
  capacitance_nf?: number;
  capacitance_uf?: number;
  voltage?: number;
  model?: DiodeModel;
  rated_v?: BuzzerRatedV;
};

export type HoverAnchor = {
  id: string;
  label: string;
};

export type BuildCheckWarning = {
  code: string;
  severity: 'error' | 'warning' | 'info';
  title: string;
  message: string;
};

export type BuildAnchorRef = {
  anchor: string;
  label: string;
};

export type BuildPartStep = {
  number: number;
  kind: 'part';
  part_id: string;
  ref: string;
  title: string;
  detail: string;
  anchors: string[];
};

export type BuildModuleStep = {
  number: number;
  kind: 'module';
  module_id: string;
  ref: string;
  title: string;
  detail: string;
  anchors: string[];
};

export type BuildWireStep = {
  number: number;
  kind: 'wire';
  wire_id: string;
  color: string;
  title: string;
  detail: string;
  from: BuildAnchorRef;
  to: BuildAnchorRef;
};

export type BuildStep = BuildPartStep | BuildModuleStep | BuildWireStep;

export type BuildSteps = {
  project_id: string;
  project_name: string;
  revision: number;
  board: { template: string; name: string; instance: string };
  counts: { parts: number; wires: number; steps: number };
  checks: { status: CircuitStatus; warnings: BuildCheckWarning[] };
  steps: BuildStep[];
  markdown_filename: string;
};
