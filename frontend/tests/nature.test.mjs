import test from "node:test";
import assert from "node:assert/strict";
import { Wildlife, canopy, meadow } from "../src/nature.ts";

test("Distant canopies stay closed, detailed firs take snow, meadow voxels stay below units",()=>{
  const models=[];
  for(const snow of [true,false]) for(const near of [true,false]) {
    const boxes=[];
    canopy((...b)=>boxes.push(b),3,5,snow,.52,.86,near);
    assert.ok(boxes.some(b=>b[3]>=1 && b[5]>=1));
    assert.ok(near ? boxes.length<=8 : boxes.length===2);
    models.push(boxes);
  }
  assert.notDeepEqual(models[0],models[2]);
  const flowers=[];
  meadow((...b)=>flowers.push(b),0,0,.8,.51);
  assert.ok(flowers.every(b=>b[1]+b[4]/2<.27));
});

test("Four unselectable silhouettes. No interpolation through fog, pauses, jumps or camera culling",()=>{
  const herd=new Wildlife(), seen="2".repeat(64);
  const animal={kind:"hen",pos:9,id:1};
  const frame={size:8,tick:20,hz:10,fog:seen,wildlife:[]};
  const draw=(s,tick,cx=2)=>{
    const boxes=[];
    herd.draw(s,tick,(...b)=>boxes.push(b),cx,1,6,6,true);
    return boxes;
  };
  const models=new Set();
  for(const kind of ["hen","pig","wolf","bear"]) {
    herd.update({...frame,wildlife:[{...animal,kind}]},true);
    const boxes=draw(frame,20);
    assert.ok(boxes.length>=8 && boxes.length<24);
    models.add(JSON.stringify(boxes));
    assert.deepEqual(draw(frame,20,13),[]);
  }
  assert.equal(models.size,4);
  herd.update({...frame,wildlife:[animal]},true);
  herd.update({...frame,wildlife:[{...animal,pos:10}]},false);
  assert.equal(draw(frame,25)[0][0],1.5);
  assert.deepEqual(draw(frame,25),draw(frame,25));
  herd.update({...frame,wildlife:[{...animal,pos:10}],fog:seen.slice(0,9)+"1"+seen.slice(10)},false);
  assert.equal(draw(frame,25)[0][0],2);
  herd.update({...frame,wildlife:[animal],fog:"1".repeat(64)},false);
  assert.deepEqual(draw(frame,25),[]);
  herd.update({...frame,wildlife:[{...animal,pos:13}]},false);
  assert.equal(draw(frame,25)[0][0],5);
});
