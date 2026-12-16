import test from "node:test";
import assert from "node:assert/strict";
import { shipPose } from "../src/ships.ts";
import { ambienceAt } from "../src/audio.ts";

const route={path:[6,7,12],start:100,end:120};
const fog="2".repeat(25);
test("The ship follows discrete water legs; elapsed ticks survive pausing or reload",()=>{
  assert.deepEqual(shipPose(route,105,5,fog),{x:1.5,z:1,dx:1,dz:0,yaw:Math.PI/2});
  assert.deepEqual(shipPose(JSON.parse(JSON.stringify(route)),115,5,fog),{x:2,z:1.5,dx:0,dz:1,yaw:0});
  assert.deepEqual(shipPose(route,121,5,fog),{x:2,z:2,dx:0,dz:1,yaw:0});
});
test("A ship in hidden water and a route of no cells are not rendered",()=>{
  assert.equal(shipPose(route,110,5,"2".repeat(7)+"1"+"2".repeat(17)),null);
  assert.equal(shipPose({...route,path:[]},110,5,fog),null);
});
test("Only explored sea contributes the same distance-faded ambient water as lakes",()=>{
  const sea={size:5,river:[],lakes:[],sea:[12],entities:[],biomes:"",fog};
  assert.ok(ambienceAt(sea,[2,2],8).water>ambienceAt(sea,[5,5],8).water);
  assert.equal(ambienceAt({...sea,fog:"0".repeat(25)},[2,2],8).water,0);
});
test("An owner can follow their own crossing into unexplored water without revealing other traffic",()=>{
  assert.deepEqual(shipPose(route,105,5,"0".repeat(25),true),shipPose(route,105,5,fog));
});
