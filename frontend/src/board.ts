import type { Building, Entity, Point, State, Team } from "./types";

export const works = ["mine", "goldmine", "crystalmine", "sawmill"] as const;

export function needsDistrict(kind: Building | null) {
  return kind !== "hq" && kind !== "depot";
}

export function byForest(s: State, [x, y]: Point) {
  return s.forest?.some(p => Math.abs(p % s.size - x) <= 1 && Math.abs(Math.floor(p / s.size) - y) <= 1) ?? false;
}

export function activeBases(s: State): Entity[] {
  return s.entities.filter(e => e.side === 0 && e.kind === "hq" && e.progress === 1 && (!e.offline || e.offline <= s.tick));
}

export function insideZone(s: State, kind: Building | null, [x, y]: Point): boolean {
  const t = s.teams[0];
  return !t?.campaign || !needsDistrict(kind) ||
    activeBases(s).some(e => (x - e.pos[0])**2 + (y - e.pos[1])**2 <= t.buildRadius**2);
}

export function requiresMark(t: Team | null, e?: Entity): boolean {
  return e?.kind === "platform" || (!!t?.industry && (e?.charge==="sun" || e?.charge==="fusion"));
}

export function litCell(s: State, t: Team, [x, y]: Point): boolean {
  return s.fog[y*s.size+x] === "2" &&
    t.marks.some(m => s.tick < m.end && (x - m.pos%s.size)**2 + (y - Math.floor(m.pos/s.size))**2 <= m.radius**2);
}

export interface Banner { pos: number; side: number; stale: boolean }

export function knownBases(s: State): Banner[] {
  const result = s.remembered.filter(m => s.fog[m.pos] === "1" && !s.eliminated.includes(m.side))
    .map(m => ({...m, stale: true}));
  for (const e of s.entities) {
    if (e.kind !== "hq" || e.progress < 1) continue;
    const pos = e.pos[1]*s.size + e.pos[0];
    if (s.fog[pos] === "2") result.push({pos, side: e.side, stale: false});
  }
  return result;
}

// Inferred from sightings only. Unknown terrain and ties are neutral. This is
// not the construction mask: a shared border never grants building rights.
export function influence(s: State, bases: Banner[]): Int8Array {
  const areas = new Int8Array(s.size ** 2).fill(-1);
  const reach = Math.ceil(s.size * .42)**2;
  for (let p = 0; p < areas.length; p++) {
    if (s.fog[p] === "0") continue;
    const x = p % s.size, y = Math.floor(p / s.size);
    let best = reach + 1;
    for (const b of bases) {
      const d = (x-b.pos%s.size)**2 + (y-Math.floor(b.pos/s.size))**2;
      if (d < best) {
        best = d;
        areas[p] = s.alliances[b.side];
      } else if (d === best && areas[p] !== s.alliances[b.side]) areas[p] = -1;
    }
  }
  return areas;
}

export function clockTick(s: State, now: number, lastTickAt: number) {
  const dt = s.paused || s.result ? 0 : Math.max(0, Math.min(.12, (now-lastTickAt)/1000));
  return s.tick + dt * s.hz * s.speed;
}

export function attackPose(e: Entity, tick: number, hz: number) {
  if (!e.hit || e.hitTick == null || tick < e.hitTick) return null;
  const age = (tick-e.hitTick) / hz;
  if (age >= .8) return null;
  const dx = e.hit[0]-e.pos[0], dy = e.hit[1]-e.pos[1], len = Math.hypot(dx, dy) || 1;
  const swing = e.kind === "guard" || e.kind === "runner";
  const shift = swing ? .34*Math.sin(Math.PI*Math.min(1, age/.62)) : -.15*Math.sin(Math.PI*Math.min(1, age/.38));
  return {x: shift*dx/len, z: shift*dy/len, yaw: Math.atan2(-dx,-dy)};
}