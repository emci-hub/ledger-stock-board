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
