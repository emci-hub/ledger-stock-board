/** "Why it moved", guardrails and the one-line summary: plain facts from stored closes, never a cause, never a direction call. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
global.window = undefined;
const AS = require("../public/ai-stack.js");
const Hot = require("../public/hot.js");
const WhyMoved = require("../public/why-moved.js");

const daysBetween = (a, b) => Math.round((new Date(b + "T12:00:00Z") - new Date(a + "T12:00:00Z")) / 86400000);
const kindOf = (l) => (/earn/i.test(l) ? "earnings" : "other");
const W = WhyMoved.create({ AS, Hot, kindOf, daysBetween });

/** n closes ending on date `end`, flat at 100 with a small wobble, then last-day move `lastPct` percent */
function chart(n, lastPct, end = "2026-12-18") {
  const close = [], dates = [];
  for (let i = 0; i < n; i++) { close.push(100 + (i % 2 ? 0.4 : -0.4)); }
  close.push(close[n - 1] * (1 + lastPct / 100));
  const d0 = new Date(end + "T12:00:00Z");
  for (let i = 0; i <= n; i++) dates.push(new Date(d0.getTime() - (n - i) * 86400000).toISOString().slice(0, 10));
  return { close, dates };
}

test("AS.signed prints plain signed percents with a real minus and no arrows", () => {
  assert.equal(AS.signed(1.234), "+1.2%");
  assert.equal(AS.signed(-1.234), "\u22121.2%");
  assert.equal(AS.signed(0.02), "0.0%");
  assert.equal(AS.signed(null), "n/a");
  assert.doesNotMatch(AS.signed(2) + AS.signed(-2), /[\u25B2\u25BC]/);
});

test("ANT's one-liner says who it is and why its numbers are thin", () => {
  assert.match(AS.line("ANT"), /Anthropic/);
  assert.match(AS.line("ANT"), /thin/);
});

test("a headline near the move date is shown, dated; an old one is not", () => {
  const ch = chart(80, 3);
  const near = W.why({ ticker: "NVDA" }, ch, { headlines: { NVDA: [{ date: "2026-12-17", title: "Big order announced", source: "Wire" }] }, charts: {} });
  assert.equal(near.kind, "news");
  assert.match(near.text, /Big order announced \(Wire\)/);
  const old = W.why({ ticker: "NVDA" }, ch, { headlines: { NVDA: [{ date: "2026-12-01", title: "Old", source: "Wire" }] }, charts: {} });
  assert.notEqual(old.kind, "news");
  assert.match(old.text, /No company news in our data/);
});

test("no news: moving with the group when the group median agrees and is not flat", () => {
  const charts = {};
  AS.members("chips").forEach((t) => { charts[t] = chart(80, 2.5); });
  charts.NVDA = chart(80, 3);
  const y = W.why({ ticker: "NVDA" }, charts.NVDA, { headlines: {}, charts });
  assert.equal(y.kind, "group");
  assert.match(y.text, /Moving with AI Chips & Memory/);
  assert.match(y.text, /\+2\.5%/);
  assert.doesNotMatch(y.text, /because|caused|due to/i);
});

test("no news and the group went the other way: says so, never claims a cause", () => {
  const charts = {};
  AS.members("chips").forEach((t) => { charts[t] = chart(80, -2); });
  charts.NVDA = chart(80, 3);
  const y = W.why({ ticker: "NVDA" }, charts.NVDA, { headlines: {}, charts });
  assert.equal(y.kind, "own");
  assert.match(y.text, /other way/);
});

test("a tiny move is called a quiet day, and a missing chart is said plainly", () => {
  assert.equal(W.why({ ticker: "NVDA" }, chart(80, 0.2), { headlines: {}, charts: {} }).kind, "quiet");
  assert.equal(W.why({ ticker: "NVDA" }, null, { headlines: {}, charts: {} }).kind, "none");
});

test("earnings note appears only inside 7 days, and only for earnings", () => {
  const card = (lands, label) => ({ events: [{ lands, label }] });
  const e3 = W.earningsNote(card("2026-12-21", "NVDA earnings"), "2026-12-18");
  assert.equal(e3.days, 3);
  assert.equal(e3.head, "Earnings in 3 days.");
  assert.equal(W.earningsNote(card("2026-12-19", "NVDA earnings"), "2026-12-18").head, "Earnings tomorrow.");
  assert.equal(W.earningsNote(card("2026-12-18", "NVDA earnings"), "2026-12-18").head, "Earnings today.");
  assert.equal(W.earningsNote(card("2026-12-30", "NVDA earnings"), "2026-12-18"), null);
  assert.equal(W.earningsNote(card("2026-12-20", "FOMC meeting"), "2026-12-18"), null);
  assert.equal(W.earningsNote(card("2026-12-10", "NVDA earnings"), "2026-12-18"), null);
});

test("wild-swings flag needs the last 10 days to be 1.5x the 60 before, and says nothing about direction", () => {
  const calm = [], wild = [];
  let a = 100, b = 100;
  for (let i = 0; i < 70; i++) { a *= 1 + (i % 2 ? 0.004 : -0.004); b *= 1 + (i % 2 ? 0.004 : -0.004); calm.push(a); wild.push(b); }
  for (let i = 0; i < 10; i++) { a *= 1 + (i % 2 ? 0.004 : -0.004); calm.push(a); b *= 1 + (i % 2 ? 0.02 : -0.02); wild.push(b); }
  assert.equal(W.wildNote({ close: calm }), null);
  const w = W.wildNote({ close: wild });
  assert.ok(w && w.x >= 1.5);
  assert.match(w.text, /Unusually wild swings lately/);
  assert.match(w.text, /not which way/);
  assert.equal(W.wildNote({ close: wild.slice(0, 30) }), null);
});

test("the one-line summary counts up names and names the leading and lagging groups", () => {
  const cards = [], charts = {};
  Object.keys(AS.STOCKS).forEach((t) => {
    const cat = AS.catOf(t).id;
    const pct = cat === "chips" ? 2 : cat === "power" ? -0.8 : 0.5;
    cards.push({ ticker: t }); charts[t] = chart(30, pct);
  });
  const p = W.pack(cards, charts, (d) => d);
  assert.equal(p.n, 39);
  assert.equal(p.up, cards.filter((c) => AS.catOf(c.ticker).id !== "power").length);
  assert.match(p.text, /Chips led \(\+2\.0%\), Power lagged \(\u22120\.8%\)/);
  assert.equal(W.pack([], {}, null), null);
});

test("wiring: Today uses the helpers, the glossary has the new plain terms, and the guardrail wording is the plain fact", () => {
  const js = fs.readFileSync(path.join(__dirname, "..", "public", "today.js"), "utf8");
  assert.match(js, /earningsNote/); assert.match(js, /wildNote/); assert.match(js, /pack\(/);
  assert.match(js, /Option prices usually fall after earnings, even when the stock moves as expected/);
  assert.doesNotMatch(js, /16\.6/);
  assert.doesNotMatch(js, /[\u25B2\u25BC]/);
  const G = require("../public/glossary.js");
  ["form4", "ivCrush", "band68", "iv", "vxn", "expectedMove"].forEach((k) => assert.ok(G.terms[k] && G.terms[k].tip.length < 260, k));
  const html = fs.readFileSync(path.join(__dirname, "..", "public", "today.html"), "utf8");
  assert.match(html, /why-moved\.js/); assert.match(html, /snapshot\.js/);
});
