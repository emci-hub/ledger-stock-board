# Factor register (C2, 2026-12-13)
Source of truth is `crowd-data/config.yaml` `paper_desk.factors` (a test fails if any factor is neither linked nor parked with a reason). Existing audit rows: `crowd_data/day_cells.py` FACTORS.

## Linked
Dose/category/novelty/decay, earnings anchors, chain steps, IV fear, volume, surprise/regime/layer/size/vol/beta (all already in the day-cell table).
- **Relationships / spillover (yellow):** hand-mapped edges with 10-K links, measured from prices. Stays yellow: hand-mapped.
- **Anchors / cones (yellow):** cone only from 5+ closed similar cases, "thin" below 30. Stays yellow by design.
- **Put/call (yellow, new):** the old store has no volume. Daily Yahoo snapshots (C1) carry volume; `valuation.live_put_call` builds the ratio from the ledger. It joins a ticker's cells only after `min_days` (60) of snapshots.
- **Valuation (yellow, new):** `crowd_data/valuation.py` builds trailing-12-month revenue and income point-in-time from SEC XBRL companyconcept (small JSON per concept per ticker, 5 req/s, SEC limit is 10/s). Q4 = fiscal year minus Q1-Q3; fewer than 4 quarters or a loss = "unavailable". The first live pull is a few hundred small calls, done on the PC in C7.

## Parked (searched 2026-12-13, never blocks)
- Crowd / Reddit sentiment: ApeWisdom forward-only and its terms could not be verified; StockTwits terms forbid this use.
- Short interest: FINRA twice-monthly CSVs exist, but the page states no terms and the archive back to 2014 is OTC only. Needs emci to read FINRA's terms first.
- Analyst revisions: no free source (Finnhub free = recommendation trends, already joined).
- Insider Form 4: free from SEC but needs a new pull for every ticker; waits for emci's yes.

## Company facts verified live
`calendars/universe_anchors.csv` and `universe_corrections.csv` already carry a source and retrieval date per fact (rule in config `driver_lab.universe`). Re-running `universe-audit` (SEC exchange file, 5 req/s, one call) on the PC is part of C7; not run from the cloud sandbox (SEC access not checked here).
