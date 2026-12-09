/**
 * Stock Desk Phase 4 — the board: four published drivers, reason chips,
 * stamped re-sorts, WATCHING/RESOLVED protection, hot-row cap.
 * Golden: Part 2 §5 board line (NVDA #1 with chips, TSLA × SpaceX #2 in FOUND).
 */
const { test } = require("node:test");
const assert = require("node:assert/strict");

const { buildBoard, BOARD } = require("../lib/faceCard/board");
const nvda = require("./fixtures/nvda.json");
const tsla = require("./fixtures/tsla.json");
const zzzt = require("./fixtures/zzzt.json");

const clone = (x) => JSON.parse(JSON.stringify(x));
const at = (fx) => new Date(fx._now);
const entry = (rec, extra = {}) => ({ record: rec, now: at(rec._now ? rec : nvda), sample: true, price: rec.price || null, ...extra });

test("golden board: NVDA #1 with its chips, TSLA #2 in FOUND with no pricing rows", () => {
  const b = buildBoard([entry(tsla), entry(nvda)], { now: at(nvda) });
  assert.deepEqual(b.order, ["NVDA", "TSLA"]);
  const [n, t] = b.hot;
  assert.equal(n.rank, nvda.expect.boardRank);
  assert.deepEqual(n.chips.map((c) => c.text), nvda.expect.boardChips);
  assert.equal(n.nextGate.name, nvda.expect.nextGate);
  assert.equal(n.nextGate.days, nvda.expect.daysToGate);
  assert.equal(n.nextGate.confirmed, true);
  assert.equal(n.zone.position, "in");
  assert.equal(n.zone.low, nvda.assessment.trough);
  assert.equal(n.zone.high, nvda.assessment.anchor);
  assert.equal(n.topPro.text, nvda.display.pros[0].text);
  assert.equal(n.topCon.text, nvda.display.cons[0].text);

  assert.equal(t.rank, tsla.expect.boardRank);
  assert.deepEqual(t.chips.map((c) => c.text), tsla.expect.boardChips);
  assert.equal(t.found, true);
  for (const k of ["price", "zone", "topPro", "topCon", "tier", "playType"]) assert.equal(k in t, false, `FOUND card has ${k}`);
});

test("every chip names one of the four published drivers", () => {
  const b = buildBoard([entry(nvda), entry(tsla), entry(zzzt)], { now: at(nvda) });
  for (const c of [...b.hot, ...b.digest]) for (const chip of c.chips) assert.ok(BOARD.drivers.includes(chip.driver), chip.driver);
  assert.equal(BOARD.drivers.length, 4);
});

test("board places cards under their states in canonical order", () => {
  const b = buildBoard([entry(nvda), entry(tsla), entry(zzzt)], { now: at(nvda) });
  assert.deepEqual(b.sections.map((s) => s.state), ["FOUND", "ASSESSING", "WATCHING", "RESOLVED"]);
  assert.deepEqual(b.sections.find((s) => s.state === "WATCHING").cards.map((c) => c.ticker), ["NVDA"]);
});

test("a missing play type prints unknown, never a default", () => {
  const b = buildBoard([entry(nvda)], { now: at(nvda) });
  assert.equal(b.hot[0].playType, "unknown");
});

test("first sort and every change are stamped with a reason; no change = no stamp", () => {
  const now = at(nvda);
  const first = buildBoard([entry(nvda), entry(tsla)], { now });
  assert.equal(first.changed, true);
  assert.match(first.reason, /NVDA added at #1/);
  const previous = { order: first.order, snap: first.snap, sortedAt: first.computedAt };
  const again = buildBoard([entry(nvda), entry(tsla)], { now, previous });
  assert.equal(again.changed, false);
  assert.equal(again.reason, null);
});

test("a headline never re-ranks WATCHING; it does re-rank FOUND/ASSESSING", () => {
  const now = at(nvda);
  // Start: an ASSESSING card above a WATCHING card with no lit drivers.
  const watch = clone(nvda);
  watch.ticker = "WWW";
  watch.gates = [];
  watch.materialNews = [];
  watch.price = { ...watch.price, value: watch.assessment.anchor + 50 }; // outside the zone
  const assess = clone(zzzt);
  assess.ticker = "AAA";
  const prev = buildBoard([entry(watch), entry(assess, { now })], { now });
  const previous = { order: prev.order, snap: prev.snap, sortedAt: prev.computedAt };
  const wasRank = prev.order.indexOf("WWW");

  // Material news lands on the WATCHING stock: chip shows, position holds.
  const watch2 = clone(watch);
  watch2.materialNews = [{ date: "2026-12-01", headline: "headline" }];
  const after = buildBoard([entry(watch2), entry(assess, { now })], { now, previous });
  assert.equal(after.order.indexOf("WWW"), wasRank);
  const card = [...after.hot, ...after.digest].find((c) => c.ticker === "WWW");
  assert.equal(card.held, true);
  assert.ok(card.chips.some((c) => c.driver === BOARD.drivers[2]));

  // Same headline on an unprotected (FOUND) stock moves it.
  const found = clone(tsla);
  found.ticker = "FFF";
  const p2 = buildBoard([entry(found), entry(assess, { now })], { now });
  const fprev = { order: p2.order, snap: p2.snap, sortedAt: p2.computedAt };
  const f2 = clone(found);
  f2.materialNews = [{ date: "2026-12-01", headline: "headline" }];
  f2.gates = [{ name: "vote", date: "2026-12-02", confirmed: true }];
  const moved = buildBoard([entry(f2), entry(assess, { now })], { now, previous: fprev });
  assert.ok(moved.order.indexOf("FFF") < p2.order.indexOf("FFF"));
  assert.equal(moved.changed, true);
});

test("a protected card moves on a state change and names it in the stamp", () => {
  const now = at(nvda);
  const w = clone(nvda);
  w.gates = [];
  w.materialNews = [];
  w.price = { ...w.price, value: w.assessment.anchor + 50 };
  const other = clone(zzzt);
  const prev = buildBoard([entry(w), entry(other, { now })], { now });
  const previous = { order: prev.order, snap: prev.snap, sortedAt: prev.computedAt };
  assert.equal(prev.order[0], "ZZZT");
  const r = clone(w);
  r.state = "RESOLVED";
  r.stateSince = "2026-12-01";
  r.materialNews = [{ date: "2026-12-01", headline: "resolved" }];
  const b = buildBoard([entry(r), entry(other, { now })], { now, previous });
  assert.equal(b.order[0], "NVDA");
  assert.match(b.reason, /state change to RESOLVED/);
});

test("price entering a zone is an event chip; being inside is a state chip", () => {
  const now = at(nvda);
  const inside = buildBoard([entry(nvda)], { now });
  assert.ok(inside.hot[0].chips.some((c) => c.text === `in ${BOARD.storyZoneName}`));
  const entered = buildBoard([entry(nvda, { prevClose: nvda.assessment.anchor + 1 })], { now });
  assert.ok(entered.hot[0].chips.some((c) => c.text === `entered ${BOARD.storyZoneName}`));
});

test("hot row is capped; overflow goes to the digest", () => {
  const now = at(nvda);
  const many = [];
  for (let i = 0; i < BOARD.hotRowMax + 3; i += 1) {
    const r = clone(tsla);
    r.ticker = `T${String.fromCharCode(65 + i)}`;
    many.push(entry(r));
  }
  const b = buildBoard(many, { now });
  assert.equal(b.hot.length, BOARD.hotRowMax);
  assert.equal(b.digest.length, 3);
  assert.equal(b.digest[0].rank, BOARD.hotRowMax + 1);
});

test("equal lit drivers: soonest gate wins, no weights", () => {
  const now = at(nvda);
  const a = clone(tsla);
  a.ticker = "AAA";
  a.gates = [{ name: "g", date: "2026-12-06", confirmed: false }];
  const b2 = clone(tsla);
  b2.ticker = "BBB";
  b2.gates = [{ name: "g", date: "2026-12-03", confirmed: false }];
  const b = buildBoard([entry(a), entry(b2)], { now });
  assert.deepEqual(b.order, ["BBB", "AAA"]);
});
