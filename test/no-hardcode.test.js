/**
 * Ground rule 2: no fixture ticker or price string in the face-card code.
 */
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "..");
const fixtureDir = path.join(__dirname, "fixtures");
const codeFiles = [
  ...fs.readdirSync(path.join(root, "lib/faceCard")).map((f) => path.join(root, "lib/faceCard", f)),
  path.join(root, "routes/faceCard.js"),
  path.join(root, "routes/deskBoard.js"),
  path.join(root, "services/deskBoard.js"),
].filter((f) => fs.existsSync(f) && f.endsWith(".js"));

function needles() {
  const out = new Set();
  for (const f of fs.readdirSync(fixtureDir)) {
    const fx = JSON.parse(fs.readFileSync(path.join(fixtureDir, f), "utf8"));
    out.add(fx.ticker);
    const walk = (v, key) => {
      if (typeof v === "number" && !/pct|rank|days|delta/i.test(key || "") && v >= 10) out.add(String(v));
      else if (v && typeof v === "object") for (const [k, x] of Object.entries(v)) walk(x, k);
    };
    walk({ price: fx.price, assessment: fx.assessment });
  }
  return [...out].filter(Boolean);
}

test("face-card code holds no fixture ticker or price", () => {
  assert.ok(codeFiles.length > 0);
  const list = needles();
  for (const file of codeFiles) {
    const src = fs.readFileSync(file, "utf8");
    for (const n of list) {
      const re = new RegExp(`(^|[^0-9A-Za-z.])${n.replace(".", "\\.")}([^0-9A-Za-z]|$)`);
      assert.doesNotMatch(src, re, `${path.relative(root, file)} contains "${n}"`);
    }
  }
});
