// Tests for the data-channel protocol helpers. Messages below are shaped like the ones a real bot
// session sent (captured with a probe client), plus malformed input.
import assert from "node:assert/strict";
import test from "node:test";

import { LABEL, PROTOCOL_VERSION, clientReady, keepAlive, parseMessage } from "../call/rtvi.js";

const msg = (type, data) => JSON.stringify({ label: LABEL, type, ...(data === undefined ? {} : { data }) });

test("client-ready declares our protocol version and carries the rtvi label", () => {
  const m = JSON.parse(clientReady());
  assert.equal(m.label, "rtvi-ai");
  assert.equal(m.type, "client-ready");
  assert.equal(m.data.version, PROTOCOL_VERSION);
  assert.ok(m.id);
});

test("the keep-alive starts with the text the transport looks for", () => {
  assert.ok(keepAlive(123).startsWith("ping"));
  assert.notEqual(keepAlive(1), keepAlive(2));
});

test("bot-ready and the speaking events map to small events", () => {
  assert.deepEqual(parseMessage(msg("bot-ready", { version: "2.4.0" })), { kind: "bot-ready" });
  assert.deepEqual(parseMessage(msg("bot-started-speaking")), { kind: "bot-speaking", on: true });
  assert.deepEqual(parseMessage(msg("bot-stopped-speaking")), { kind: "bot-speaking", on: false });
  assert.deepEqual(parseMessage(msg("user-started-speaking")), { kind: "user-speaking", on: true });
  assert.deepEqual(parseMessage(msg("user-stopped-speaking")), { kind: "user-speaking", on: false });
});

test("a tool call in progress shows as thinking", () => {
  assert.deepEqual(parseMessage(msg("llm-function-call-in-progress", { function_name: "find_slots" })), { kind: "thinking" });
});

test("bot-output is shown only once the sentence is being spoken", () => {
  const base = { text: "How can I assist?", output_type: "sentence", segment_id: 606, will_be_spoken: true };
  assert.equal(parseMessage(msg("bot-output", { ...base, spoken: false })), null);
  assert.deepEqual(parseMessage(msg("bot-output", { ...base, spoken: true })), {
    kind: "bot-text",
    text: "How can I assist?",
    segmentId: 606,
  });
  // protocol 2 style, with a status instead of the flag: "new" is not spoken yet
  assert.equal(parseMessage(msg("bot-output", { ...base, spoken_status: "new" })), null);
});

test("bot-output with a spoken status of in-progress or completed counts as spoken", () => {
  const base = { text: "Hello.", segment_id: 1 };
  assert.equal(parseMessage(msg("bot-output", { ...base, spoken_status: "in-progress" })).kind, "bot-text");
  assert.equal(parseMessage(msg("bot-output", { ...base, spoken_status: "completed" })).kind, "bot-text");
  assert.equal(parseMessage(msg("bot-output", { ...base, spoken_status: "new" })), null);
});

test("bot-output without a segment id still gives text, with no id", () => {
  assert.deepEqual(parseMessage(msg("bot-output", { text: "Hi.", spoken: true })), { kind: "bot-text", text: "Hi.", segmentId: null });
});

test("caller transcripts come from both message types, with the final flag", () => {
  assert.deepEqual(parseMessage(msg("user-transcription", { text: " book me in ", final: false })), {
    kind: "user-text",
    text: "book me in",
    final: false,
  });
  assert.deepEqual(parseMessage(msg("user-input", { text: "Book me in.", final: true, type: "transcription" })), {
    kind: "user-text",
    text: "Book me in.",
    final: true,
  });
});

test("backchannel and typed input are not caller transcripts; blank text is ignored", () => {
  assert.equal(parseMessage(msg("user-input", { text: "mm-hm", final: true, type: "backchannel" })), null);
  assert.equal(parseMessage(msg("user-transcription", { text: "   ", final: true })), null);
});

test("an error message is passed on, with a fallback text", () => {
  assert.deepEqual(parseMessage(msg("error", { message: "boom" })), { kind: "error", message: "boom" });
  assert.equal(parseMessage(msg("error", {})).kind, "error");
});

test("things the page does not use are ignored", () => {
  for (const type of ["metrics", "bot-llm-text", "bot-tts-text", "bot-llm-started", "bot-transcription"]) {
    assert.equal(parseMessage(msg(type, { text: "x" })), null, type);
  }
});

test("malformed or foreign messages never throw", () => {
  for (const bad of ["", "ping 1", "{", "null", "[]", "42", null, undefined, JSON.stringify({ type: "bot-ready" }), JSON.stringify({ label: "other", type: "bot-ready" })]) {
    assert.equal(parseMessage(bad), null, String(bad));
  }
});
