import assert from "node:assert/strict";
import test from "node:test";

import { attackPose, clockTick, influence, insideZone, knownBases, litCell } from "../src/board.ts";
import { actions } from "../src/action-art.ts";
import { generals, profileFor } from "../src/match-ui.ts";

const world = () => ({
  tick: 40, speed: 4, hz: 10, size: 12, fog:"2".repeat(144),
  teams: [{campaign: true, buildRadius: 4}], alliances:[0,0,1,1],
  eliminated:[], remembered:[], entities:[
    {side:0,kind:"hq",progress:1,pos:[1,1]},
    {side:1,kind:"hq",progress:1,pos:[1,9]},
    {side:2,kind:"hq",progress:1,pos:[10,1]},
    {side:3,kind:"hq",progress:1,pos:[10,9]},
  ],
});
const obscure = (s,p,fog) => {s.fog = s.fog.slice(0,p)+fog+s.fog.slice(p+1);};

test("Every commander has a distinct motif, accent and doctrine", () => {
  const values = Object.values(generals);
  assert.equal(values.length,10);
  for(const key of ["mark","color","motto"]) assert.equal(new Set(values.map(g=>g[key])).size,10);
  const picks = Object.keys(generals).reverse();
  assert.deepEqual(picks.map((_,i)=>profileFor({profiles:picks},i)),picks);
  assert.equal(profileFor({opponent:"forge"},0),"bastion");
});

test("An allied banner is not a building permit; HQs can be placed outside the circle", () => {
  const s = world();
  assert.ok(insideZone(s,"port",[1,5]));
  assert.ok(!insideZone(s,"port",[1,6]));
  assert.ok(!insideZone(s,"factory",[1,9]));
  assert.ok(insideZone(s,"hq",[1,9]));
  s.entities[0].offline=41;
  assert.ok(!insideZone(s,"depot",[1,2]));
  s.tick=41;
  assert.ok(insideZone(s,"depot",[1,2]));
  s.entities[0].progress=.9;
  assert.ok(!insideZone(s,"depot",[1,2]));
  s.teams[0].campaign=false;
  assert.ok(insideZone(s,"depot",[1,2]));
});

test("No borders derived from hidden HQs or old spawn coordinates", () => {
  const s = world();
  s.homes=[[1,1],[1,9],[10,1],[10,9]];
  const full = knownBases(s);
  assert.deepEqual(new Set(influence(s,full)),new Set([0,1]));
  s.alliances=[0,1,2,3];
  assert.deepEqual(new Set(influence(s,full)),new Set([-1,0,1,2,3]));
  obscure(s,22,"0");
  assert.equal(knownBases(s).length,3);
  assert.equal(influence(s,knownBases(s))[22],-1);
  assert.ok(!influence(s,knownBases(s)).includes(2));
  s.remembered=[{side:2,pos:22}];
  assert.equal(knownBases(s).length,3);
  obscure(s,22,"1");
  assert.deepEqual(knownBases(s).find(b=>b.side===2),{side:2,pos:22,stale:true});
  s.eliminated.push(2);
  assert.equal(knownBases(s).length,3);
});

test("The signal must be active and the tile visible; allied sightings alone are not a mark", () => {
  const s=world(), t=s.teams[0];
  t.marks=[{pos:13,radius:4,end:41}];
  assert.ok(litCell(s,t,[1,5]));
  assert.ok(!litCell(s,t,[1,6]));
  obscure(s,61,"1");
  assert.ok(!litCell(s,t,[1,5]));
  s.tick=41;
  assert.ok(!litCell(s,t,[1,1]));
});

test("Game time moves at ×4 and freezes on pause, result and a fresh snapshot", () => {
  const s=world();
  assert.equal(clockTick(s,1100,1000),44);
  assert.equal(clockTick(s,1000,1000),40);
  assert.equal(clockTick({...s,paused:true},5100,1000),40);
  assert.equal(clockTick({...s,result:{}},5100,1000),40);
  const unit={hitTick:40,hit:[4,1],pos:[1,1]};
  assert.ok(attackPose({...unit,kind:"guard"},42,10).x > 0);
  assert.ok(attackPose({...unit,kind:"shooter"},42,10).x < 0);
  assert.equal(attackPose({...unit,kind:"shooter"},48,10),null);
});

test("Melee arc, ranged streak, contact and loss differ and never cross fog", () => {
  const s=world();
  const drawn=(kind,tick,origin=13)=>{
    const draws=[];
    s.flashes=[{tick:40,kind,side:0,from:origin,pos:15}];
    actions(s,tick,[[0x44abce]],(...block)=>draws.push(block));
    return draws;
  };
  assert.equal(drawn("melee",42).length,5);
  assert.equal(drawn("ranged",42).length,3);
  assert.equal(drawn("ranged",45).length,5);
  assert.equal(drawn("fall",46,null).length,6);
  assert.equal(drawn("fall",50,null).length,0);
  assert.equal(drawn("support",42,null).length,16);
  obscure(s,13,"1");
  assert.deepEqual(drawn("ranged",42),[]);
  obscure(s,15,"0");
  assert.deepEqual(drawn("fall",42,null),[]);
});
