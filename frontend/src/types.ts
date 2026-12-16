// Wire protocol for /api/ws. Coordinates are integer cell centres, north = y↓0.
export type Point = [number, number];
export type Resource = "ore" | "crystal" | "wood" | "gold" | "oil";
export type Unit = "worker" | "scout" | "guard" | "runner" | "medic" | "heavy" | "shooter" | "warden" | "specter";
export type Building = "hq" | "depot" | "house" | "factory" | "lab" | "academy" | "well" | "airfield" | "station" | "silo" | "yard" | "barracks" | "tower" | "port" | "platform" | "mine" | "goldmine" | "crystalmine" | "sawmill";
export type Upgrade = "fortify" | "tools" | "armor" | "power" | "carts" | "carpentry" | "drilling" | "standard" | "disrupt" | "nova" | "reach1" | "reach2" | "gemcraft" | "goldcraft" | "charter" | "coordination" | "mining" | "goldshafts" | "gemshafts" | "sawing" | "district1" | "district2" | "synthesis";
export type Charge = "basic" | "pulse" | "sun" | "fusion";
export type Product = Unit | Building | Upgrade | Charge | "ship" | "archive";
export type Kind = Unit | Building | Resource;
export type MapName = "valley" | "islands" | "ridge" | "frontier";
export type Profile = "spark" | "bastion" | "kite" | "forge" | "reactor" | "cedar" | "granite" | "amber" | "echo" | "swift";
export type Layout = "duel" | "ffa" | "teams" | "eight" | "pairs";
export type Difficulty = "easy" | "normal" | "hard";
export type Order =
  | "move"
  | "advance"
  | "stop"
  | "hold"
  | "patrol"
  | "interact"
  | "build"
  | "train"
  | "research"
  | "cancel"
  | "rally"
  | "trade"
  | "exchange"
  | "hire"
  | "drone"
  | "transport"
  | "sail"
  | "recall"
  | "prepare"
  | "activate"
  | "support";
export interface Options {
  map: MapName;
  seed?: number; // 0..2147483647; hidden from LAN guests until the result
  mode: "play" | "watch";
  opponent: Profile; // side 1, east; side 0 is human or the opposite AI
  difficulty: Difficulty;
  layout?: Layout;
  profiles?: Profile[];
  scenario?: number; // optional A.1 to A.6 (watch only)
  events_enabled?: boolean;
  hz?: number; // optional 10..20, defaults to 10
}
export interface Command {
  action: Order;
  ids: number[];
  at?: Point; // move, advance, patrol, rally, build
  target?: number; // interact: node, damaged/incomplete ally building, enemy
  product?: Product | Resource; // production and exchanges
  append?: boolean;
  index?: number; // cancel: queue index (default last) or unfinished building
}
export type Request =
  | { type: "start"; options: Options }
  | { type: "load"; slot: string }
  | { type: "save"; name: string }
  | { type: "pause"; paused: boolean }
  | { type: "speed"; speed: number }
  | { type: "command"; command: Command }
  | { type: "resume"; match: string }
  | { type: "list" | "leave" | "surrender" | "end" };
// Attach id: string (e.g. crypto.randomUUID) to each request.
// After ready, send list for menu or resume after reconnection / refresh.
// leave autosaves then returns to menu. resume and load return a paused match.
export interface Price {
  label: string;
  ore: number;
  crystal: number;
  wood: number;
  gold: number;
  oil: number;
  seconds: number;
  hp: number;
  pop: number;
  description: string;
  reach?: number;
  sight?: number;
}
export interface Rules {
  campaign: {
    requires: Partial<Record<Product, Upgrade>>;
    support: {unlock:number; radius:number; points:number; cooldown:number};
    upkeep: Partial<Record<Product, number>>;
    period: number;
    unpaid: number;
    income: [number, number, number];
  };
  products: Record<Product, Price>;
  industryProducts?: Record<Product, Price>;
  mine: {period:number; yieldPerWorker:number; outputs:Partial<Record<Kind, [Resource, number]>>};
  modernProducts?: Record<Product, Price>;
  yardRequired?: Product[];
  shipping?: {pickup: number; seats: number};
  supply: Record<Building, number>;
  maxQueue: number;
  maxPop: number;
  barter: Record<"wood" | "gold", [number, Resource, number]>;
  market: { hire: number; legacyHire?: number; radius: number; capture: number; wait: number; offers: Partial<Record<Resource, [number, number]>> };
  air: { droneCost: number; flightCost: number; seats: number; pickup: number; reveal: number; survey: number; travel: number; rest: number };
  tech: Partial<Record<Upgrade, Upgrade | null>>;
  charges: Record<Charge, Upgrade>;
  areas: Record<Charge, {radius: number; warning: number; points: number; pause: number}>;
  refund: number; // 0..1, buildings; queued products refunded in full
}
export interface Entity {
  id: number;
  kind: Kind;
  side: number; // -1 neutral, 0..7 playable sides
  pos: Point;
  hp: number; // remaining stock for nodes
  maxHp: number;
  progress: number; // 0..1, 1 if complete
  order: string; // Russian, "Свободен" if idle
  queue: { product: Product; progress: number }[];
  offline?: number;
  charge?: Charge;
  annex?: boolean;
  mineId?: number; // Only the assigned worker's owner and observers receive the link.
  mineTicks?: number;
  shipReady?: boolean;
  available?: number;
  hitTick?: number;
  rally?: Point;
  destination?: Point;
  hit?: Point; // brief contact animation toward a visible target
  cargo?: { kind: Resource; amount: number };
  waiting?: number; // appended orders
}
export interface Trip {
  origin: number;
  pos: number;
  start: number;
  end: number;
}
export interface Team {
  campaign: boolean;
  industry: boolean;
  buildRadius: number;
  marks: {pos:number; end:number; radius:number}[];
  sunPrice: Price;
  fusionPrice: Price;
  canSelfStudy: boolean;
  labJob: { product: "warden" | "specter" | "synthesis"; end: number } | null;
  sunReserved: boolean;
  sunUses: number;
  upkeep: number;
  upkeepDue: number;
  unpaid: boolean;
  radius: number;
  heliRadius?: number;
  reserved?: number;
  ship?: {port?: number; returning?: boolean; origin: number; dest: number; start: number; end: number; path: number[]; passengers: {id:number; kind:Unit}[]} | null;
  drone: Trip | null;
  drones?: Trip[];
  flight: (Trip & { returning: boolean; turn?: number; passengers: {id:number; kind:Unit}[] }) | null;
  airReady: { drone: number; transport: number };
  name: string;
  ore: number;
  crystal: number;
  wood: number;
  gold: number;
  oil: number;
  income: [number, number, number, number, number]; // ore, crystal, wood, gold, oil per last 60s
  pop: number; // including queued units
  cap: number;
  idle: number[];
  upgrades: Upgrade[];
  goal: string;
  reason: string;
  stats: {
    ore: number;
    crystal: number;
    wood: number;
    gold: number;
    oil: number;
    produced: number;
    lost: number;
    buildings: number;
    score: number;
  };
}
export interface Notice {
  id: number;
  tick: number;
  text: string;
  commander?: number;
  cue?: "foundation" | "complete";
  pos?: Point;
}
export interface Post {
  pos: number; radius: number; visible: boolean; ours: boolean;
  owner?: number | null; claim?: number | null; held?: number;
  room?: boolean; contested?: boolean; staffed?: boolean; ready?: number; hireReady?: number;
}
export interface State {
  lan?: { side: number; players: Record<number, string>; offline: number[]; sameTerrain?: boolean };
  delta?: boolean; removed?: number[];
  type: "state";
  match: string;
  options: Options;
  hz: number;
  tick: number;
  limit: number; // ticks
  paused: boolean;
  speed: number;
  size: number;
  homes: Point[]; // [-1,-1] for unseen starts; never use starts to infer control.
  remembered: {pos: number; side: number}[];
  flashes: {kind:"melee" | "ranged" | "heal" | "support" | "fall" | Charge; pos:number; from?:number; side:number; tick:number}[];
  alliances: number[];
  eliminated: number[];
  generator: number;
  geography: "" | "valley" | "divide" | "delta" | "archipelago" | "lakes";
  transposed: boolean;
  terrainRevision: number;
  worldEvent: null | {
    kind: "ford" | "flood"; phase: "warning" | "active";
    pos: number; tiles: number[]; tick: number; end: number;
  };
  attempt?: number; // also private in an unfinished LAN match
  biomes: string;
  forest?: number[];
  wildlife?: {id:number; kind:"hen" | "pig" | "wolf" | "bear"; pos:number}[];
  post: Post | null;
  posts: Post[];
  laboratory: Post | null;
  passes: number[];
  sea?: number[];
  otherShips?: number[];
  heart?: number[];
  effects: {kind: Charge; origin?: number; start?: number; pos: number; end: number; radius: number}[];
  river: number[];
  lakes: number[];
  bridges: number[];
  crossings: number[];
  truceUntil: number; // ticks, zero in restored classic games and test positions
  regrowSeconds: number;
  walls: number[]; // blocked terrain indices y * size + x; all entities occupy one cell
  fog: string; // '0' unknown, '1' explored, '2' visible
  entities: Entity[];
  teams: (Team | null)[]; // hide other sides during active play
  events: Notice[];
  result: { winner: number; reason: string } | null; // alliance id, -1 draw, -2 FFA surrender
}
export interface Save {
  slot: string;
  name: string;
  updated: string; // UTC ISO
  seconds: number;
  options: Options;
  result: State["result"];
}
export type Response =
  | { type: "ready"; rules: Rules; lan?: { host: boolean; occupied: boolean } }
  | { type: "ack"; id: string; ok: boolean; message: string }
  | { type: "saves"; saves: Save[] }
  | State;
