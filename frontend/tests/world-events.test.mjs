import assert from "node:assert/strict";
import test from "node:test";

import { riverHUD, riverLabel } from "../src/world-events.ts";

test("River warnings follow game ticks, never frame time or client speed", () => {
  const s = {
    size: 80, hz: 20, tick: 2701, speed: 8,
    worldEvent: {kind: "flood", phase: "warning", pos: 2900, tick: 3600, end: 6200},
  };
  const button = { dataset: {} };
  riverHUD(button,s);
  assert.equal(button.textContent, "Паводок через 45 с · 20, 36");
  assert.equal(button.dataset.jump, "2900");
  assert.equal(button.hidden, false);
  assert.equal(riverLabel({...s, speed: .5, paused: true}), button.textContent);
  s.tick = 3600;
  s.worldEvent.phase = "active";
  riverHUD(button,s);
  assert.equal(button.textContent, "Переправа закрыта ещё 130 с · 20, 36");
  assert.equal(button.dataset.phase, "active");
  s.worldEvent = null;
  riverHUD(button,s);
  assert.equal(button.hidden,true);
});

test("The ford changes from announced to usable and disappears at match end", () => {
  const s = {
    size: 256, hz: 10, tick: 99,
    worldEvent: {kind: "ford", phase: "warning", pos: 259, tick: 100, end: 900},
  };
  assert.equal(riverLabel(s), "Брод откроется через 1 с · 3, 1");
  s.tick = 100;
  s.worldEvent.phase = "active";
  assert.equal(riverLabel(s), "Брод открыт ещё 80 с · 3, 1");
  assert.equal(riverLabel({...s, result: {winner: 1}}), "");
});
