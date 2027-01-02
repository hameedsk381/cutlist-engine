export interface Board {
  id: string;
  label: string;
  length: number;
  width: number;
  thickness: number;
  area: number;
  material: string;
  priority: string;
  grain_locked: boolean;
  edge_band: number[];
  confidence: number;
  source_objects: string[];
  warnings: string[];
  contour: [number, number][];
  holes: [number, number][][];
  is_rectangular?: boolean;
  /** Where to mark each cutout by hand. Only on units made on the design screen. */
  cutouts?: { shape: 'rect' | 'round'; width: number; height: number; from: ['left' | 'front' | 'bottom', number][] }[];
}

export interface SheetPart {
  board_id: string;
  x: number;
  y: number;
  length: number;
  width: number;
  rotation: number;
  contour?: [number, number][];
  holes?: [number, number][][];
  priority?: string;
  label?: string;
}

export interface Offcut {
  x: number;
  y: number;
  width: number;
  height: number;
  area: number;
  reusable: boolean;
}

export interface Sheet {
  sheet_id: number;
  width: number;
  height: number;
  material: string;
  sheet_cost: number;
  currency: string;
  used_area: number;
  waste_percent: number;
  utilization_percent: number;
  parts: SheetPart[];
  offcuts: Offcut[];
  is_offcut_stock?: boolean;
  /** Saw cuts in order. Missing on projects planned before cut sequences existed. */
  cuts?: { ok: boolean; steps: CutStep[] };
}

export interface CutStep {
  step: number;
  /** 0 = cuts across the whole sheet, 1 = cuts on the strips they make, and so on. */
  stage: number;
  kind: 'split' | 'trim';
  /** horizontal: the cut line runs left-right on the drawing; vertical: top-bottom. */
  direction: 'horizontal' | 'vertical';
  /** mm from the sheet's top edge (horizontal) or left edge (vertical). */
  position: number;
  /** The same distance measured from the edge of the piece being cut. */
  from_edge: number;
  piece: [number, number];
  /** [x0, y0, x1, y1] of the cut line on the sheet. */
  line: [number, number, number, number];
  kerf: number;
  /** Parts that are finished once this cut is made. */
  frees: string[];
}

export interface MaterialSummary {
  sheet_count: number;
  waste_percent: number;
  utilization_percent: number;
  reusable_offcut_area: number;
  /** Left out for staff. */
  total_material_cost?: number;
  currency: string;
}

export interface CutlistItem {
  id: string;
  length: number;
  width: number;
  thickness: number;
  quantity: number;
  material: string;
  labels?: string[];
  board_ids?: string[];
  finished_length?: number;
  finished_width?: number;
}

export interface ExtractionReport {
  triangle_count: number;
  usable_triangle_count: number;
  plane_count: number;
  surface_count: number;
  board_count: number;
  unmatched_surface_count: number;
  confidence: number;
  warnings: string[];
  solid_part_count?: number;
  inferred_board_count?: number;
  skipped_parts?: string[];
}

export interface ModelFixReport {
  confidence: number;
  confidence_threshold: number;
  passes_gate: boolean;
  issues: string[];
  recommendations: string[];
}

export interface ExtractResult {
  session_id: string;
  extraction_report: ExtractionReport;
  model_fix_report: ModelFixReport | null;
  boards: Board[];
}

export interface FinalizeResult {
  gated: boolean;
  artifacts: { name: string; url: string }[];
  summary: ProcessResult;
}

/** A problem with the 3D model, found and measured by the software. */
export interface ModelProblem {
  code: string;
  severity: 'low' | 'medium' | 'high';
  title: string;
  detail: string;
  fix: string;
}

export interface ModelProblems {
  severity: 'none' | 'low' | 'medium' | 'high';
  items: ModelProblem[];
}

/** The same problems in plain words, written by AI from those facts. Null when AI was off or its answer was rejected. */
export interface ModelAdvice {
  headline: string;
  explanation: string;
  steps: string[];
}

export interface ProcessResult {
  boards: Board[];
  cutlist: CutlistItem[];
  sheets: Sheet[];
  ai_advice: string | null;
  /** Missing on plans made before model checks existed. */
  model_problems?: ModelProblems;
  model_advice?: ModelAdvice | null;
  material_summary: MaterialSummary;
  extraction_report?: ExtractionReport;
  waste_optimization_report?: unknown;
  model_fix_report?: ModelFixReport | null;
  sheet_size_options?: unknown[];
  rejected_boards?: string[];
  edge_banding?: EdgeBandingSummary;
  /** Overall x, y, z size in mm. Missing on plans made before it was measured. */
  model_size?: [number, number, number] | null;
  /** Only on a whole home: what the plan was made from. */
  home?: { units: { name: string; quantity: number; model_size: [number, number, number] | null; fronts?: UnitFront[] }[] };
  /** Only on a kitchen: its front areas, which its outer size does not give. */
  fronts?: UnitFront[];
}

export interface UnitFront { name: string; width: number; height: number }

export interface ReviewDecisions {
  [boardId: string]: {
    accepted: boolean;
    rename: string;
    reason: string;
  };
}

export interface ProcessConfig {
  sheet_width: number;
  sheet_height: number;
  thickness: number;
  kerf: number;
  sheet_cost: number;
  currency: string;
}

export type AppView = 'upload' | 'review' | 'dashboard';

// ---------------------------------------------------------------------------
// SaaS (accounts + projects + async jobs)
// ---------------------------------------------------------------------------

export interface SaaSUser {
  id: number;
  email: string;
  plan: string;
  email_verified: boolean;
  /** owner and partner see everything; staff see no money. */
  role: 'owner' | TeamRole;
  /** The firm whose work a member shares. Null for an owner. */
  firm: string | null;
}

export type TeamRole = 'partner' | 'staff';

export interface Team {
  members: { id: number; email: string; role: TeamRole }[];
  invites: { id: number; email: string; role: TeamRole; link: string }[];
  limit: number;
  /** False when the server has no mail set up, so the owner must send the link. */
  sends_email: boolean;
}

export interface TeamInviteInfo {
  firm: string;
  email: string;
  role: TeamRole;
  has_account: boolean;
}

/** What staff get of a client job: the work, and no amounts. */
export interface StaffJob {
  id: number;
  name: string;
  client: string;
  phone: string;
  address: string;
  rooms: {
    name: string;
    units: { project_id: number; quantity: number; label: string }[];
    items: { description: string; unit: string; quantity: number }[];
  }[];
}

export interface StaffOrder {
  id: number;
  name: string;
  vendor: string;
  phone: string;
  note: string;
  status: PurchaseOrder['status'];
  state: PurchaseOrder['state'];
  lines: { group: string; item: string; detail: string; unit: string; quantity: number; received: number }[];
}

export interface StaffPurchases {
  need: { key: string; item: string; detail: string; unit: string; quantity: number; ordered: number; left: number }[];
  orders: StaffOrder[];
  vendors: { name: string; phone: string }[];
}

export interface SaaSJob {
  id: number;
  status: 'queued' | 'processing' | 'done' | 'failed';
  error: string | null;
  gated: boolean;
  artifacts: { name: string; path: string }[] | null;
  created_at: string | null;
  finished_at: string | null;
}

export interface SaaSProject {
  id: number;
  name: string;
  original_filename: string;
  created_at: string | null;
  job: SaaSJob | null;
  /** A whole home: its parts come from other projects. */
  is_home?: boolean;
}

export interface HomeUnitInput {
  project_id: number;
  name: string;
  quantity: number;
}

export interface HomeInfo {
  units: (HomeUnitInput & { state: 'ok' | 'changed' | 'not_ready' | 'deleted'; parts: number | null })[];
  up_to_date: boolean;
  /** Sheets the units need one by one. Null when their sheet sizes differ. */
  sheets_apart: number | null;
  sheets_together: number | null;
  notes: string[];
}

export type DesignKind = 'wardrobe' | 'base_cabinet' | 'wall_cabinet' | 'tall_unit' | 'loft' | 'bookshelf' | 'cabinet';

/** What the design screen is filled in with. Sizes in mm. */
export interface DesignInput {
  kind: DesignKind;
  width: number;
  height: number;
  depth: number;
  thickness: number;
  plinth: number;
  shelves: number;
  shutters: number;
  drawers: number;
  /** Uprights inside the unit. Null lets the server add them where shelves would be too long. */
  partitions: number | null;
  /** Each section set by hand. Empty: shelves, drawers and partitions above decide. */
  sections?: DesignSection[];
  cutouts?: DesignCutout[];
}

export interface DesignSection {
  /** Null shares the width that is left. */
  width: number | null;
  drawers: number;
  shelves: number;
  /** Underside of each shelf above the bottom board. Null spaces them evenly. */
  heights: number[] | null;
  /** Height of each hanging rail, measured the same way. */
  rails?: number[];
}

/** One thing a designer would change. `text` is a template filled from `values`. */
export interface DesignAdvice {
  rule: string;
  level: 'fix' | 'consider';
  text: string;
  values: Record<string, number>;
  why: string;
  source: string;
}

export interface WardrobeBrief {
  long: number;
  short: number;
  sarees: number;
  folded: 'none' | 'some' | 'lots';
  drawers: number;
}

export interface WardrobePlan {
  design: DesignInput;
  holds: { long: number; short: number };
  short_of: { long: number; short: number };
  used_rules: PlannerRule[];
}

export type WallName = 'left' | 'back' | 'right';

/** What the kitchen planner asks. Distances along a wall run from its left end as you face it. */
export interface KitchenBrief {
  walls: Partial<Record<WallName, number>>;
  /** Between two facing walls. Ignored when there is a back wall. */
  room_width: number;
  ceiling: number;
  /** Floor to the cook's bent elbow, when it was measured. */
  elbow: number | null;
  sink: number;
  hob: number;
  chimney: number;
  /** 0 when the fridge stands elsewhere. */
  fridge: number;
  dishwasher: boolean;
  tall: number;
  drawer_units: number;
  wall_units: boolean;
  cooks: number;
  sink_at: { wall: WallName; at: number } | null;
  hob_at: { wall: WallName; at: number } | null;
  window: { wall: WallName; at: number; width: number } | null;
}

export interface KitchenUnit {
  name: string;
  role: 'base' | 'corner' | 'sink' | 'hob' | 'wall' | 'wall_corner' | 'tall';
  wall: WallName;
  at: number;
  width: number;
  height: number;
  shutters: number;
  drawers: number;
  shelves: number;
}

/** A planned kitchen. The server made it, and only the cabinets' fronts and shelves are changed here. */
export interface KitchenDesign {
  kind: 'kitchen';
  thickness: number;
  walls: Partial<Record<WallName, number>>;
  counter?: number;
  units: KitchenUnit[];
  brief: KitchenBrief | null;
}

export type Design = DesignInput | KitchenDesign;

export interface PlannerRule { id: string; value: number; unit: string; says: string; why: string; source: string; confirmed: boolean }

export interface KitchenPlan { design: KitchenDesign; used_rules: PlannerRule[] }

/** Seen from above, in mm from the top left corner of the room. Boxes are x, y, width, depth. */
export interface FloorPlanData {
  width: number;
  depth: number;
  walls: { wall: WallName; length: number; box: number[] }[];
  items: { name: string; role: string; width: number; box: number[] }[];
  window: number[] | null;
}

/** A hole or notch, measured from two edges of one board. */
export interface DesignCutout {
  board: string;
  shape: 'rect' | 'round';
  width: number;
  height: number;
  left: number;
  bottom: number;
}

export interface DesignPart {
  name: string;
  length: number;
  width: number;
  thickness: number;
  /** x0, y0, z0, x1, y1, z1: across, front to back, up. */
  box: number[];
  /** Size of the flat face, along the two edges cutouts are measured from. */
  face: [number, number];
  edges: [string, string];
  holes: { shape: 'rect' | 'round'; box: number[] }[];
}

export interface DesignPreview {
  title: string;
  parts: DesignPart[];
  notes: string[];
  /** Names of boards that cannot be cut from one sheet. */
  too_big: string[];
  sections: DesignSection[];
  rails: { length: number; start: [number, number, number] }[];
  /** Null when there is no designer skill for this kind of unit yet. */
  advice: DesignAdvice[] | null;
  /** Only for a kitchen: the counter top and appliances, which are shown but never cut. */
  props?: { what: string; box: number[] }[];
  counter_length?: number;
  floor_plan?: FloorPlanData;
}

export interface SheetSize { w: number; h: number }

export interface SaaSProjectDetail extends SaaSProject {
  /** Set when the unit was made on the design screen, so it can be changed there. */
  design?: Design | null;
  sheet?: SheetSize;
  result?: ProcessResult;
  settings?: { overrides: PartOverrides; quote: QuoteInput | null };
  quote_totals?: QuoteTotals | null;
  /** The client's link, while there is one. */
  share_url?: string | null;
  board_prices?: BoardPrice[];
  home?: HomeInfo;
}

/** Work that is not carpentry: a quantity at a rate. */
export interface JobItem {
  description: string;
  unit: 'sqft' | 'rft' | 'nos' | 'lump';
  quantity: number;
  rate: number;
  /** What it costs the designer, per unit. Null when not known. Never shown to the client. */
  cost: number | null;
}

/** Carpentry: a cutting project, priced from its own saved quote. */
export interface JobUnit {
  project_id: number;
  quantity: number;
  label: string;
}

export interface JobRoom {
  name: string;
  units: JobUnit[];
  items: JobItem[];
}

export interface ClientJobData {
  client: string;
  phone: string;
  address: string;
  note: string;
  rooms: JobRoom[];
  fee: { mode: 'none' | 'percent' | 'fixed' | 'sqft'; value: number; area: number };
  discount: number;
  show_rates: boolean;
  stages: PaymentStage[];
}

/** A share of the total with tax, due when the work reaches it. */
export interface PaymentStage {
  label: string;
  percent: number;
}

/** Money in from the client or out for the job, as the designer recorded it. */
export interface PaymentEntry {
  id: number;
  direction: 'in' | 'out';
  amount: number;
  date: string;
  method: 'upi' | 'bank' | 'cash' | 'cheque' | 'other';
  party: string;
  note: string;
  /** The vendor order it was paid for, if any. */
  purchase_id?: number | null;
}

export interface PurchaseLine {
  group: string;
  item: string;
  detail: string;
  unit: string;
  quantity: number;
  rate: number;
}

export interface PurchaseDraft {
  vendor: string;
  phone: string;
  note: string;
  /** YYYY-MM-DD, or empty. */
  expected: string;
  /** Tax and transport on top of the lines. */
  extra: number;
  lines: PurchaseLine[];
}

export interface PurchaseOrder extends PurchaseDraft {
  id: number;
  name: string;
  status: 'draft' | 'ordered' | 'cancelled';
  /** The status, with deliveries taken into account. */
  state: 'draft' | 'ordered' | 'part' | 'received' | 'cancelled';
  lines: (PurchaseLine & { received: number })[];
  value: number;
  paid: number;
  owed: number;
  overpaid: number;
  message: string;
}

export interface Purchases {
  need: (Omit<PurchaseLine, 'rate'> & { key: string; rate: number | null; unsure: boolean; ordered: number; left: number; over: number })[];
  notes: string[];
  /** Bought for the plan, but the plan no longer asks for it. */
  unmatched: string[];
  /** Newest first. */
  orders: PurchaseOrder[];
  vendors: { name: string; phone: string }[];
}

export interface SiteItem {
  id: number;
  kind: 'task' | 'snag';
  title: string;
  room: string;
  who: string;
  /** YYYY-MM-DD, or empty. */
  due: string;
  done: boolean;
  done_on: string | null;
  /** Whether the client can see it. */
  shared: boolean;
  late: boolean;
}

export interface SitePhoto {
  id: number;
  caption: string;
  room: string;
  day: string;
  /** Whether the client can see it. */
  shared: boolean;
}

export interface SiteView {
  items: SiteItem[];
  photos: SitePhoto[];
  used_mb: number;
  limit_mb: number;
}

export interface JobMoney {
  /** With tax, from the approved version. Null before one is approved. */
  agreed: number | null;
  received: number;
  due: number;
  balance: number | null;
  /** Paid beyond what was agreed. */
  extra: number;
  stages: { label: string; amount: number; reached: boolean; paid: number; state: 'paid' | 'due' | 'part' | 'later' }[];
  entries: PaymentEntry[];
  /** Never shown to the client. */
  profit: {
    spent: number; owed: number; planned_cost: number; in_hand: number; over_plan: number;
    before_tax: number | null; tax: number | null; expected: number | null;
  };
}

export interface PricedLine {
  kind: 'unit' | 'item';
  label: string;
  state: string;
  amount: number | null;
  cost: number | null;
}

export type QuoteVersionStatus = 'sent' | 'changes' | 'approved' | 'expired' | 'replaced' | 'withdrawn';

export interface JobApproval {
  /** Newest first. Each is a fixed copy of the quote. */
  versions: {
    number: number; status: QuoteVersionStatus; grand: number; sent: string;
    by: string | null; message: string | null; decided: string | null;
  }[];
  client_sees: number | null;
  /** Whether the job differs from what the client sees. Null while the job has no complete price. */
  changed: boolean | null;
  approved_number: number | null;
  since_approved: {
    rows: { kind: 'added' | 'changed' | 'removed'; room: string; label: string; was: number; now: number }[];
    was: number; now: number; by: number; also: string[];
  } | null;
}

export interface ClientJob {
  id: number;
  name: string;
  data: ClientJobData;
  priced: {
    rooms: { name: string; lines: PricedLine[]; subtotal: number }[];
    fee: number;
    discount: number;
    /** Before tax. Null while any unit has no price. */
    total: number | null;
    cost: number;
    /** Lines with a price but no known cost. */
    uncosted: number;
    profit: number | null;
    missing: string[];
    warnings: string[];
    empty: boolean;
  };
  approval: JobApproval;
  money: JobMoney;
  share_url: string | null;
}

export interface ClientJobSummary {
  id: number;
  name: string;
  client: string;
  rooms: number;
  total: number | null;
  missing: number;
  /** Where the version the client sees stands. Null before one is sent. */
  status: QuoteVersionStatus | null;
  /** What the client owes now, from the stages reached. */
  due: number;
}

/** The workshop's page for a project. It never shows money. */
export interface WorkshopLink {
  url: string | null;
  note: string;
  /** Goes up when what is cut, taped or fitted changes. Null until a link is made. */
  version: number | null;
  date: string | null;
  /** Whole homes this unit belongs to: their link is the one to send. */
  part_of_homes: string[];
}

/** One kind of board in a plan and what one sheet of it costs. */
export interface BoardPrice {
  /** "default" for the main board, otherwise the thickness, such as "6mm". */
  key: string;
  thickness: number | null;
  /** Sheets to buy; pieces from the offcut shelf are not counted. */
  sheets: number;
  price: number;
  /** false: no price was entered, so the main board's price is assumed. */
  priced: boolean;
}

export interface EdgeBandingSummary {
  total_m: number;
  by_thickness: { thickness: number; metres: number }[];
  banded_parts: number;
}

/** Per-part settings keyed by board id. edge_band is [top, right, bottom, left] in mm. */
export type PartOverrides = Record<string, { edge_band?: number[]; grain_locked?: boolean; label?: string }>;

export interface QuoteInput {
  labour: number;
  hardware: number;
  other: number;
  edge_band_rate: number;
  margin_percent: number;
  customer: string;
  note: string;
  /** cost: costs plus a margin. area: a rate per sq ft of front. Missing on older quotes, which are "cost". */
  pricing?: 'cost' | 'area';
  areas?: FrontArea[];
}

/** One unit's front (height x width of its face), in mm, with the client's rate per sq ft. */
export interface FrontArea {
  name: string;
  width: number;
  height: number;
  rate: number;
}

/** Studio details printed on the client's PDF quote. */
export interface BrandProfile {
  studio_name: string;
  phone: string;
  email: string;
  address: string;
  tax_id: string;
  tax_name: string;
  tax_percent: number;
  validity_days: number;
  terms: string;
  accent: string;
  show_breakdown: boolean;
  has_logo: boolean;
}

export interface QuoteTotals {
  currency: string;
  material: number;
  edge_banding: number;
  edge_banding_m: number;
  labour: number;
  hardware: number;
  other: number;
  subtotal: number;
  margin: number;
  total: number;
  customer: string;
  note: string;
}

export interface LinearPlan {
  bars: { bar_id: number; stock_length: number; is_leftover: boolean; cuts: { label: string; length: number }[]; remaining: number }[];
  new_bar_count: number;
  leftover_bar_count: number;
  total_piece_length: number;
  total_stock_length: number;
  waste_percent: number;
  total_cost: number;
  reusable_leftovers: number[];
}

export interface SaaSApiKey {
  id: number;
  name: string;
  key_prefix: string;
  created_at: string | null;
  last_used_at: string | null;
}

export interface SaaSApiKeyCreated extends SaaSApiKey {
  key: string; // raw key, shown exactly once
}

export interface SaaSOffcut {
  id: number;
  length: number;
  width: number;
  thickness: number;
  material: string;
  area_m2: number;
  status: 'available' | 'reserved' | 'used';
  created_at: string | null;
}

export interface SaaSOffcutList {
  offcuts: SaaSOffcut[];
  count: number;
  total_area_m2: number;
}

/** A change the assistant suggests. It is saved only when the user presses Apply. */
export type AssistantProposal =
  | { type: 'overrides'; title: string; overrides: PartOverrides }
  | { type: 'quote'; title: string; quote: QuoteInput };

export interface AssistantAnswer {
  reply: string;
  proposals: AssistantProposal[];
}

export interface VendorCheckSettings {
  vendor: string;
  sheet_unit: 'sheets' | 'sqft';
  lines: Record<string, { quantity: number; rate: number | null }>;
}

export interface VendorCheckRow {
  key: string;
  group: 'Board' | 'Laminate' | 'Edge tape' | 'Hardware';
  name: string;
  plan: number;
  unit: 'sheets' | 'sqft' | 'm' | 'nos';
  quoted: number | null;
  rate: number | null;
  extra: number;
  extra_cost: number | null;
  /** null: the vendor's number has not been entered. */
  status: 'match' | 'fair' | 'ask' | 'tight' | 'short' | 'unsure' | null;
}

export interface VendorCheck {
  rows: VendorCheckRow[];
  currency: string;
  checked: number;
  questions: number;
  extra_cost: number;
  extra_cost_complete: boolean;
  warnings: string[];
  dropped: number;
  settings: VendorCheckSettings;
  message: string;
}

/** One letter per laminated face: A is the main laminate, B the inner one. A whole home goes on from C. */
export type LaminateChoice = string;

export interface HardwareLine {
  item: string;
  detail: string;
  quantity: number;
}

export interface OrderSettings {
  laminate: Record<string, LaminateChoice>;
  names: Record<string, string>;
  spare: Record<string, number>;
  /** null: use the counts suggested from part names. */
  hardware: HardwareLine[] | null;
}

export interface OrderSheetRow {
  key: string;
  name: string;
  default_name: string;
  size: string;
  planned: number;
  spare: number;
  quantity: number;
  from_offcuts?: number;
}

export interface MaterialOrder {
  boards: OrderSheetRow[];
  laminates: OrderSheetRow[];
  tape: { board_thickness: number; thickness: number; planned_m: number; quantity: number }[];
  hardware: HardwareLine[];
  hardware_is_suggested: boolean;
  suggested_hardware: HardwareLine[];
  warnings: string[];
  settings: OrderSettings;
  text: string;
}
