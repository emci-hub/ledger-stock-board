/**
 * Older pages on the shared UI kit (docs/plans/kit-older-pages/PLAN.md).
 * Display-only checks: each page loads the kit + glossary, the family board does not,
 * and every glossary key the pages ask for exists (a typo would silently drop an ⓘ).
 */
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const G = require("../public/glossary.js");

const PUB = path.join(__dirname, "..", "public");
const read = (f) => fs.readFileSync(path.join(PUB, f), "utf8");
const BRIDGED = ["index.html", "watchlist.html", "lab.html", "accounts.html", "account.html"];

test("older pages load the UI kit, the bridge and the glossary", () => {
  for (const page of BRIDGED) {
    const html = read(page);
    assert.match(html, /href="\/ui-kit\.css"/, page);
    assert.match(html, /href="\/kit-bridge\.css"/, page);
    assert.match(html, /<body class="kit-bridge">/, page);
    assert.match(html, /src="\/glossary\.js"/, page);
    assert.match(html, /src="\/kit-bridge\.js"/, page);
    assert.ok(html.indexOf("/theme.css") < html.indexOf("/kit-bridge.css"), `${page}: bridge loads after theme`);
  }
  assert.match(read("stock.html"), /src="\/glossary\.js"/);
});

test("the family board is untouched by the bridge", () => {
  const board = read("board.html");
  assert.doesNotMatch(board, /kit-bridge|glossary\.js/);
});

test("every bridge rule is scoped to body.kit-bridge", () => {
  const css = read("kit-bridge.css").replace(/\/\*[\s\S]*?\*\//g, "");
  const selectors = css
    .replace(/@media[^{]+\{/g, "")
    .split("}")
    .map((block) => block.split("{")[0].trim())
    .filter(Boolean);
  for (const sel of selectors) {
    for (const part of sel.split(",")) assert.match(part.trim(), /^body\.kit-bridge\b/, part);
  }
});

test("every glossary key the pages use exists", () => {
  const files = ["index.html", "lab.html", "lab.js", "overview.js", "watchlist.js", "practice-detail.js", "stock.js"];
  const keys = new Set();
  for (const f of files) {
    const src = read(f);
    for (const m of src.matchAll(/data-gloss="([A-Za-z0-9]+)"/g)) keys.add(m[1]);
    for (const m of src.matchAll(/kit(?:Gloss|Tip)\([^)]*?"([A-Za-z0-9]+)"\)/g)) keys.add(m[1]);
    for (const m of src.matchAll(/\bgloss: "([A-Za-z0-9]+)"/g)) keys.add(m[1]);
    for (const m of src.matchAll(/glossTip\("([A-Za-z0-9]+)"\)/g)) keys.add(m[1]);
    for (const m of src.matchAll(/\bg\("([A-Za-z0-9]+)"\)/g)) keys.add(m[1]);
  }
  const statKeys = read("lab.js").matchAll(/,\s*"([a-zA-Z]+)"\s*\)/g);
  for (const m of statKeys) keys.add(m[1]);
  assert.ok(keys.size > 20, `found ${keys.size} keys`);
  for (const k of keys) assert.ok(G.terms[k], `glossary has no "${k}"`);
  assert.equal(G.tipFor("no-such-key"), "");
});

test("rule-like page terms carry no thresholds (worked examples in points / volX are fine)", () => {
  const added = ["benchmark", "closedTrades", "judging", "roic", "netDebt", "caseScore", "playBoxes", "grade", "score"];
  for (const k of added) assert.doesNotMatch(G.terms[k].tip + G.terms[k].plain, /\d/, k);
});
