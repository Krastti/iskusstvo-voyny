import { test } from "node:test";
import assert from "node:assert/strict";
import { Color } from "three";
import { VoxelBatch } from "../src/voxel.ts";

test("identical boxes do not upload again; a changed box updates only its range", () => {
  const mesh = new VoxelBatch(32, true);
  const position = mesh.geometry.attributes.position;
  const color = mesh.geometry.attributes.color;
  const amber = new Color(0xe2a63b);
  const box = (index, y = 0, tint = amber) => mesh.box(index, 2, y, 4, 1, 1, 1, tint, 0);
  for (let i = 0; i < 32; i++) box(i);
  mesh.upload(32);
  assert.deepEqual(position.updateRanges, [{ start: 0, count: 32 * 36 }]);

  position.onUploadCallback();
  color.onUploadCallback();
  const version = position.version;
  for (let i = 0; i < 32; i++) box(i);
  mesh.upload(32);
  assert.equal(position.version, version);
  assert.deepEqual(position.updateRanges, []);

  box(7, 0.25);
  mesh.upload(32);
  assert.deepEqual(position.updateRanges, [{ start: 7 * 36, count: 36 }]);
  assert.deepEqual(color.updateRanges, position.updateRanges);
  assert.equal(position.getY(7 * 12), 0.75);

  box(9, 0, new Color("white"));
  mesh.upload(10);
  assert.deepEqual(position.updateRanges, [{ start: 7 * 36, count: 3 * 36 }]);
  assert.equal(mesh.geometry.drawRange.count, 10 * 18);
  mesh.upload(0);
  assert.equal(mesh.geometry.drawRange.count, 0);
  assert.deepEqual(position.updateRanges, [{ start: 7 * 36, count: 3 * 36 }]);
});
