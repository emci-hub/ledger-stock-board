const { test } = require("node:test"); const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process"); const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
test("band report runs on a stored-chart file and prints the pooled line", () => {
  let s = 7; const u = () => { s = (s * 1664525 + 1013904223) >>> 0; return (s + 0.5) / 4294967296; };
  const dates = [], close = [100]; let d = new Date("2023-01-02T12:00:00Z");
  while (dates.length < 600) { if (d.getUTCDay() % 6) dates.push(d.toISOString().slice(0, 10)); d = new Date(d.getTime() + 86400000); }
  for (let i = 1; i < 600; i++) close.push(close[i - 1] * Math.exp(0.015 * Math.sqrt(-2 * Math.log(u())) * Math.cos(6.2832 * u())));
  const f = path.join(os.tmpdir(), "bandreport-test.json"); fs.writeFileSync(f, JSON.stringify({ charts: { AAA: { dates, close, anchors: [{ kind: "earnings", date: dates[100] }] } } }));
  const out = execFileSync("node", [path.join(__dirname, "..", "scripts", "bandReport.js"), f], { encoding: "utf8" });
  assert.match(out, /\*\*1 stocks\.\*\*/); assert.match(out, /\| AAA \|/);
});
