/**
 * Crowd Signal preview (dial CROWD_SIGNAL_SHOW_SAMPLES, default off).
 *
 * Serves made-up SAMPLE tickets from data/crowd-signal-samples.json so /signals can be seen and polished
 * before the research PC pushes real runs. Every response built here carries sample: true and the page
 * shows a SAMPLE banner. Samples are never stored in Turso and never mixed with real tickets:
 *   - dial off: never shown
 *   - dial on, no real run yet: samples shown
 *   - dial on, real runs exist: real data shown, samples only with ?sample=1
 * ?look=paused shows the auto-paused look of the same day.
 */
const fs = require("fs");
const path = require("path");

const FILE = path.join(__dirname, "..", "data", "crowd-signal-samples.json");
const ON = new Set(["1", "true", "yes", "on"]);
const LOOKS = new Set(["normal", "paused"]);

function samplesOn(env = process.env) {
  return ON.has(String(env.CROWD_SIGNAL_SHOW_SAMPLES || "").trim().toLowerCase());
}

let cache = null;
function readFile() {
  if (!cache) cache = JSON.parse(fs.readFileSync(FILE, "utf8"));
  return cache;
}

/** Decide from the dial, the query and whether real runs exist. */
function wantSamples(query = {}, hasRealRun = false, env = process.env) {
  if (!samplesOn(env)) return false;
  return !hasRealRun || String(query.sample || "") === "1";
}

/** { run, tickets, look, note } for one look. Deep-copied so callers can't change the cache. */
function sampleData(look = "normal") {
  const doc = readFile();
  const key = LOOKS.has(look) ? look : "normal";
  const l = doc.looks[key];
  return structuredClone({ run: l.run, tickets: [...l.today, ...doc.history], look: key, note: doc.note });
}

/** Sample model scoreboard (with risk tiers + YOLO), used only in sample mode when no real scoreboard exists. */
function sampleScoreboard() {
  return structuredClone(readFile().scoreboard || null);
}

module.exports = { samplesOn, wantSamples, sampleData, sampleScoreboard, LOOKS };
