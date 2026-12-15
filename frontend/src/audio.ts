// Local Web Audio only. No positional audio, private simulation data or fetched samples.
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

class Mixer {
  settings = preferences();
  private context?: AudioContext;
  private fx?: GainNode;
  private background?: GainNode;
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
        this.wind(ctx, this.background);
        this.levels();
      }
      if (this.context.state === "suspended") void this.context.resume().catch(() => {});
    } catch {
      // WebGL-capable browsers without a sound device must still be playable.
    }
  }

  private wind(ctx: AudioContext, bus: GainNode) {
    const source = ctx.createBufferSource();
    const length = ctx.sampleRate * 9;
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    // Seeded, filtered noise with a slow swell and a smooth loop boundary.
    let seed = 431;
    for (let i = 0; i < length; i++) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const swell = .65 - .28 * Math.cos(2 * Math.PI * i / length);
      data[i] = (seed / 2147483648 - 1) * swell;
    }
    source.buffer = buffer;
    source.loop = true;
    const filter = ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.value = 490;
    source.connect(filter).connect(bus);
    source.start();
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
