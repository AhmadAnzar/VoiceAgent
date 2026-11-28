// Unit tests for the pure helpers. Run with: node --test dashboard/tests
import assert from "node:assert/strict";
import test from "node:test";

import { ago, arr, cnt, dateOf, dur, nf, num, secs, timeStr, txt } from "../js/util.js";

test("num treats missing and non-numeric values as no value, but keeps a real zero", () => {
  for (const bad of [null, undefined, "", true, false, "abc", NaN, Infinity, {}]) {
    assert.equal(num(bad), null, `num(${String(bad)})`);
  }
  assert.equal(num(0), 0);
  assert.equal(num("0"), 0);
  assert.equal(num("3.5"), 3.5);
  assert.equal(num(-2), -2);
});

test("cnt never goes negative and defaults to zero", () => {
  assert.equal(cnt(-4), 0);
  assert.equal(cnt(null), 0);
  assert.equal(cnt("7"), 7);
  assert.equal(cnt("nope"), 0);
});

test("arr keeps only objects and survives non-arrays", () => {
  assert.deepEqual(arr([{ a: 1 }, null, 3, "x", undefined, { b: 2 }]), [{ a: 1 }, { b: 2 }]);
  assert.deepEqual(arr("a string"), []);
  assert.deepEqual(arr(null), []);
  assert.deepEqual(arr({ not: "an array" }), []);
});

test("txt returns real strings and falls back otherwise", () => {
  assert.equal(txt("hello"), "hello");
  assert.equal(txt("   ", "fallback"), "fallback");
  assert.equal(txt(42, "fallback"), "fallback");
  assert.equal(txt(null), "");
  assert.equal(txt({ x: 1 }, "n/a"), "n/a");
});

test("dateOf and timeStr cope with invalid dates", () => {
  assert.equal(dateOf("not a date"), null);
  assert.equal(dateOf(undefined), null);
  assert.equal(timeStr("garbage"), "–");
  assert.ok(dateOf("2026-11-28T10:00:00+05:30") instanceof Date);
});

test("times are shown in India time whatever the viewer's zone", () => {
  assert.equal(timeStr("2026-11-28T14:30:00+05:30"), "2:30 PM");
  assert.equal(timeStr("2026-11-28T09:00:00Z"), "2:30 PM"); // 09:00 UTC is 14:30 IST
  assert.equal(timeStr("2026-11-28T00:05:00+05:30"), "12:05 AM");
});

test("dur formats seconds and minutes", () => {
  assert.equal(dur(null), "");
  assert.equal(dur(0), "0 s");
  assert.equal(dur(59), "59 s");
  assert.equal(dur(60), "1 min 0 s");
  assert.equal(dur(125), "2 min 5 s");
});

test("secs formats milliseconds as seconds and shows a dash for no value", () => {
  assert.equal(secs(null), "–");
  assert.equal(secs("x"), "–");
  assert.equal(secs(1234), "1.2 s");
  assert.equal(secs(0), "0.0 s");
});

test("ago describes how long it has been", () => {
  const minutes = (n) => new Date(Date.now() - n * 60000).toISOString();
  assert.equal(ago(minutes(0)), "just now");
  assert.equal(ago(minutes(10)), "10 min ago");
  assert.equal(ago(minutes(180)), "3 h ago");
  assert.equal(ago(minutes(60 * 48)), "2 d ago");
  assert.equal(ago("garbage"), "");
  assert.equal(ago(new Date(Date.now() + 3600000).toISOString()), "just now", "a time in the future is not negative");
});

test("numbers use Indian digit grouping", () => {
  assert.equal(nf.format(1234567), "12,34,567");
  assert.equal(nf.format(0), "0");
});
