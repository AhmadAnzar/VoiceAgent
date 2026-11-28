import assert from "node:assert/strict";
import test from "node:test";

import { niceTicks } from "../js/scale.js";

test("axis ticks start at zero, ascend, and always reach the data", () => {
  for (const max of [0, 1, 2, 3, 4, 5, 7, 9, 12, 19, 33, 80, 120, 450, 999, 4000, 25000]) {
    const { top, ticks } = niceTicks(max);
    assert.equal(ticks[0], 0, `max ${max}`);
    assert.ok(top >= max, `top ${top} must reach max ${max}`);
    assert.equal(ticks[ticks.length - 1], top, `last tick is the top for max ${max}`);
    assert.ok(ticks.every((t, i) => i === 0 || t > ticks[i - 1]), `ascending for max ${max}`);
    assert.ok(ticks.length <= 6, `no more than six labels for max ${max}`);
  }
});

test("small counts get whole-number steps", () => {
  assert.deepEqual(niceTicks(3).ticks, [0, 1, 2, 3]);
  assert.deepEqual(niceTicks(1).ticks, [0, 1]);
  assert.deepEqual(niceTicks(0).ticks, [0, 1], "an empty chart still draws an axis");
});

test("larger counts use round steps", () => {
  assert.deepEqual(niceTicks(7).ticks, [0, 2, 4, 6, 8]);
  assert.deepEqual(niceTicks(12).ticks, [0, 5, 10, 15]);
  assert.deepEqual(niceTicks(4000).ticks, [0, 1000, 2000, 3000, 4000]);
});
