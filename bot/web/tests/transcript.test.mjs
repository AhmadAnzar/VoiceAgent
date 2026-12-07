// Tests for the caption list: merging unfinished lines, replacing repeated segments, and not duplicating.
import assert from "node:assert/strict";
import test from "node:test";

import { Transcript } from "../call/transcript.js";

const lines = (t) => t.entries.map((e) => `${e.who}:${e.text}${e.final ? "" : "…"}`);

test("an unfinished caller line is replaced as more words arrive, then finished", () => {
  const t = new Transcript();
  t.userText("book", false);
  t.userText("book an appoint", false);
  assert.deepEqual(lines(t), ["you:book an appoint…"]);
  t.userText("Book an appointment.", true);
  assert.deepEqual(lines(t), ["you:Book an appointment."]);
});

test("the same finished sentence reported twice is shown once", () => {
  const t = new Transcript();
  assert.equal(t.userText("Hello there.", true), true);
  assert.equal(t.userText("Hello there.", true), false);
  assert.equal(t.entries.length, 1);
});

test("a different finished sentence after a finished one is a new line", () => {
  const t = new Transcript();
  t.userText("One.", true);
  t.userText("Two.", true);
  assert.deepEqual(lines(t), ["you:One.", "you:Two."]);
});

test("turns alternate between the caller and the assistant", () => {
  const t = new Transcript();
  t.botText("How can I help?", 1);
  t.userText("What are your hours?", true);
  t.botText("We are open nine to one.", 2);
  t.userText("Thanks.", true);
  assert.deepEqual(lines(t), ["bot:How can I help?", "you:What are your hours?", "bot:We are open nine to one.", "you:Thanks."]);
});

test("the same assistant segment arriving again replaces its line instead of repeating it", () => {
  const t = new Transcript();
  assert.equal(t.botText("Hello.", 600), true);
  assert.equal(t.botText("Hello.", 600), false, "unchanged text is not a change");
  assert.equal(t.botText("Hello, welcome.", 600), true);
  assert.deepEqual(lines(t), ["bot:Hello, welcome."]);
});

test("two assistant sentences with different segments are two lines", () => {
  const t = new Transcript();
  t.botText("Hello.", 1);
  t.botText("How can I assist?", 2);
  assert.equal(t.entries.length, 2);
});

test("blank text is ignored", () => {
  const t = new Transcript();
  assert.equal(t.userText("   ", true), false);
  assert.equal(t.botText("", 1), false);
  assert.equal(t.userText(undefined, true), false);
  assert.equal(t.entries.length, 0);
});

test("settle finishes an unfinished caller line, and leaves other lines alone", () => {
  const t = new Transcript();
  t.userText("half a sent", false);
  t.settle();
  assert.deepEqual(lines(t), ["you:half a sent"]);
  t.botText("Reply.", 1);
  t.settle();
  assert.equal(t.entries[1].final, true);
});

test("clear empties the list", () => {
  const t = new Transcript();
  t.botText("Hi.", 1);
  t.clear();
  assert.equal(t.entries.length, 0);
});

test("text is kept as plain text, never interpreted", () => {
  const t = new Transcript();
  t.userText('<img src=x onerror="alert(1)">', true);
  assert.equal(t.entries[0].text, '<img src=x onerror="alert(1)">');
});
