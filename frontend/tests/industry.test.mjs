import assert from "node:assert/strict";
import test from "node:test";

import { activeBases, byForest, insideZone, requiresMark, litCell } from "../src/board.ts";

test("Industry districts grow from usable headquarters only, including annexes", () => {
  const t = {industry:true, campaign:true, buildRadius:3};
  const s = {teams:[t], tick:190, entities:[
    {side:0, kind:"hq", progress:1, pos:[10,10]},
    {side:0, kind:"hq", progress:1, pos:[22,22], annex:true},
    {side:0, kind:"hq", progress:0.9, pos:[18,18], annex:true},
    {side:0, kind:"hq", progress:1, pos:[50,50], offline:200},
    {side:1, kind:"hq", progress:1, pos:[10,13]},
  ]};
  assert.equal(activeBases(s).length,2);
  assert.ok(insideZone(s,"mine",[10,13]));
  assert.ok(!insideZone(s,"mine",[11,13]));
  assert.ok(insideZone(s,"port",[20,20]));
  assert.ok(insideZone(s,"depot",[19,18]));
  assert.ok(!insideZone(s,"goldmine",[19,18]));
  assert.ok(insideZone(s,"hq",[15,15]));
  t.buildRadius = 5;
  assert.ok(insideZone(s,"yard",[13,14]));
  assert.ok(!insideZone(s,"yard",[14,14]));
  t.buildRadius = 8;
  assert.ok(insideZone(s,"tower",[18,10]));
  assert.ok(!insideZone(s,"tower",[19,10]));
});

test("The late board card shares the live mark gate, but old saves and other cards do not", () => {
  const s = {tick:50, size:12, fog:"2".repeat(144)};
  const t = {industry:true, marks:[{pos:13,radius:2,end:51}]};
  const chosen = {kind:"silo",charge:"sun"};
  assert.ok(requiresMark(t,chosen));
  assert.ok(requiresMark(t,{kind:"platform"}));
  assert.ok(!requiresMark(t,{kind:"silo",charge:"pulse"}));
  assert.ok(!requiresMark({industry:false},chosen));
  assert.ok(litCell(s,t,[3,1]));
  assert.ok(!litCell(s,t,[3,2]));
  s.tick++;
  assert.ok(!litCell(s,t,[1,1]));
});

test("Only a dense forest cell near the plot enables a mill, without row wrap", () => {
  const s = {size:10, forest:[20], entities:[{kind:"wood", pos:[7,1]}]};
  assert.ok(byForest(s,[1,3]));
  assert.ok(byForest(s,[0,1]));
  assert.ok(!byForest(s,[9,1]));
  assert.ok(!byForest(s,[7,2]));
  assert.ok(!byForest({...s,forest:undefined},[1,3]));
});
