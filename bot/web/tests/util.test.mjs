// Tests for the call page's pure helpers.
import assert from "node:assert/strict";
import test from "node:test";

import { describeHttpError, describeMicError, formatDuration, rmsLevel } from "../call/util.js";

test("durations are m:ss and bad input shows zero", () => {
  assert.equal(formatDuration(0), "0:00");
  assert.equal(formatDuration(5), "0:05");
  assert.equal(formatDuration(65.9), "1:05");
  assert.equal(formatDuration(600), "10:00");
  for (const bad of [-3, NaN, Infinity, null, undefined, "x"]) assert.equal(formatDuration(bad), "0:00", String(bad));
});

test("each refusal from the server gets a plain explanation", () => {
  assert.match(describeHttpError(401).title, /private/i);
  assert.match(describeHttpError(403).title, /private/i);
  assert.match(describeHttpError(429).title, /busy|limit/i);
  assert.match(describeHttpError(429).detail, /tomorrow/i);
  assert.match(describeHttpError(503).title, /problem/i);
  assert.match(describeHttpError(418).title, /could not start/i);
  for (const s of [401, 429, 500, 404]) {
    const e = describeHttpError(s);
    assert.ok(e.title && e.detail);
  }
});

test("each microphone failure gets a plain explanation", () => {
  assert.match(describeMicError({ name: "NotAllowedError" }).title, /blocked/i);
  assert.match(describeMicError({ name: "NotFoundError" }).title, /no microphone/i);
  assert.match(describeMicError({ name: "NotReadableError" }).title, /in use/i);
  assert.match(describeMicError(new Error("x")).title, /did not start/i);
  assert.match(describeMicError(undefined).title, /did not start/i);
});

test("loudness is zero for silence and rises with volume, capped at one", () => {
  assert.equal(rmsLevel(new Uint8Array(256).fill(128)), 0);
  const quiet = new Uint8Array(256).map((_, i) => 128 + (i % 2 ? 6 : -6));
  const loud = new Uint8Array(256).map((_, i) => 128 + (i % 2 ? 90 : -90));
  assert.ok(rmsLevel(quiet) > 0);
  assert.ok(rmsLevel(loud) > rmsLevel(quiet));
  assert.equal(rmsLevel(loud), 1);
  assert.equal(rmsLevel(new Uint8Array(0)), 0);
  assert.equal(rmsLevel(null), 0);
});
