# PLAN: Crowd Signal bulk PR (Step 0)
Reference: CONSTITUTION.md (same folder). Status: **plan only, waiting for emci's "go"**. One draft PR, built one chunk per session.

## Assessment (what exists, from the repo)
- `crowd-data/` has the store, features, model suite, tiers, scoreboard, event decay, timeline model, magnitude, graph, universe, day cells, talk sources, story chains, case paths, event tickets (`event_tickets.py`, paper CALL/PUT/NO TRADE already defined, not default).
- `/signals` live (paper picks, tiers, scoreboard) and `/events` (Event Desk).
- Gaps vs the Constitution: no real forward bid/ask ledger, no per-model bankroll/bust/challenger seats, no promotion/rollback logic, no NO-TRADE grading ledger, no trade card with strike/expiry/exit, valuation parked, source checks for put/call and crowd data open.
- Conflict to settle (Constitution wins, per emci): the workflow rule "number changes ship behind a dial, default off" is replaced for this work by rule 9. Existing dials (`timeline_model.*`, `driver_lab.*`, `event_tickets.replace_default=false`) stay as they are and are not flipped silently.

## Chunks (model tags per emci-workflow)
Each chunk: In scope / Not in scope / Files / Done check / emci checks after merge. Each runs the fast check once, pushes once, updates HANDOFF.md, stops.

**C1 [Opus] Option snapshot + ledger schema.** In: Yahoo chain snapshot script (`crowd-data/crowd_data/chain_snapshot.py`), filters + limits in config, append-only paper ledger tables (trades, snapshots, no-trade grades, bankrolls, model seats, promotions), tests. Not in: any trading decision. Rate limit: 1 pull per ticker per day, 2 s gap, limits in config before first pull. Done: golden tests for filters and ledger append-only.
**C2 [Opus] Factor completion audit.** In: for each of relationships/spillover, valuation, anchors/cones, put/call, crowd source: verified search for a free source, retrieval date, linked yes/no, parked with reason if none. Company facts verified live with source + date. Not in: new layers beyond the list. Done: factor register (`reports/factor_register.md` + config) where every factor is linked or parked.
**C3 [Opus] Seed model.** In: one day-cell training table as the seed (not a backfill); seed model + 2+ shadow challengers; calibration measure. Not in: tuning on test data; any update from history after seeding. Done: seed frozen with hash.
**C4 [Opus] Paper trader.** In: CALL/PUT/NO TRADE decision, strike/expiry choice (covers event + reaction), sizing from all factors, costs at bid/ask + fees, sell-on-double, log-before-outcome, NO TRADE graded vs actual move. Done: replay tests on stored snapshots.
**C5 [Opus] Bankroll, bust, promotion, rollback.** In: fixed bankroll per model, rebuys, bust retires model and next challenger takes the seat with a fresh bankroll, auto-promotion at 50+ closed trades and 4+ weeks if P&L after costs and calibration both beat live, rollback, full log. Thresholds in config, not code. Done: state-machine tests incl. bust and rollback.
**C6 [Sonnet] Trade card + scoreboard.** In: daily trade card and per-model scoreboard on `/signals` (owner-gated as today), plain English, "unavailable" when missing. Done: preview screenshot.
**C7 [Opus] Pre-registration + schedule.** In: pre-registration doc for the one retest ~Jan 8 (fail = parked), daily PC run script wiring the snapshot + trader. Scheduled task registration is **a needs-a-yes item** (still parked); no PC schedule without emci's yes.

## Approved protected-file changes
None requested.

## Open items for emci
- Yes needed to register the daily PC task (C7).
- Yahoo terms are gray for stored data: personal paper use, nothing redistributed (emci approved the source 2026-12-13).
- Free data only; no long/disk-heavy PC download without asking first (pilot first).

## Done check for the whole PR
Every factor linked or parked; ledger append-only; no number tuned on test data; Jan 8 retest pre-registered before it runs.
