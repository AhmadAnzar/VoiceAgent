// Guards on how the dashboard is built: safe DOM use, complete imports, and a strict page policy.
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import test from "node:test";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const jsDir = root + "js/";
const modules = Object.fromEntries(
  readdirSync(jsDir).filter((f) => f.endsWith(".js")).map((f) => [f.replace(/\.js$/, ""), readFileSync(jsDir + f, "utf8")]),
);
const html = readFileSync(root + "index.html", "utf8");

// Remove comments and string contents, so a word inside a message is not mistaken for code.
const code = (src) => src
  .replace(/\/\*[\s\S]*?\*\//g, "")
  .replace(/\/\/[^\n]*/g, "")
  .replace(/"(?:\\.|[^"\\\n])*"/g, '""')
  .replace(/'(?:\\.|[^'\\\n])*'/g, "''");

test("there are modules to check", () => {
  assert.ok(Object.keys(modules).length >= 10);
});

test("no module uses an API that turns text into HTML or code", () => {
  const forbidden = [/\binnerHTML\b/, /\bouterHTML\b/, /\binsertAdjacentHTML\b/, /\bdocument\.write\b/, /\beval\s*\(/, /\bnew Function\b/, /\bsetTimeout\s*\(\s*["'`]/];
  for (const [name, src] of Object.entries(modules)) {
    for (const pattern of forbidden) {
      assert.ok(!pattern.test(code(src)), `${name}.js uses ${pattern}`);
    }
  }
});

test("every module imports what it uses from the other modules", () => {
  const exportsOf = {};
  for (const [name, src] of Object.entries(modules)) {
    for (const m of src.matchAll(/^export (?:async )?(?:function|const|let|var) ([\w$]+)/gm)) {
      (exportsOf[m[1]] ??= []).push(name);
    }
  }
  // Names that look like uses but are not: method names inside an object, and a parameter called state.
  const allowed = { render: ["askCancel", "askUnblock", "markCallbackDone", "openAnswer"], ui: ["state"] };
  const problems = [];
  for (const [name, src] of Object.entries(modules)) {
    const body = code(src);
    const imported = new Set();
    for (const m of src.matchAll(/import\s*\{([^}]*)\}\s*from/g)) {
      m[1].split(",").map((s) => s.trim().split(" as ").pop()).filter(Boolean).forEach((s) => imported.add(s));
    }
    const local = new Set([...body.matchAll(/^(?:export )?(?:async )?(?:function|const|let|var) ([\w$]+)/gm)].map((m) => m[1]));
    for (const [symbol, owners] of Object.entries(exportsOf)) {
      if (owners.includes(name) || imported.has(symbol) || local.has(symbol) || (allowed[name] || []).includes(symbol)) continue;
      const pattern = symbol === "$" ? /(?<![\w$.])\$\(/ : new RegExp(`(?<![\\w$.])${symbol.replace(/\$/g, "\\$")}(?![\\w$])`);
      if (pattern.test(body)) problems.push(`${name}.js uses ${symbol} (from ${owners}) without importing it`);
    }
  }
  assert.deepEqual(problems, []);
});

test("every import path points at a module that exists", () => {
  for (const [name, src] of Object.entries(modules)) {
    for (const m of src.matchAll(/from\s+"\.\/([\w-]+)\.js"/g)) {
      assert.ok(m[1] in modules, `${name}.js imports ./${m[1]}.js which does not exist`);
    }
  }
});

test("the page sets a strict content security policy", () => {
  const policy = html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/)?.[1] ?? "";
  assert.match(policy, /default-src 'none'/);
  assert.match(policy, /script-src 'self'/);
  assert.match(policy, /style-src 'self'/);
  assert.doesNotMatch(policy, /unsafe-inline|unsafe-eval/, "the policy must not allow inline code");
});

test("the page has no inline scripts, styles or event handlers", () => {
  assert.doesNotMatch(html, /<script(?![^>]*\bsrc=)[^>]*>/, "an inline <script>");
  assert.doesNotMatch(html, /<style[\s>]/, "an inline <style>");
  assert.doesNotMatch(html, /\sstyle="/, "an inline style attribute");
  assert.doesNotMatch(html, /\son[a-z]+="/i, "an inline event handler such as onclick");
});

test("the page loads its code as one ES module", () => {
  assert.match(html, /<script type="module" src="js\/app\.js"><\/script>/);
  assert.match(html, /<link rel="stylesheet" href="css\/styles\.css">/);
});
