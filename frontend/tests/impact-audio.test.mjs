import test from "node:test";
import assert from "node:assert/strict";
import { cues, ambienceAt } from "../src/audio.ts";
import { impactSample } from "../src/impact-audio.ts";
import { actions } from "../src/action-art.ts";
import { requiresMark } from "../src/board.ts";

const frame = {size:2, hz:10, match:"abc", speed:8, tick:52, events:[], entities:[],
  effects:[{kind:"sun",pos:1,end:53}], flashes:[], fog:"2200"};
const impact = {kind:"sun", pos:1, side:-1, tick:52};

test("Visible anonymous impact fires once per event, including skipped ticks at ×8 and simultaneous cues", () => {
  const snapshot = {...frame, tick:65, effects:[], flashes:[impact,{...impact,kind:"fusion",tick:60}]};
  assert.deepEqual(cues(frame,snapshot),["sun","fusion"]);
  assert.deepEqual(cues(frame,{...snapshot,result:{winner:1}}),["sun","fusion","finish"]);
  assert.deepEqual(cues(frame,{...snapshot,flashes:[impact,{...impact,pos:0}]}),["sun","sun"]);
  assert.deepEqual(cues(snapshot,{...snapshot,tick:68}),[]);
  assert.deepEqual(cues(undefined,snapshot),[]);
  assert.deepEqual(cues(frame,{...snapshot,paused:true}),[]);
  assert.deepEqual(cues(frame,{...snapshot,match:"reload"}),[]);
  assert.deepEqual(cues(frame,{...snapshot,fog:"2100"}),[]);
  assert.deepEqual(cues(frame,{...snapshot,flashes:[]}),[]); // Alert but no actual visible event.
  for(const kind of ["sun","fusion"]) {
    assert.ok(requiresMark({industry:true},{charge:kind}));
    const draw = (fog,tick) => {
      const blocks=[];
      actions({...snapshot,fog,flashes:[{...impact,kind}]},tick,[],(...args)=>blocks.push(args));
      return blocks;
    };
    assert.ok(draw("2200",65).length>0);
    assert.deepEqual(draw("2100",65),[]);
    assert.deepEqual(draw("2200",83),[]);
  }
});

test("Original short and rolling impact buffers are deterministic, non-silent and bounded", () => {
  const rate=24000, samples=["sun","fusion"].map(kind=>impactSample(kind,rate));
  assert.ok(samples[1].length > 1.7 * samples[0].length);
  for(const sample of samples) {
    assert.ok(sample.every(x=>Number.isFinite(x) && Math.abs(x)<.52));
    assert.ok(sample.some(x=>Math.abs(x)>.3));
    assert.equal(Math.abs(sample[0])+Math.abs(sample.at(-1)),0);
  }
  assert.deepEqual(samples[0],impactSample("sun",rate));
  assert.notDeepEqual(samples[0],samples[1].slice(0,samples[0].length));
});

test("Canopy ambience uses nearby visible trees, not remembered or hidden forest cells", () => {
  const state={size:32,entities:[],river:[],lakes:[],forest:[127,128,129],fog:"2".repeat(1024)};
  assert.ok(ambienceAt(state,[1,4],7).trees>0);
  assert.equal(ambienceAt(state,[1,31],7).trees,0);
  assert.equal(ambienceAt({...state,fog:"1".repeat(1024)},[1,4],7).trees,0);
});
