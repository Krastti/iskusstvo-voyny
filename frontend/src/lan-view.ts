import type { State } from "./types";

// The existing solo HUD addresses the controlled roster as index 0. Swap only
// view-local side indices, after the server has filtered this seat's world.
// Server object IDs, positions, alliance IDs, orders and winners never change.
export function seatOf(s: State, side: number) {
  const seat = s.lan?.side ?? 0;
  return side === seat ? 0 : side === 0 ? seat : side;
}

export function asPlayer(s: State, previous?: State | null): State {
  if (s.lan?.sameTerrain) {
    // All dynamic observations, including fog, are fresh and seat-specific.
    if (!previous || previous.match !== s.match || previous.lan?.side !== s.lan.side)
      throw new Error("Нет основания рельефа для этого места");
    const { crossings, biomes, forest, river, lakes, bridges, sea, passes, walls } = previous;
    Object.assign(s, { crossings, biomes, forest, river, lakes, bridges, sea, passes, walls });
  }
  if (!s.lan?.side) return s;
  const seat = s.lan.side;
  const swap = <T>(a: T[]) => { [a[0], a[seat]] = [a[seat], a[0]]; };
  swap(s.teams);
  swap(s.homes);
  swap(s.alliances);
  if (s.options.profiles) swap(s.options.profiles);
  for (const list of [s.entities, s.remembered, s.flashes]) {
    for (const item of list) item.side = seatOf(s, item.side);
  }
  s.eliminated = s.eliminated.map(i => seatOf(s, i));
  return s;
}
