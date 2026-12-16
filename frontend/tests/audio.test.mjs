import test from "node:test";
import assert from "node:assert/strict";
import { cues } from "../src/audio.ts";

const state = {
  size: 2, match: "a", tick: 1, paused: false, result: null,
  events: [], entities: [], fog: "2200",
};
const next = { ...state, tick: 2 };
const hit = { id: 1, pos: [0, 0], hit: [1, 0] };
const event = { id: 3, pos: [0, 0], cue: "foundation" };

test("Only a new, visible contact can be heard, even with 200 animated pieces", () => {
  const crowded = { ...next, entities: Array.from({ length: 200 }, (_, id) => ({...hit, id})) };
  assert.deepEqual(cues(state, crowded), ["contact"]);
  assert.deepEqual(cues(crowded, { ...crowded, tick: 3 }), []);
  for (const fog of ["0200", "1200", "2000", "2100"]) {
    assert.deepEqual(cues(state, { ...crowded, fog }), []);
  }
});

test("Never replay old construction, pause, hidden events or a loaded result", () => {
  const building = { ...next, events: [event] };
  assert.deepEqual(cues(state, building), ["foundation"]);
  assert.deepEqual(cues(state, { ...building, fog: "1200" }), []);
  assert.deepEqual(cues(undefined, building), []);
  assert.deepEqual(cues(state, { ...building, match: "b" }), []);
  assert.deepEqual(cues(state, { ...building, paused: true }), []);
  assert.deepEqual(cues(building, { ...building, tick: 3 }), []);
  assert.deepEqual(cues(building, { ...building, tick: 3,
    events: [event, { ...event, id: 4, cue: "complete" }] }), ["complete"]);
  const done = { ...state, result: {winner: 1, reason: "Игрок сдался"} };
  assert.deepEqual(cues(state, done), ["finish"]);
  assert.deepEqual(cues(done, done), []);
  assert.deepEqual(cues(undefined, done), []);
});

import { ambienceAt } from "../src/audio.ts";
const coast = {
  size: 32, fog: "2".repeat(1024), river: [330], lakes: [820],
  entities: [{ kind: "wood", pos: [6, 10], hp: 3 }],
};

test("Camera fades water in from either shoreline; multiple cells do not sum", () => {
  const positions = [0, 1, 4, 7, 10].map(x => ambienceAt(coast, [x, 10], 8).water);
  assert.ok(positions.every((p, i) => !i || p > positions[i - 1]));
  const peak = positions.at(-1);
  assert.ok(ambienceAt(coast, [10, 10], 24).water < peak);
  assert.equal(ambienceAt(coast, [20, 25], 8).water, peak);
  assert.equal(ambienceAt({ ...coast, lakes: Array(50).fill(330) }, [10, 10], 8).water, peak);
  assert.equal(ambienceAt(coast, [31, 0], 5).water, 0);
});

test("No unexplored water or sound from an unseen forest", () => {
  const near = ambienceAt(coast, [6, 10], 7);
  assert.ok(near.trees > 0 && near.water > 0);
  const hidden = ambienceAt({ ...coast, fog: "0".repeat(1024) }, [6, 10], 7);
  assert.deepEqual(hidden, { water: 0, trees: 0, desert: 0, wind: .6 });
  const known = ambienceAt({ ...coast, fog: "1".repeat(1024) }, [6, 10], 7);
  assert.equal(known.trees, 0);
  assert.equal(known.water, near.water);
});

test("Cacti never chirp; dry gusts follow explored sand and blend with water", () => {
  const dunes = { ...coast, biomes: "s".repeat(1024) };
  const atBank = ambienceAt(dunes, [10, 10], 8);
  assert.equal(atBank.trees, 0);
  assert.ok(atBank.water > 0 && atBank.desert > 0);
  assert.ok(atBank.desert < ambienceAt(dunes, [25, 8], 8).desert);
  assert.equal(ambienceAt({ ...dunes, fog: "0".repeat(1024) }, [10,10], 8).desert, 0);
});
