#!/usr/bin/env node
/* Real-data check of the swing band: node scripts/bandReport.js <path to event_cards.json> [out.md]
   Runs the same bandEval the Stock page runs, on every stored price chart, and prints per-stock and pooled results on the untouched last 30%.
   Nothing is fitted here that the page does not fit; read-only. */
const fs = require("fs"), vm = require("vm"), path = require("path");
const src = path.join(__dirname, "..", "public", "event-chart.js");
const win = {}; vm.runInNewContext(fs.readFileSync(src, "utf8"), { window: win, document: {}, Math, Date });
const EC = win.EventChart;
const file = process.argv[2]; if (!file) { console.error("usage: node scripts/bandReport.js event_cards.json [out.md]"); process.exit(2); }
const doc = JSON.parse(fs.readFileSync(file, "utf8")), charts = doc.charts || (doc.today && doc.today.charts) || {};
const rows = [];
Object.keys(charts).sort().forEach((t) => {
  const ch = charts[t]; if (!ch || !ch.close || ch.close.length < 200) return;
  const last = ch.dates[ch.dates.length - 1];
  const earn = (ch.anchors || []).filter((a) => a.kind === "earnings" && a.date <= last).map((a) => a.date);
  const r = EC.bandEval(ch.close, ch.dates, earn); if (!r.enough) return;
  rows.push({ t, n: r.n, method: r.method, gain: r.gain, cover: r.test.cover, coverFlat: r.base.cover, mult: r.mult, nEv: r.nEv, ewmaGain: 1 - r.cmp.ewma.is / r.cmp.flat60.is, blendGain: 1 - r.cmp.blend.is / r.cmp.flat60.is });
});
const avg = (k) => rows.reduce((p, x) => p + x[k], 0) / rows.length;
const pct = (x) => (x * 100).toFixed(1) + "%";
let md = "# Swing band, real-data check\n\nSame code as the Stock page. 'gain' = interval score vs the plain 60-day band on each stock's untouched last 30% of windows (positive = better, never used to choose).\n\n| Stock | windows | method | gain vs plain | coverage (aim 68%) | earnings stretch |\n|---|---|---|---|---|---|\n";
rows.forEach((x) => { md += `| ${x.t} | ${x.n} | ${x.method} | ${pct(x.gain)} | ${pct(x.cover)} | ${x.mult > 1 ? x.mult.toFixed(2) + "x (" + x.nEv + " dates)" : "none"} |\n`; });
md += `\n**${rows.length} stocks.** Chosen method: ${["flat60", "ewma", "blend"].map((m) => m + " " + rows.filter((x) => x.method === m).length).join(", ")}. Average gain of the chosen band ${pct(avg("gain"))}; if EWMA were used everywhere ${pct(avg("ewmaGain"))}; blend everywhere ${pct(avg("blendGain"))}. Average held-out coverage ${pct(avg("cover"))} (plain band ${pct(avg("coverFlat"))}).\n`;
if (process.argv[3]) fs.writeFileSync(process.argv[3], md); console.log(md);
