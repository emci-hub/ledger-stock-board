const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const path = require("node:path");

const src = fs.readFileSync(path.join(__dirname, "..", "public", "signals.js"), "utf8");

test("/signals never draws a CALL/PUT pill as a direction call (emci 2026-12-17)", () => {
  assert.ok(src.includes("Big move likely"), "pill says big move likely, 50/50");
  assert.ok(!src.includes("is-call") && !src.includes("is-put"), "no green/red direction classes");
  assert.ok(!src.includes("a bet the stock goes up") && !src.includes("a bet the stock goes down"), "no direction tooltips");
});

test("/signals dedupes tickets by ticker, day, specialist, strategy and origin", () => {
  assert.ok(/dedupeTickets\(data\.tickets\)/.test(src));
  const m = src.match(/const dedupeTickets = [\s\S]*?\n  \};/);
  assert.ok(m, "dedupe helper found");
  const dedupe = new Function(`${m[0]}; return dedupeTickets;`)();
  const a = { ticker: "NVDA", signal_date: "2026-12-16", specialist: "s", strategy: "x" };
  const out = dedupe([a, { ...a }, { ...a, ticker: "AMD" }, { ...a, origin: "test" }]);
  assert.strictEqual(out.length, 3);
});
