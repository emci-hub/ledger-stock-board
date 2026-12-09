# Signals pick chart — PLAN (Step 0)

emci's ask: give every Crowd Signal pick on `/signals` a chart like the Stock Desk face card (real price, then
good / messy / bad paths with odds), plus modifiers and plain pros and cons, so family can read the direction at a
glance. Paper only. The coach verdict is NOT YET, so nothing may oversell a pick.

Mockup (sample data, not wired): `docs/plans/signals-chart/mockup.html`, screenshots `mockup-desktop.png`,
`mockup-iphone.png`.

## How it reads (top to bottom on each pick card)
1. Header: ticker, CALL/PUT, contract pill (strike, expiry), verdict pill (tier verdict from the pushed scoreboard;
   none → "Paper only · not proven"), 🧪 SAMPLE when built from samples (PR 63 rule).
2. Three tiles: doubles %, average after costs, most it can lose.
3. **Chart** "Where X has to go, and how past cases ended":
   - Left, REAL: the last 30 daily closes of the stock (pushed with the ticket from emci's PC). No closes → only the
     "now" dot and a note, never a drawn guess.
   - Right, BY EXPIRY (today → expiry date): four shaded zones from the contract math at expiry: doubles
     (strike ± 2 × entry), profit (breakeven → doubles), small loss (strike → breakeven), loses it all (wrong side
     of the strike). Dashed lines for doubles, breakeven, strike.
   - Grey wedge (sub-dial): the move the options market prices in, ±1σ = close × IV × √(days/365).
   - Three dotted paths good / messy / bad from the now dot, each ending in its zone, line width = its chance.
     They point at a zone, not a price target.
4. Legend rows: Good = `odds.double`, Bad = `odds.lose_most`, Messy = 100 − the two. All counted from past cases.
5. Fine print under the chart: counted from N past paper cases, not a forecast; lines are contract math.
6. **What moved this pick** (Desk-style modifiers, each with a source tag):
   setup + what it means `REAL` · track record basis and n `COUNTED` · personality (Mover/Steady, IV rank, implied vs
   real move) `MARKET` · risk tier `COUNTED` · conflict `REAL` · data flags (wide spread, old quote) `DATA`.
7. **Pros and cons**: rule sentences built from ticket fields only (thresholds in config). Never AI-written.
   "Paper test says NOT YET" is always a con while the verdict is not a pass.
8. Existing "Quote and fine print" details stay.

Research basis: broker charts shade profit / loss zones and the expected-move range on the price chart
(OptionsAI chart zones, Robinhood P/L chart, TradingView expected-move bands). Zones beat a single target line for
an option, because the outcome is about which side of breakeven the stock lands, not an exact price.

## Decisions (Claude's recommendations, emci can overrule)
- S1 Chances are only the counted `odds` the ticket carries. Messy = 100 − double − lose_most (arithmetic). No new
  odds are made up.
- S2 Zone lines are at-expiry contract math. The bot sells at 2x sooner, so the legend says "or sold at 2x sooner".
- S3 Path endpoints mark a zone, not a forecast price; the note says so.
- S4 The implied-move wedge is a new number, so it has its own sub-dial (off).
- S5 Pros/cons and modifiers are rules over ticket fields; every threshold lives in config.
- S6 No odds (n = 0) → no paths, no scenario rows; zones and real closes still draw.

## Dials (all default off)
`config/signalsChart.json`: `enabled` (chart, scenarios, modifiers, pros/cons), `impliedCone`, `closesDays` (30),
pros/cons thresholds (spread %, time-value %, …). Env override `CROWD_SIGNAL_CHART=1` for preview.

## Chunks
### Chunk 1 [Opus] — PC side: closes on the ticket
- In scope: `crowd-data` ticket build adds `chart.closes` ([{date, close}], last `closesDays` sessions, from the
  stored underlying closes); sync validation accepts it (optional, bad shape = 400); samples get a made-up walk
  tagged sample.
- Not in scope: page changes.
- Files: `crowd-data/crowd_data/core/specialists.py` (or the ticket builder), `crowd-data/config.yaml`,
  `crowd-data/tests/`, `services/crowdSignals.js`, `services/crowdSignalSamples.js`, `test/crowdSignals.test.js`.
- Done check: `python tools/check.py` (crowd-data) + targeted node test.
- emci checks after merge: next daily run pushes tickets with closes.

### Chunk 2 [Opus] — scenario math behind the dial
- In scope: `lib/signalChart.js` pure functions: zones, three buckets, cone; `config/signalsChart.json`;
  API adds `chart` block per ticket only when the dial is on. Golden tests read thresholds from config.
- Files: `lib/signalChart.js`, `config/signalsChart.json`, `routes/crowdSignals.js`, `test/signalChart.test.js`.
- Done check: `node --test test/signalChart.test.js test/crowdSignals.test.js`.

### Chunk 3 [Sonnet] — the card
- In scope: `public/signal-chart.js` (SVG drawer modelled on `public/stock-chart.js`, re-renders at the card's pixel
  width so phone text stays readable), card order above, modifiers, pros/cons, SAMPLE tags; desktop 1280 and
  iPhone 440 screenshots.
- Files: `public/signal-chart.js`, `public/signals.js`, `public/signals.html`.
- Done check: page loads with samples, no console errors, screenshots attached.
- emci checks after merge: set `enabled` on, open `/signals?sample=1` on phone and desktop.
