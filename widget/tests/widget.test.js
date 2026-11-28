const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const { clientUrl, micAllowed } = require("../widget.js");
const source = readFileSync(path.join(__dirname, "..", "widget.js"), "utf8");

test("the client address is the bot address plus /client/", () => {
  assert.equal(clientUrl("http://localhost:7860"), "http://localhost:7860/client/");
  assert.equal(clientUrl("https://bot.example.com/"), "https://bot.example.com/client/");
  assert.equal(clientUrl("https://example.com/voice"), "https://example.com/voice/client/");
});

test("with no address configured the local bot is used", () => {
  assert.equal(clientUrl(undefined), "http://localhost:7860/client/");
  assert.equal(clientUrl(""), "http://localhost:7860/client/");
});

test("addresses that are not http or https are refused", () => {
  for (const bad of ["javascript:alert(1)", "data:text/html,hi", "file:///etc/passwd", "ftp://x", "not a url", "//evil.example"]) {
    assert.equal(clientUrl(bad), null, bad);
  }
});

test("the microphone is only offered on secure pages", () => {
  assert.equal(micAllowed({ protocol: "https:", hostname: "clinic.example" }), true);
  assert.equal(micAllowed({ protocol: "http:", hostname: "localhost" }), true);
  assert.equal(micAllowed({ protocol: "http:", hostname: "127.0.0.1" }), true);
  assert.equal(micAllowed({ protocol: "http:", hostname: "clinic.example" }), false);
});

test("the widget never turns text into HTML", () => {
  assert.doesNotMatch(source, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(/);
});

test("the widget keeps its names to itself and loads as a classic script", () => {
  assert.doesNotMatch(source, /^export |^import /m, "an ES module cannot be embedded with a plain script tag");
  assert.match(source, /^\(function \(\) \{/m, "wrapped so it cannot clash with the host page's names");
  assert.match(source, /allow = "microphone/);
});
