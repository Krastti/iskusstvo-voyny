// Read-only board animation. No gameplay ever depends on a frame rate or pixel.
import type { Charge, Point, State, Team, Trip } from "./types";

export const surveys = (team?: Team | null): Trip[] =>
  team?.drones ?? (team?.drone ? [team.drone] : []);

export type AirKind = "drone" | "transport" | Charge;
export interface AirFrame {
  kind: AirKind;
  side: number;
  pos: Point;
  height: number;
  phase: number;
}

const clamp = (x: number) => Math.min(1, Math.max(0, x));
const ease = (x: number) => clamp(x) ** 2 * (3 - 2 * clamp(x));

/** One shared clock and public projection for both the models and the audio. */
export function airframes(s: State, tick = s.tick): AirFrame[] {
  const frames: AirFrame[] = [];
  if (s.result) return frames;
  const phase = (trip: Trip) => clamp((tick - trip.start) / Math.max(1, trip.end - trip.start));
  const between = (from: number, to: number, f: number): Point => [
    from % s.size * (1-f) + to % s.size * f,
    Math.floor(from / s.size) * (1-f) + Math.floor(to / s.size) * f,
  ];
  for (const [side, team] of (s.teams ?? []).entries()) {
    for (const t of surveys(team)) {
      const f = phase(t), mid = Math.min(f, 1-f);
      frames.push({kind:"drone", side, phase:f,
        pos:between(t.origin, t.pos, ease((mid - .025) / .16)),
        height:.74 + 1.65 * ease(mid/.10) + .08 * Math.sin(42*f)});
    }
    if (team?.flight) {
      const t = team.flight, f = phase(t);
      const travel = ease((f - .09) / .8);
      const fraction = t.returning ? (t.turn ?? 1) * (1-travel) : travel;
      const lift = t.returning && (t.turn ?? 1) < 1 ? 1 : ease(f / .18);
      frames.push({kind:"transport", side, phase:f,
        pos:between(t.origin, t.pos, fraction),
        height:.52 + 2.25 * lift * ease((1-f)/.18)});
    }
  }
  for (const e of s.effects ?? []) {
    // An alert seen through the fog contains no private origin. Do not invent it.
    if (e.origin == null || e.start == null) continue;
    const f = phase({origin:e.origin, pos:e.pos, start:e.start, end:e.end});
    frames.push({kind:e.kind, side:-1, phase:f, pos:between(e.origin,e.pos, ease((f-.10)/.90)),
      height:.44 + .65*(1-f) + 4.25*Math.sin(f*Math.PI)});
  }
  return frames;
}

export type Hum = "drone" | "rotor" | "sweep";

export function flightMix(s: State, center: Point, scale: number) {
  const mix = {drone:0, rotor:0, sweep:0};
  if (s.paused || s.result) return mix;
  for (const {kind, pos} of airframes(s)) {
    const layer: Hum = kind === "drone" ? "drone" : kind === "transport" ? "rotor" : "sweep";
    const distance = Math.hypot(pos[0] - center[0], pos[1] - center[1]);
    const level = ease(1-distance/18) * Math.min(1, 13/(scale+5));
    mix[layer] = Math.max(mix[layer], level);
  }
  return mix;
}
