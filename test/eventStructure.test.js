/** Board structure section: page has the slot, the renderer exists, and it never prints a trade call or forces a sign on a binary anchor. */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const html = fs.readFileSync(path.join(__dirname, "..", "public", "events.html"), "utf8");
const js = fs.readFileSync(path.join(__dirname, "..", "public", "events.js"), "utf8");

test("events page has a structure slot and renders it from doc.structure", () => {
  assert.match(html, /id="structure"/);
  assert.match(js, /function renderStructure\(d\)/);
  assert.match(js, /renderStructure\(doc\.structure\)/);
});

test("structure text says no trade call and shows binary anchors as direction unknown", () => {
  assert.match(js, /No trade call/);
  assert.match(js, /binary, direction unknown/);
});

test("python writes the structure document the page reads", () => {
  const py = fs.readFileSync(path.join(__dirname, "..", "crowd-data", "driver_lab.py"), "utf8");
  assert.match(py, /league_structure\.json/);
  assert.match(py, /doc_out\["structure"\]/);
});

test("timeline renderer shows event lines and the stacked range, never a pick", () => {
  assert.match(js, /function renderTimeline\(box, tl\)/);
  assert.match(js, /the call is yours/);
  assert.match(js, /Stacked, next/);
  assert.match(js, /WAIT DAYS/);
});
