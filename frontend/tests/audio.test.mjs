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
