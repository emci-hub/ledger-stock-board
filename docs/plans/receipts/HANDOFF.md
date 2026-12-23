# Past Results receipts — handoff

One PR, built in one go on emci's go-ahead ("keep going without pausing"). Paper only, $0, Direction stays 50/50, no "edge" word anywhere.

## What it is
Tap any signal, IV gauge, event badge or Contract Reference leg on Today, Stock or Calendar and a drawer (bottom sheet on phones) opens the real track record for that exact call, pre-filtered to the ticker. A full **Past Results** section (tabs) sits on `/stock/NVDA#past-results`. Footer in the drawer: "Paper receipts only — not advice."

## Two engines (both counted on the PC, stored in Turso, the site only counts rows)
1. **Stock move receipts** (`crowd-data/crowd_data/receipts.py`, 2024 on, live immediately). Kinds: Big move likely / Quiet day likely (from the stored guess log, only graded, before-bell, non-stale guesses, so these start Dec 2026 and say Building sample), Cheap / Mid / Expensive IV (6m IV Rank <25 / 25–75 / >75, one reading per 5 sessions, expected = the options' 1-SD move over 5 sessions, Cheap hit = real move >= priced, Expensive hit = real move < priced, Mid = shown, never counted), Earnings / CPI / FOMC days (expected = the "big move" line = 2 usual days, usual measured on the 60 sessions BEFORE the day; hit = real move reached it). Under 20 counted calls = "Building sample".
2. **Options contract receipts** (live forward paper log, started Dec 23, 2026). Inside the 1:35 PM Calgary pull (`iv_close.py`) the same Yahoo chains snapshot each name's Call and Put (delta ~0.50 and ~0.27) at the ~50 day and ~30 day monthly expiry: strike, expiry, entry ask, 6m IV Rank. They are graded at +1, +5, +10 sessions with the real bid from that day's pull. No quote = waits up to 2 sessions, then "missed"; never filled in. A grade is never changed once set (PC and site both enforce it). Summary: average return, share clearing +20% / +50%, grouped Cheap / Mid / Expensive. Building sample until 20+ graded.

## Where things are
- Site: `services/receipts.js` (tables `receipt_moves`, `receipt_option_trades`), `POST /api/receipts/sync` (bearer `CROWD_SIGNAL_SYNC_TOKEN`), `GET /api/receipts?ticker=&topic=&rank=&type=&horizon=`, `config/receipts.json` (labels, min sample 20, +20/+50 lines, buckets).
- UI: `public/receipts.js` + `receipts.css`; wired in `today.js`, `stock-page.js`, `calendar.js`, `iv-coupon.js`, `options-gauges.js`.
- PC: `crowd-data/receipts_run.py` (rebuild move receipts + push), `iv_close.py` (snapshot + grade), `iv_close_daily.ps1` (step 2 runs the push), `config.yaml` `receipts:`.
- Tests: `test/receipts.test.js`, `test/receiptsUi.test.js`, `crowd-data/tests/test_receipts.py`.

## emci checks after merge
1. PC: `git` to origin/main (detach step), then once: `python crowd-data\receipts_run.py` (pushes the move receipts; the options log starts at the next 1:35 PM Calgary pull).
2. Open /stock/NVDA, tap the Call card, the IV line and "Past Results" tabs. Tap the swing number and the next-date badge on Today. Calendar rows show a small "Past …" chip and the IV pill opens receipts.
3. Next trading day after the first pull: the drawer should show contracts logged; +1 grades appear the day after that.

## Known limits / Later
- The ~50d / ~30d log uses its own monthly picks, not the Contract Reference's after-earnings expiry, so a Contract Reference tap opens the whole Call (or Put) log for that stock, with 50d / 30d filters.
- Big/Quiet receipts only exist where the guess log is graded (Dec 2026 on). Earlier history for those two would need a stored walk-forward; not faked.
- `iv_buckets` live in both `config/receipts.json` (site) and `crowd-data/config.yaml` (PC); change both.
- Later: a +20% / +50% line per horizon chart; NYSE holiday list in config.yaml needs a yearly refresh.
