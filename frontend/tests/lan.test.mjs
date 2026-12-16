import test from "node:test";
import assert from "node:assert/strict";
import { asPlayer, seatOf } from "../src/lan-view.ts";

test("Solo and LAN host views retain the existing player-zero convention", () => {
  for (const lan of [undefined, {side: 0}]) {
    const s = {lan};
    assert.equal(asPlayer(s), s);
    assert.equal(seatOf(s, 1), 1);
    assert.equal(seatOf(s, -1), -1);
  }
});

test("Guest view swaps seat labels, never entity IDs, coordinates, alliances or result IDs", () => {
  const world = {
    lan: {side: 3, players: {0: "Host", 3: "Guest"}},
    teams: [null, null, null, {ore: 17}],
    homes: [[-1,-1], [1,9], [-1,-1], [9,9]],
    alliances: [0,1,0,1],
    options: {profiles: ["spark", "kite", "bastion", "forge"]},
    entities: [{side: -1, id: 21}, {side: 3, id: 4}, {side: 1, id: 2}],
    remembered: [{side: 0, pos: 8}],
    flashes: [{side: 3, pos: 11}],
    eliminated: [0, 1],
    result: {winner: 1},
  };
  const s = asPlayer(structuredClone(world));
  assert.equal(s.teams[0].ore, 17);
  assert.deepEqual(s.homes[0], [9,9]);
  assert.deepEqual(s.alliances, [1,1,0,0]);
  assert.deepEqual(s.entities, [{side: -1, id: 21}, {side: 0, id: 4}, {side: 1, id: 2}]);
  assert.deepEqual(s.remembered, [{side: 3, pos: 8}]);
  assert.deepEqual(s.flashes, [{side: 0, pos: 11}]);
  assert.deepEqual(s.eliminated, [3,1]);
  assert.equal(s.lan.players[seatOf(s, 0)], "Guest");
  assert.equal(s.lan.players[seatOf(s, 3)], "Host");
  assert.equal(s.alliances[0], s.result.winner);
  assert.deepEqual(asPlayer(s), world);
});

test("Only unchanged terrain may be reused, and only on the same player's socket", () => {
  const prior = {match:"a", lan:{side:0}, walls:[1], forest:[1], wildlife:[{id:2}], sea:[2], bridges:[4], fog:"2222", entities:[{id:7}]};
  const frame = {match:"a", lan:{side:0, sameTerrain:true}, fog:"0001", wildlife:[], entities:[]};
  const next = asPlayer(structuredClone(frame), prior);
  assert.deepEqual(next.walls,[1]);
  assert.deepEqual(next.sea,[2]);
  assert.deepEqual(next.forest,[1]);
  assert.deepEqual(next.wildlife,[]);
  assert.deepEqual(next.bridges,[4]);
  assert.equal(next.fog,"0001");
  assert.deepEqual(next.entities,[]);
  assert.throws(() => asPlayer(frame, {...prior, match:"b"}));
  assert.throws(() => asPlayer(frame, {...prior, lan:{side:1}}));
  assert.throws(() => asPlayer(frame, null));
});
