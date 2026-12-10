# Signals pick chart — HANDOFF

## Status
emci said go (2026-12-10). All three chunks built in this PR.

| Chunk | Status |
|---|---|
| 1 PC closes on ticket [Opus] | done: `chart.closes` (last `signals.chart.closes_days` = 30 real closes); sync validates the shape; samples carry a made-up walk |
| 2 Scenario math + dial [Opus] | done: `lib/signalChart.js`, `config/signalsChart.json`; `/api/signals` adds `view` per open ticket only when the dial is on |
| 3 Card UI [Sonnet] | done: `public/signal-chart.js`, card sections in `public/signals.js`, CSS in `signals.html`; screenshots `live-desktop.png`, `live-iphone.png` |

Checks run: `node --test test/signalChart.test.js test/crowdSignals.test.js` (23 pass), `python crowd-data/check.py` (166 pass).
Local run on Python 3.13, not 3.11.

## What changed in the card (dial on)
Header verdict pill (tier verdict from the pushed scoreboard, else "Paper only · NOT YET") → chart → good / messy / bad rows →
fine print → What moved this pick (REAL / COUNTED / MARKET / DATA tags) → Pros and cons → the existing odds ring, contract
tiles and fine print (unchanged).

## emci checks after merge
1. Render: set `CROWD_SIGNAL_CHART=1` (chart) and, if wanted, `CROWD_SIGNAL_CHART_CONE=1` (grey market-range wedge).
2. Open `/signals?sample=1` on phone and desktop.
3. On the PC: `git pull`, then the next daily run sends 30 closes with each pick. Until then real picks show only today's price dot.

## Later
- Same chart on the YOLO / arena rows (small sparkline version).
- Mark the real outcome on the chart once a ticket closes.
- Move the odds ring under the chart or drop it once the family is used to the chart (it repeats the doubles %).
