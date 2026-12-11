# Magnitude trial (pre-registered 2026-12-11, before any result)

Question (emci): the direction of an event is often the same across companies but the size differs. Does conditioning on company group (layer, size, pre-event volatility) shrink the spread of the day-5 move?

**Rules, all frozen in `crowd-data/config.yaml` `driver_lab.magnitude` in the same commit as this file:**
- Outcome: signed day 0..5 move vs the market (SPY), in %. Day 20 shown beside it.
- Two sides: good (tier good) and bad (confirmed + watch). Era: AI race (from 2022-11-30) only.
- Groups: layer (AI Complex Map, 12 layers) x size (market cap < $10B / $10-100B / > $100B, SEC cover-page shares x close before Day 0) x pre-event volatility (20-session realized vol, terciles cut on events up to 2024-12-31). Fall back (layer x size, layer, whole side) when a group has fewer than 8 train events.
- Train: events up to 2024-12-31 (cases for a test event must have closed 32 days before it). Test: events from 2025-01-01. Residual = outcome minus the train group median.
- Score: IQR of the residual divided by IQR of the raw outcome on the test events. <= 0.75 GREEN, <= 0.95 YELLOW, otherwise RED. Fewer than 60 test events = YELLOW "too few", never GREEN.
- Direction: share of test events that move the way the group median points, with a Wilson band; reported, not gated.
- Also reported (descriptive): momentum into the event, beta to SMH, founder-led flag (hand-mapped, editable), relatedness-weighted similar cases (weights frozen), spillover capture per linked name (|x0| >= 2, correlation >= 0.6 over 120 sessions, >= 8 events).
- CEO-surprise-exit proof: all AI-race CEO surprise exits, the same IQR before vs after, in-sample group medians (too few for a split), labelled descriptive.
- Parked: valuation (needs trailing-12-month XBRL), positioning (no free source), analyst and headline emotion (Finnhub key).
- Changing any setting after seeing a score is a new pre-registered trial. No tuning of the RED timeline models.

## Amendment 1 (2026-12-11, before any magnitude or graph result was read)
- Universe: the app shows only the AI tech complex (config `driver_lab.universe`). Hide only; data and exam anchors stay.
- Relationship graph v1 (config `driver_lab.graph`): hand-mapped edges with a status (verified / reported / unverified) plus SEC 10-K links; only verified, reported and SEC edges feed similar-case weights (`related.w_graph` 0.9). Unverified edges are measured as hypotheses only.
- Per edge, measured from price history: source events (|Day 0 move| >= 2x normal), the target's move at lags -1..+3, same-direction share with a Wilson band, capture ratio. Edge numbers show at 8+ source events, GREEN at 30+ and a band excluding 50%.
- Quick proofs: CEO-exit spread before vs after grouping (already frozen above) and NVDA -> MU / ORCL / AVGO spillover.
- Background facts: every one carries a live source and a date or is marked unverified (`calendars/universe_corrections.csv`, `calendars/universe_anchors.csv`). Anthropic is public (ANT, since 2026-11-19), so it is a traded node; the Oracle-Anthropic edge has no source and is excluded.
- The first PC run of the magnitude layer (dae9a8a) was in progress when these rules were added; its related-cone numbers are superseded by the re-run with `w_graph`.

## Amendment 2 (2026-12-11, before any graph result was read)
- Per edge the follower is measured vs SPY (primary) and vs SMH (sector-adjusted), event-day windows only, lags -1..+3, with the sign (positive = moves with the source, negative = rotation) and capture, split by source direction (down vs up) and by regime block (inside vs outside).
- Spillover layer: follower-day contribution = source dose x edge capture x decay (2 sessions for good, 5 for bad, 10-session horizon, capped at 1.5); only sourced edges with 8+ measured events. It is a display layer on the heatmap and does NOT enter any model (a model change would be a new trial).
- Sharp-drop sample: NVDA Day 0 <= -3x normal -> MU, ORCL, AVGO, ANT. ANT has under 60 listed sessions and is marked thin.

## Amendment 3 (2026-12-11, before any cell-model result)
- One ticker-day cell table holds every factor (dose, category/grade pools, novelty, decay/stacking, anchors and chain step, mood, IV/put-call, volume, earnings surprise, sector/macro regime, layer/size/jumpiness/run-up/beta/key-person, graph spillover, similar-case cone median). The integration audit reports, per factor, linked yes/no, coverage of AI-race ticker-days, source, colour and the join made or why parked.
- Trial 4 (`timeline_model.cells`): trial 1's model plus the cell features above and three frozen interactions, read ONLY from that table. Same split, embargo, baselines, bootstrap and gate as trial 1; quick test first (NVDA, AMD, SMCI), full run only if the quick test is not RED. Paper only, never default; a RED result stays on the map as is.
- Parked as inputs: valuation, positioning, crowd/analyst/sentiment (no free source yet), signal vs options (an output).

## Amendment 4 (2026-12-11, written after the first graph run showed only 8 NVDA reader events of 2x normal or more; disclosed: the direction numbers of that run had been read)
- Why: with 8 source events (3 down, 2 sharp drops, none inside a regime block) the NVDA proof pairs and every split were too thin to answer anything.
- Rule added (config `graph.move_days`): a SECOND source set per edge = any AI-race-era day the source moved 2x its own normal or more against the market, reader event or not. All the same measures, splits and gates apply; the reader-event set stays as the strict one. No threshold of the first run was changed.
- Most recent big events (propagation list) no longer need to fall in the last 40 days: the latest 12 across all sources are shown.
- Universe audit corrections added from live sources: Juniper (JNPR) acquired by HPE 2025-07-02; Qorvo (QRVO) combined into Skyworks (SWKS survives) 2026-10-05; Pure Storage renamed Everpure, ticker PSTG to P on NYSE from 2026-04-17. The exam config is not touched (hide only).

## Amendment 5 (2026-12-11, after the first graph and trial 4 results)
- Result read: against the market, 11 of 14 measured edges looked positive (competitors too: NVDA with AVGO and AMD), which is common chip-sector movement. Display rule added (no earlier setting changed): an edge is marked `beyond_sector` only when it is still positive against SMH; map row 14e is GREEN only if a green edge is beyond the sector.
- Trial 4 (unified cell table) was RED on the quick test and worse than trials 1 and 2; no setting was changed. Full run parked as pre-registered.
- Audit display fix: the company-layer row said "not linked" because the layer dummies were checked on the raw table; the model did use them.
