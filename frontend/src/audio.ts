// Web Audio only. Mix the public terrain near the camera, never private simulation data.
import { flightMix, surveys, type Hum } from "./flights.ts";
import { impactSample, type Impact } from "./impact-audio.ts";
import type { Command, Point, State } from "./types";

type Settings = { effects: number; ambience: number; muted: boolean };
type Cue = "select" | "order" | "refused" | "foundation" | "complete" | "contact" | "finish"
  | "chop" | "mine" | "shot" | "survey" | "return" | "takeoff" | "land"
  | "launch" | "basic" | "pulse";
type Sound = Cue | Impact;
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
export function cues(previous: State | undefined, current: State): Sound[] {
  if (!previous || previous.match !== current.match || current.tick < previous.tick) return [];
  if (previous.result) return [];
  const impacts: Sound[] = [];
  if (!current.paused) {
    // The flash is filtered both at event time and at serialization. The
    // warning alone never proves that an impact occurred in sight. The tick
    // interval is half-open because events are raised before tick++.
    for (const f of current.flashes ?? []) {
      if (f.side < 0 && f.tick >= previous.tick && f.tick < current.tick && current.fog[f.pos] === "2" &&
          ["basic", "pulse", "sun", "fusion"].includes(f.kind)) impacts.push(f.kind as Sound);
    }
    // Historical frames did not have a flash list at all.
    if (!current.flashes) for (const e of previous.effects ?? []) {
      if (e.end > previous.tick && e.end <= current.tick && current.fog[e.pos] === "2") impacts.push(e.kind);
    }
  }
  if (current.result) return [...impacts, "finish"];
  if (current.paused) return [];
  const visible = ([x, y]: Point) => current.fog[y * current.size + x] === "2";
  const recent = new Set<Cue>();
  const last = previous.events.at(-1)?.id ?? 0;
  for (const event of current.events) {
    if (event.cue && event.id > last && event.pos && visible(event.pos)) recent.add(event.cue);
  }
  // The backend already hides other teams' trips and strips private origins
  // from warnings. No synthetic source is reconstructed from an alert.
  for (const [i, team] of (current.teams ?? []).entries()) {
    const old = previous.teams?.[i];
    if (!old || !team) continue;
    const before = surveys(old), after = surveys(team);
    if (after.some(d => !before.some(p => p.origin===d.origin && p.start===d.start))) recent.add("survey");
    if (before.some(d => !after.some(p => p.origin===d.origin && p.start===d.start))) recent.add("return");
    if (team.flight && !old.flight) recent.add("takeoff");
    if (old.flight && !team.flight) recent.add("land");
  }
  for (const e of current.effects ?? []) {
    if (e.origin == null || e.start == null || e.start < previous.tick) continue;
    if (!previous.effects?.some(p=>p.origin===e.origin && p.start===e.start)) recent.add("launch");
  }
  const old = new Map(previous.entities.filter(e => e.side !== -1).map(e => [e.id, e]));
  for (const e of current.entities) {
    if (e.side === -1) continue;
    const before = old.get(e.id);
    if (e.hit && !before?.hit && visible(e.pos) && visible(e.hit) && e.kind!=="medic") {
      recent.add(e.kind==="shooter" ? "shot" : "contact");
    }
    if (e.kind==="worker" && before && !before.cargo && e.cargo && visible(e.pos)) {
      if (e.cargo.kind==="wood") recent.add("chop");
      else if (e.cargo.kind!=="oil") recent.add("mine");
    }
  }
  return [...recent, ...impacts];
}

const cooldown: Record<Cue, number> = {
  select: 0.1, order: 0.12, refused: 0.22, foundation: 0.35,
  complete: 0.32, contact: 0.28, finish: 1.5,
  chop:.39, mine:.43, shot:.28, survey:.32, return:.25, takeoff:.36, land:.35,
  launch:.4, basic:.36, pulse:.4,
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
  chop: [[265,95,0,.115,"triangle"], [472,152,.026,.097,"sine"]],
  mine: [[1730,1430,0,.16,"sine"], [2640,2090,.01,.115,"sine"], [225,135,0,.09,"triangle"]],
  shot: [[630,97,0,.064,"sawtooth"], [186,58,.028,.14,"triangle"]],
  survey: [[290,862,0,.34,"triangle"], [1170,1450,.20,.13,"sine"]],
  return: [[1280,1280,0,.13,"sine"], [855,855,.135,.21,"sine"]],
  takeoff: [[71,191,0,.62,"triangle"], [106,240,.12,.58,"sine"]],
  land: [[193,57,0,.48,"triangle"], [119,47,.36,.19,"triangle"]],
  launch: [[92,530,0,.57,"triangle"], [169,900,.095,.34,"sine"]],
  basic: [[164,43,0,.6,"triangle"], [78,35,.055,.46,"sine"]],
  pulse: [[1070,352,0,.52,"sine"], [630,1440,.18,.40,"sine"]],
  finish: [[294, 294, 0, .34, "triangle"], [440, 440, .16, .34, "sine"],
    [587, 587, .32, .53, "sine"], [740, 740, .42, .66, "sine"]],
};

// A shoreline counts once irrespective of how many cells describe it.
// Unexplored water and all non-visible trees remain silent.
export function ambienceAt(state: Pick<State, "size" | "river" | "lakes" | "entities" | "fog" | "biomes"> & { sea?: number[]; forest?: number[] },
                            [x, y]: Point, scale: number) {
  const falloff = (d: number) => {
    const t = Math.max(0, 1 - d / 16);
    return t * t * (3 - 2 * t);
  };
  const zoom = Math.min(1, 12 / (scale + 8));
  let distance = 16 ** 2, forest = 0;
  // Terrain coordinates are sorted. Restrict a large sea to the rows close enough to hear.
  const lo = Math.max(0, Math.floor(y - 16)) * state.size;
  const hi = (Math.ceil(y + 16) + 1) * state.size;
  for (const cells of [state.river, state.lakes, state.sea ?? [], state.forest ?? []]) {
    let a = 0, b = cells.length;
    while (a < b) {
      const m = (a + b) >>> 1;
      if (cells[m] < lo) a = m + 1; else b = m;
    }
    for (let i = a; i < cells.length && cells[i] < hi; i++) {
      const p = cells[i];
      if (state.fog[p] === "0") continue;
      const dx = p % state.size - x, dy = Math.floor(p / state.size) - y;
      if (cells === state.forest) {
        if (state.fog[p] === "2") forest += falloff(Math.hypot(dx,dy));
        if (forest >= 5) break;
      } else distance = Math.min(distance, dx * dx + dy * dy);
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

// Attack transients: local filtered noise mixed with the tonal body above.
const accents: Partial<Record<Cue,[number,number,number]>> = {
  chop:[730,.085,.38], mine:[2600,.066,.19], shot:[3700,.17,.42],
  contact:[1580,.105,.23], launch:[680,.58,.41], basic:[640,.54,.50],
  pulse:[3410,.25,.13], land:[260,.22,.21],
};

class Mixer {
  settings = preferences();
  private context?: AudioContext;
  private fx?: GainNode;
  private background?: GainNode;
  private layers: Partial<Record<Layer, GainNode>> = {};
  private mix = { wind: .6, water: 0, trees: 0, desert: 0 };
  private engines: Partial<Record<Hum,GainNode>> = {};
  private noise?: AudioBuffer;
  private impactBuffers = new Map<Impact, AudioBuffer>();
  private impactVoices = new Set<AudioBufferSourceNode>();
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
        this.airSound(ctx, this.fx);
        this.levels();
      }
      if (this.context.state === "suspended") void this.context.resume().catch(() => {});
    } catch {
      // WebGL-capable browsers without a sound device must still be playable.
    }
  }

  private airSound(ctx: AudioContext, fx: GainNode) {
    // At most three loops, irrespective of how many flights a spectator sees.
    const samples = ctx.sampleRate * 2;
    this.noise = ctx.createBuffer(1, samples, ctx.sampleRate);
    const noise = this.noise.getChannelData(0);
    let seed = 92;
    for (let i=0; i<samples; i++) {
      seed = (Math.imul(seed,1664525) + 1013904223) >>> 0;
      noise[i] = seed / 2147483648 - 1;
    }
    for (const kind of ["drone", "rotor", "sweep"] as const) {
      const src=ctx.createBufferSource(), gain=ctx.createGain(), filter=ctx.createBiquadFilter();
      src.buffer=ctx.createBuffer(1,samples,ctx.sampleRate);
      const data=src.buffer.getChannelData(0);
      for(let i=0; i<samples; i++) {
        const t=2*Math.PI*i/ctx.sampleRate;
        data[i]=kind==="drone" ? .039*Math.sin(248*t+1.6*Math.sin(4*t))*(.8+.2*Math.sin(28*t))
          : kind==="rotor" ? (.20*noise[i]+.063*Math.sin(79*t))*(.30+.7*Math.cos(t*4)**6)
          : (.097*noise[i]+.016*Math.sin(675*t+6*Math.cos(2*t)))*(.74+.26*Math.cos(t*3));
      }
      filter.type="lowpass";
      filter.frequency.value=kind==="rotor"?600:1350;
      src.loop=true;
      this.engines[kind]=gain;
      gain.gain.value=0;
      src.connect(filter).connect(gain).connect(fx);
      src.start();
    }
  }

  private silenceAir() {
    if (!this.context) return;
    for(const node of Object.values(this.engines)) node.gain.setTargetAtTime(0,this.context.currentTime,.018);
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
    if (this.context) {
      const air=flightMix(state,center,scale);
      for(const kind of ["drone","rotor","sweep"] as const)
        this.engines[kind]?.gain.setTargetAtTime(air[kind],this.context.currentTime,.07);
    }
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

  private stopImpacts() {
    for (const source of this.impactVoices) source.stop();
    this.impactVoices.clear();
  }

  private play(cue: Sound) {
    const ctx = this.context, fx = this.fx;
    if (!ctx || !fx || ctx.state !== "running" || this.settings.muted || !this.settings.effects) return;
    if (cue === "sun" || cue === "fusion") {
      let buffer = this.impactBuffers.get(cue);
      if (!buffer) {
        const sample = impactSample(cue, ctx.sampleRate);
        buffer = ctx.createBuffer(1, sample.length, ctx.sampleRate);
        buffer.getChannelData(0).set(sample);
        this.impactBuffers.set(cue, buffer);
      }
      // One source per event, independent of the contact/chop voice limit.
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      const gain = ctx.createGain();
      gain.gain.value = .78 / (1 + this.impactVoices.size);
      this.impactVoices.add(source);
      source.onended = () => {
        source.disconnect(); gain.disconnect(); this.impactVoices.delete(source);
      };
      source.connect(gain).connect(fx);
      source.start();
      return;
    }
    const now = ctx.currentTime;
    if (now - (this.last.get(cue) ?? -Infinity) < cooldown[cue]) return;
    if (this.voices >= 7 && cue !== "finish") return;
    this.last.set(cue, now);
    const accent = accents[cue];
    if (accent && this.noise) {
      const [frequency, duration, level] = accent;
      const src=ctx.createBufferSource(), filter=ctx.createBiquadFilter(), env=ctx.createGain();
      src.buffer=this.noise;
      filter.type="lowpass";
      filter.frequency.value=frequency;
      env.gain.setValueAtTime(0,now);
      env.gain.linearRampToValueAtTime(level,now+.004);
      env.gain.exponentialRampToValueAtTime(.0001,now+duration);
      src.connect(filter).connect(env).connect(fx);
      this.voices++;
      src.onended=()=>{ src.disconnect(); filter.disconnect(); env.disconnect(); this.voices--; };
      src.start(now);
      src.stop(now+duration);
    }
    for (const [from, to, delay, duration, waveform] of notes[cue]) {
      if(this.voices>=8 && cue!=="finish") break;
      const t = now + delay, osc = ctx.createOscillator(), envelope = ctx.createGain();
      osc.type = waveform;
      osc.frequency.setValueAtTime(from, t);
      osc.frequency.exponentialRampToValueAtTime(to, t + duration);
      envelope.gain.setValueAtTime(0, t);
      envelope.gain.linearRampToValueAtTime(["contact","chop","mine","shot"].includes(cue) ? .057 : .105, t + .008);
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
    if (state.paused || this.previous?.match !== state.match || state.tick < this.previous.tick)
      this.stopImpacts();
    const playing = !state.paused && !state.result;
    if (this.playing !== playing) {
      this.playing = playing;
      if(!playing)this.silenceAir();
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
    this.silenceAir();
    this.stopImpacts();
    this.previous = undefined;
    this.last.clear();
    this.levels();
  }
}

export const audio = new Mixer();
