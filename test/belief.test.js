const { test } = require("node:test"); const assert = require("node:assert/strict");
const B = require("../public/belief.js"), fs = require("node:fs"), path = require("node:path");
const b = { blind_auc: 0.498, by_ticker: { NVDA: { p_up: 0.54, lo: 0.48, hi: 0.6, base_rate: 0.53, own_rate: 0.56 } }, scoreboard: { graded: 0, bar: { independent_needed: 100 } } };
test("the card says in plain words what the number is, where it comes from and what the model adds", () => {
  const w = B.words(b, "NVDA");
  assert.equal(w.big, "Up 54%"); assert.match(w.means, /five-day stretches/); assert.match(w.where, /base rate/); assert.match(w.model, /AUC 0\.498/); assert.match(w.model, /\+1 point over/);
  assert.match(w.beta, /Beta/); assert.equal(B.words(b, "ZZZ"), null);
});
test("the live record with nothing graded says so; with data it compares to always-up, not only a coin", () => {
  assert.match(B.recordLines(b.scoreboard)[0], /0 graded/);
  const L = B.recordLines({ graded: 120, independent: 60, bar: { independent_needed: 100 }, hit_rate: .55, hit_ci: [.46, .64], always_up_rate: .54, skill_vs_base: -0.002, calibration: [{ said: "50-55%", n: 80, went_up: .53 }] }).join(" ");
  assert.match(L, /every time/); assert.match(L, /base-rate guess/); assert.match(L, /50-55%/);
});
test("no arrow, no HTML injection, only textContent", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "belief.js"), "utf8");
  assert.ok(!/innerHTML|[\u25B2\u25BC\u2191\u2193]/.test(js));
  assert.ok(js.includes("40\\u201360%"));
});
test("pages load the card and keep Direction honest", () => {
  const r = (f) => fs.readFileSync(path.join(__dirname, "..", "public", f), "utf8");
  assert.ok(r("stock.html").includes("/belief.js") && r("stock.html").includes('id="ev-belief"') && r("today.html").includes("/belief.js"));
  assert.ok(r("stock-page.js").includes("Belief.card") && r("today.js").includes("Belief.board"));
});
