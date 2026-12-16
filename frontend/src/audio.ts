// Web Audio only. Mix the public terrain near the camera, never private simulation data.
import type { Command, Point, State } from "./types";

type Settings = { effects: number; ambience: number; muted: boolean };
type Cue = "select" | "order" | "refused" | "foundation" | "complete" | "contact" | "finish";
const key = "rts.audio.v1";
const clamp = (n: unknown, fallback: number) =>
  typeof n === "number" && Number.isFinite(n) ? Math.min(100, Math.max(0, n)) : fallback;

function preferences(): Settings {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? "{}");
    const previous = clamp(Number(localStorage.getItem("rts.volume") ?? 35), 35);
    return {
      effects: clamp(saved.effects, previous),
      ambience: clamp(saved.ambience, 22),
      muted: typeof saved.muted === "boolean" ? saved.muted : previous === 0,
    };
  } catch {
    return { effects: 35, ambience: 22, muted: false };
  }
}

// A frame may contain all 200 units. Reduce them to at most one contact sound;
// even the redacted "hit" animation must still have two currently visible endpoints.
export function cues(previous: State | undefined, current: State): Cue[] {
  if (!previous || previous.match !== current.match || current.tick < previous.tick) return [];
  if (current.result) return previous.result ? [] : ["finish"];
  if (current.paused || previous.result || current.tick === previous.tick) return [];
  const visible = ([x, y]: Point) => current.fog[y * current.size + x] === "2";
  const recent = new Set<Cue>();
  const last = previous.events.at(-1)?.id ?? 0;
  for (const event of current.events) {
    if (event.cue && event.id > last && event.pos && visible(event.pos)) recent.add(event.cue);
  }
  const oldHits = new Set(previous.entities.filter(e => e.hit).map(e => e.id));
  for (const e of current.entities) {
    if (e.hit && !oldHits.has(e.id) && visible(e.pos) && visible(e.hit)) {
      recent.add("contact");
      break;
    }
  }
  return [...recent];
}

const cooldown: Record<Cue, number> = {
  select: 0.1, order: 0.12, refused: 0.22, foundation: 0.35,
  complete: 0.32, contact: 0.28, finish: 1.5,
};
// Frequency (start → end), relative start and duration (seconds), timbre.
type Note = [number, number, number, number, OscillatorType];
const notes: Record<Cue, Note[]> = {
  select: [[740, 880, 0, .075, "sine"]],
  order: [[470, 560, 0, .09, "sine"], [705, 720, .055, .09, "sine"]],
  refused: [[230, 160, 0, .115, "triangle"], [173, 120, .09, .12, "triangle"]],
  foundation: [[155, 95, 0, .11, "triangle"], [310, 230, .115, .12, "triangle"]],
  complete: [[523, 523, 0, .17, "sine"], [659, 659, .09, .17, "sine"], [784, 784, .18, .27, "sine"]],
  contact: [[175, 54, 0, .13, "triangle"], [830, 360, .015, .048, "sine"]],
  finish: [[294, 294, 0, .34, "triangle"], [440, 440, .16, .34, "sine"],
    [587, 587, .32, .53, "sine"], [740, 740, .42, .66, "sine"]],
};

// A shoreline counts once irrespective of how many cells describe it.
// Unexplored water and all non-visible trees remain silent.
export function ambienceAt(state: Pick<State, "size" | "river" | "lakes" | "entities" | "fog" | "biomes">,
                            [x, y]: Point, scale: number) {
  const falloff = (d: number) => {
    const t = Math.max(0, 1 - d / 16);
    return t * t * (3 - 2 * t);
  };
  const zoom = Math.min(1, 12 / (scale + 8));
  let distance = 16 ** 2, forest = 0;
  for (const cells of [state.river, state.lakes]) {
    for (const p of cells) {
      if (state.fog[p] === "0") continue;
      const dx = p % state.size - x, dy = Math.floor(p / state.size) - y;
      distance = Math.min(distance, dx * dx + dy * dy);
    }
  }
  for (const e of state.entities) {
    if (e.kind !== "wood" || !e.hp || state.fog[e.pos[1] * state.size + e.pos[0]] !== "2") continue;
    if (state.biomes?.[e.pos[1] * state.size + e.pos[0]] === "s") continue;
    forest += falloff(Math.hypot(e.pos[0] - x, e.pos[1] - y));
  }
  const water = falloff(Math.sqrt(distance)) * zoom;
  const trees = Math.min(1, forest / 5) * zoom;
  // Sample explored terrain, not units or deposits. Feather across a twelve-cell strip.
  let sand = 0;
  if (state.biomes) {
    for (let dy = -6; dy <= 6; dy += 2) for (let dx = -6; dx <= 6; dx += 2) {
      const col = Math.round(x + dx), row = Math.round(y + dy);
      if (col < 0 || col >= state.size || row < 0 || row >= state.size) continue;
      const p = row * state.size + col;
      if (state.biomes[p] === "s" && state.fog[p] !== "0") sand++;
    }
  }
  const desert = sand / 49 * zoom * (1 - .5 * water);
  return { water, trees, desert, wind: .6 - .35 * Math.max(water, trees) };
}

type Layer = "wind" | "trees" | "water" | "desert";

class Mixer {
  settings = preferences();
  private context?: AudioContext;
  private fx?: GainNode;
  private background?: GainNode;
  private layers: Partial<Record<Layer, GainNode>> = {};
  private mix = { wind: .6, water: 0, trees: 0, desert: 0 };
  private previous?: State;
  private last = new Map<Cue, number>();
  private voices = 0;
  private playing = false;

  unlock() {
    try {
      if (!this.context) {
        const ctx = new AudioContext();
        this.context = ctx;
        this.fx = ctx.createGain();
        this.background = ctx.createGain();
        this.background.gain.value = this.fx.gain.value = 0;
        this.fx.connect(ctx.destination);
        this.background.connect(ctx.destination);
        this.ambience(ctx, this.background, "wind", 490, 431, 9);
        this.ambience(ctx, this.background, "trees", 2400, 7349, 13);
        this.ambience(ctx, this.background, "water", 1380, 527, 11);
        this.ambience(ctx, this.background, "desert", 880, 2731, 17);
        this.levels();
      }
      if (this.context.state === "suspended") void this.context.resume().catch(() => {});
    } catch {
      // WebGL-capable browsers without a sound device must still be playable.
    }
  }

  private ambience(ctx: AudioContext, bus: GainNode, kind: Layer, frequency: number,
                   seed: number, seconds: number) {
    // One looping voice per biome, never one per object. Shape each locally
    // generated layer differently: gusts, leaves and an irregular bubbling flow.
    const source = ctx.createBufferSource(), gain = ctx.createGain();
    const length = ctx.sampleRate * seconds;
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    const random = () => {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      return seed / 4294967296;
    };
    for (let i = 0; i < length; i++) {
      const t = 2 * Math.PI * i / length;
      const swell = .65 - .28 * Math.cos(t);
      const volume = kind === "wind" ? swell :
        kind === "desert" ? .2 + .6 * Math.sin(2*t + .4*Math.cos(5*t)) ** 6 :
        kind === "trees" ? (.29 + .15 * Math.sin(17*t) + .09 * Math.cos(7*t)) * swell :
        .46 + .08 * Math.cos(t*7) + .05 * Math.sin(t*23);
      data[i] = (2 * random() - 1) * volume;
    }
    if (kind === "water") {
      for (let i = 0; i < seconds * 14; i++) {
        const first = Math.floor(random() * length), tone = 330 + 880 * random();
        for (let j = 0; j < ctx.sampleRate * .09; j++) {
          const t = j / ctx.sampleRate;
          data[(first + j) % length] += .11 * Math.sin(t * tone * (6 + t * 9)) * Math.exp(-54*t);
        }
      }
    }
    if (kind === "trees") {
      // Short high glissandi above the rustle leave long quiet gaps.
      for (const first of [2.4, 2.64, 9.1]) {
        for (let j = 0; j < ctx.sampleRate * .16; j++) {
          const t = j / ctx.sampleRate;
          data[Math.floor(first * ctx.sampleRate) + j] +=
            .048 * Math.sin(2*Math.PI*t*(1750+2300*t)) * Math.sin(Math.PI*t/.16) ** 2;
        }
      }
    }
    source.buffer = buffer;
    source.loop = true;
    const filter = ctx.createBiquadFilter();
    filter.type = kind === "trees" || kind === "desert" ? "bandpass" : "lowpass";
    filter.frequency.value = frequency;
    gain.gain.value = this.mix[kind];
    this.layers[kind] = gain;
    source.connect(filter).connect(gain).connect(bus);
    source.start();
  }

  listen(state: State, center: Point, scale: number) {
    const mix = ambienceAt(state, center, scale);
    for (const kind of ["water", "trees", "wind", "desert"] as const) {
      if (Math.abs(mix[kind] - this.mix[kind]) < .001 && mix[kind] !== 0) continue;
      if (mix[kind] === this.mix[kind]) continue;
      this.mix[kind] = mix[kind];
      if (this.context) this.layers[kind]?.gain.setTargetAtTime(mix[kind], this.context.currentTime, .19);
    }
  }

  set(patch: Partial<Settings>) {
    const s = this.settings;
    s.effects = clamp(patch.effects, s.effects);
    s.ambience = clamp(patch.ambience, s.ambience);
    if (typeof patch.muted === "boolean") s.muted = patch.muted;
    try {
      localStorage.setItem(key, JSON.stringify(s));
    } catch {
      // Private mode / storage quota: the active session still obeys the controls.
    }
    this.levels();
  }

  private levels() {
    const context = this.context;
    if (!context) return;
    const { effects, ambience, muted } = this.settings;
    this.fx?.gain.setTargetAtTime(muted ? 0 : effects / 100, context.currentTime, .012);
    const level = !this.playing || muted ? 0 : ambience / 180;
    this.background?.gain.setTargetAtTime(level, context.currentTime, .055);
  }

  private play(cue: Cue) {
    const ctx = this.context, fx = this.fx;
    if (!ctx || !fx || ctx.state !== "running" || this.settings.muted || !this.settings.effects) return;
    const now = ctx.currentTime;
    if (now - (this.last.get(cue) ?? -Infinity) < cooldown[cue]) return;
    if (this.voices >= 7 && cue !== "finish") return;
    this.last.set(cue, now);
    for (const [from, to, delay, duration, waveform] of notes[cue]) {
      const t = now + delay, osc = ctx.createOscillator(), envelope = ctx.createGain();
      osc.type = waveform;
      osc.frequency.setValueAtTime(from, t);
      osc.frequency.exponentialRampToValueAtTime(to, t + duration);
      envelope.gain.setValueAtTime(0, t);
      envelope.gain.linearRampToValueAtTime(cue === "contact" ? .065 : .105, t + .008);
      envelope.gain.exponentialRampToValueAtTime(.0001, t + duration);
      osc.connect(envelope).connect(fx);
      this.voices++;
      osc.onended = () => { osc.disconnect(); envelope.disconnect(); this.voices--; };
      osc.start(t);
      osc.stop(t + duration + .005);
    }
  }

  select() { this.play("select"); }

  command(ok: boolean, command: Command) {
    this.play(!ok ? "refused" : command.action === "build" ? "foundation" : "order");
  }

  update(state: State) {
    const playing = !state.paused && !state.result;
    if (this.playing !== playing) {
      this.playing = playing;
      this.levels();
    }
    for (const cue of cues(this.previous, state)) {
      // Manual foundation already sounded on server acknowledgement.
      if (cue !== "foundation" || state.options.mode === "watch" || state.eliminated.includes(0)) {
        this.play(cue);
      }
    }
    this.previous = state;
  }

  leave() {
    this.playing = false;
    this.previous = undefined;
    this.last.clear();
    this.levels();
  }
}

export const audio = new Mixer();
