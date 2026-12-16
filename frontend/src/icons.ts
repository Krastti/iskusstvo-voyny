// Small original line glyphs, always paired with a label or accessible name.
const paths: Record<string, string> = {
  fusion: "M12 2l3 7 7 3-7 3-3 7-3-7-7-3 7-3z M6 6a9 9 0 0 1 12 0 M18 18a9 9 0 0 1-12 0",
  synthesis: "M7 3h10 M10 3v6L4 19q-1 2 2 2h12q3 0 2-2L14 9V3 M9 15h6 M12 12v6",
  warden: "M3 4h5v3h8V4h5v9l-9 9-9-9z M8 12h8 M12 9v8",
  specter: "M3 19V9l9-7 9 7v10l-5-3-4 5-4-5z M7 10l3 2 M17 10l-3 2",
  mine: "M3 21V9l4-5h10l4 5v12h-4V11H7v10z M5 10h14 M10 15l-1 6m5-6 1 6 M10 18h4",
  mining: "M4 20 17 7 M8 4q9-2 12 9 M12 2l10 10 M3 16l5 5",
  district1: "M3 9V3h6 M15 3h6v6 M21 15v6h-6 M9 21H3v-6 M8 16v-6l4-3 4 3v6z",
  district2: "M3 8V3h5 M16 3h5v5 M21 16v5h-5 M8 21H3v-5 M7 12l5-5 5 5-5 5z M3 3l4 4m14-4-4 4m4 14-4-4M3 21l4-4",
  charter: "M5 22V2m1 2h13l-3 4 3 4H6 M12 18h8m-4-4v8",
  coordination: "M3 11a9 9 0 0 1 18 0 M7 11a5 5 0 0 1 10 0 M12 11v9m-4 0h8",
  platform: "M3 19h18v3H3z M6 18v-5h12v5 M12 13V7m-5 3 5-6 5 6 M3 9l3-6m15 6-3-6",
  yard: "M3 20h18v2H3z M6 20V4h3v16 M8 4h13l-2 4H8 M17 8v5l-2 2",
  barracks: "M3 20h18V9h-4V5H7v4H3z M9 20v-6h6v6 M9 10h6",
  tower: "M6 22 9 10h6l3 12 M8 17h8 M6 10V4h3v2h2V4h2v2h2V4h3v6z",
  port: "M2 14h20 M4 14v7 M20 14v7 M4 10V5h13l-2 5 M2 22q3-3 6 0 4-3 8 0 3-3 6 0",
  ship: "M2 14h20l-5 5H6z M6 14V8h10v6 M8 8V5h4v3 M2 22q3-3 6 0 4-3 8 0 3-3 6 0",
  ore: "M3 16 7 6h10l4 10-4 3H7z M3 16h18 M9 16l2-10 M15 16l-2-10",
  crystal: "M12 2 21 9 12 22 3 9z M3 9h18 M12 2 8 9l4 13 4-13z",
  wood: "M12 2 5 11h3l-5 6h18l-5-6h3z M12 17v5 M9 22h6",
  gold: "M20 9a8 5 0 1 1-16 0 8 5 0 1 1 16 0v6a8 5 0 0 1-16 0V9 M10 9h4 M8 14v5 M16 14v5",
  oil: "M12 2C10 6 5 10 5 15a7 7 0 0 0 14 0C19 10 14 6 12 2Z M9 15q0 3 3 3",
  post: "M3 9 6 3h12l3 6q0 5-6 2-3 3-6 0-6 3-6-2Z M5 13v8h14v-8 M10 21v-6h4v6",
  academy: "M2 9 12 3l10 6H2z M5 11v7 M10 11v7 M14 11v7 M19 11v7 M2 21h20",
  well: "M4 21h16 M6 21 11 4h2l5 17 M4 10h16 M8 14l8 5 M16 14l-8 5",
  station: "M4 10h16 M8 7H2 M22 7h-6 M5 10V7 M19 10V7 M9 10v5h6v-5 M9 13l-4 5 M15 13l4 5",
  airfield: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M9 8v8 M15 8v8 M9 12h6",
  silo: "M4 20V10a8 8 0 0 1 16 0v10H4Z M4 11h16 M8 16h8",
  pulse: "M2 12h5l3-7 4 14 3-7h5",
  basic: "M3 12 12 3l9 9-9 9z M9 12h6",
  sun: "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0 M12 2v3 M12 19v3 M2 12h3 M19 12h3 M5 5l2 2 M19 5l-2 2 M5 19l2-2 M19 19l-2-2",
  people: "M14 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M3 21v-2a7 6 0 0 1 14 0v2 M17 4q6 3 0 6 M19 14q3 1 3 6",
  worker: "M4 10a8 8 0 0 1 16 0 M2 11h20 M10 7V2h4v5 M6 14a6 6 0 0 0 12 0 M3 22l4-3 M21 22l-4-3",
  home: "M3 10 12 3l9 7 M5 10v11h14V10 M10 21v-7h4v7",
  hq: "M4 21V10h16v11z M8 10V7h8v3 M12 7V2l6 2-6 2 M10 21v-6h4v6",
  house: "M2 12 12 3l10 9 M5 10v10h14V10 M10 20v-6h4v6",
  factory: "M3 21V10l7-4v5l6-4v5h5v9z M18 9V3h3v7 M7 16h2 M13 16h2",
  lab: "M8 3h8 M10 3v7l-6 9q-1 2 2 2h12q3 0 2-2l-6-9V3 M8 14h8 M13 17h1",
  depot: "M3 8 12 3l9 5v13H3z M7 21V11h10v10 M7 14h10 M7 17h10",
  advance: "M4 16 12 8l8 8 M4 10l8-8 8 8 M12 8v14",
  patrol: "M3 8h17l-4-4 M20 16H3l4 4 M20 8l-3 3 M3 16l3-3",
  stop: "M5 5h14v14H5z",
  hold: "M12 3 4 6v5q0 7 8 11 8-4 8-11V6z M9 12l2 2 4-5",
  rally: "M5 22V3h14l-3 5 3 5H5 M2 21h6",
  carts: "M2 4h3l3 12h12l2-9H6 M11 20a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0 M20 20a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0",
  carpentry: "M4 8 9 3h7l4 4-4 4-3-3-8 13-3-3L11 7 8 6 6 9z",
  fortify: "M4 21V4h4v4h2V4h4v4h2V4h4v17z M10 21v-6h4v6",
  scout: "M2 12q10-14 20 0-10 14-20 0z M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0",
  medic: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z",
  runner: "M2 7h8 M2 12h6 M2 17h8 M12 5l8 7-8 7",
  shooter: "M5 8h14l-2-5H7L5 8z M2 9h20 M7 11v4l5 4 5-4v-4 M3 22l4-4 M17 18l4 4 M10 13h4",
  reach1: "M4 20a16 16 0 0 1 16-16 M4 20l5-5 M9 20v-5H4 M14 20a6 6 0 0 1 6-6",
  reach2: "M3 21A18 18 0 0 1 21 3 M8 21A13 13 0 0 1 21 8 M13 21a8 8 0 0 1 8-8 M18 21a3 3 0 0 1 3-3",
  heavy: "M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5 M12 12v10",
  power: "M14 2 4 14h7l-1 8 10-13h-7z",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l4 2",
  pause: "M7 5h3v14H7z M14 5h3v14h-3z",
  play: "M6 4v16l13-8z",
  load: "M2 19V5h8l2 3h9v3 M2 19l4-8h16l-4 8z",
  menu: "M3 6h18 M3 12h18 M3 18h18",
  settings: "M4 6h5 M13 6h7 M9 4h4v4H9z M4 17h9 M17 17h3 M13 15h4v4h-4z",
  help: "M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M9 9a3 3 0 1 1 5 2l-2 2v1 M12 17h.1",
};
paths.sail = paths.ship;
paths.sawing = paths.sawmill = "M3 19h18M4 16h16v-3H4z M6 13a6 6 0 1 1 12 0M12 5V2m6 6 2-2M6 8 4 6";
paths.goldshafts = paths.goldmine = paths.gold;
paths.gemshafts = paths.crystalmine = paths.crystal;
paths.gemcraft = paths.crystal;
paths.goldcraft = paths.gold;
paths.guard = paths.armor = paths.hold;
paths.tools = paths.carpentry;
paths.drilling = paths.well;
paths.drone = paths.station;
paths.transport = paths.airfield;
paths.standard = paths.basic;
paths.disrupt = paths.pulse;
paths.nova = paths.sun;
paths.trade = paths.patrol;

export function icon(name: string, size = 17): string {
  const d = paths[name];
  return d ? `<svg class="icon" aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="${d}"/></svg>` : "";
}
