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

import { airframes, flightMix } from "../src/flights.ts";

test("A single visible load and shot per event, including at ×4", () => {
  const people = [0,1,2].map(id=>({id,kind:"worker",pos:[0,0],side:0}));
  const work = {...next, speed:4, entities:people.map((p,i)=>({...p,cargo:{kind:i?"ore":"wood"}}))};
  work.entities.push({...hit, id:4, kind:"shooter"});
  assert.deepEqual(cues({...state,entities:people},work),["chop","mine","shot"]);
  assert.deepEqual(cues(work,{...work,tick:4}),[]);
  assert.deepEqual(cues({...state,entities:people},{...work,fog:"1100"}),[]);
});

test("Public animation clock, pause, proximity, restoration and fog-only warnings", () => {
  const trip={origin:0,pos:30,start:1,end:101};
  const flying={...state,size:64,fog:"2".repeat(4096),tick:51,
    teams:[{drone:trip,flight:trip},null], effects:[{kind:"pulse",...trip}]};
  const original=airframes(flying);
  assert.equal(original.length,3);
  assert.deepEqual(airframes(JSON.parse(JSON.stringify(flying))),original);
  assert.deepEqual(original[0].pos,[30,0]);
  assert.deepEqual(airframes(flying,101)[0].pos,[0,0]);
  assert.ok(original[1].height>airframes(flying,101)[1].height);
  assert.ok(original[2].height>airframes(flying,1)[2].height);
  const silence={drone:0,rotor:0,sweep:0};
  assert.deepEqual(flightMix(flying,[60,42],7),silence);
  assert.ok(flightMix(flying,[30,0],7).drone>.95);
  assert.ok(flightMix(flying,[15,0],7).rotor>.95);
  assert.ok(flightMix(flying,[15,0],7).sweep>.7);
  assert.deepEqual(flightMix({...flying,paused:true},[15,0],7),silence);
  const redacted={...flying,teams:[{},null],effects:[{kind:"pulse",pos:30,end:101}]};
  assert.deepEqual(airframes(redacted),[]);
  assert.deepEqual(flightMix(redacted,[30,0],7),silence);
  assert.deepEqual(cues({...redacted,tick:1},flying),["survey","takeoff","launch"]);
  assert.deepEqual(cues(undefined,flying),[]);
  assert.deepEqual(cues(flying,{...redacted,tick:101,effects:[]}),["return","land","pulse"]);
  assert.deepEqual(cues(redacted,{...redacted,tick:101,effects:[],fog:"1".repeat(4096)}),[]);
});

test("Second survey has its own model and start/return cues", () => {
  const a = {origin:0,pos:30,start:1,end:101}, b = {origin:1,pos:31,start:2,end:102};
  const frame = (tick, drones) => ({...state, tick, size:64, teams:[{drone:drones[0],drones},null]});
  const first = frame(40,[a]), both = frame(41,[a,b]), last = frame(101,[b]);
  assert.deepEqual(airframes(both).map(f=>f.pos), [[30,0],[31,0]]);
  assert.deepEqual(cues(first,both), ["survey"]);
  assert.deepEqual(cues(both,last), ["return"]);
  assert.equal(airframes(last).length,1);
});
