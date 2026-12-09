# PLAN — Crowd Signal Core engine + /signals

emci (2026-12-09): "the data itself is an easy store, everything else hasn't been built, keep going". Standing
rule: at forks, research and go with Claude's recommendation. So this was planned and built in one go,
against synthetic data, so the real store drops in when the downloads finish.

**Nothing here changes a phase gate.** PROJECT_CONTEXT section 11 says no phase starts until the previous
gate is met. This is plumbing for Phases 2-5, built ahead. No ticket reaches the site until emci runs
`push_signals.py` with a token they set on Render, and the odds only count history before the holdout.

## Two PRs (stacked)
| PR | Branch | Based on | What |
|---|---|---|---|
| Core (Python) | `claude/crowd-core` | `claude/crowd-data-plan` (PR #32) | Ticket format, odds + 🔥 line, personality, options checker, specialist plug-ins, math judge, health check, daily run, closing, push |
| Site (Node) | `claude/crowd-signals-site` | `claude/project-thread-1zn96i` (PR #33, login gate) | `POST /api/signals/sync`, Turso tables, owner-only `/signals` dashboard + track record |

## Chunks
| # | Model | In scope | Files | Done check |
|---|---|---|---|---|
| C1 | Opus | Core modules, CLIs, tests | `crowd-data/crowd_data/core/*`, `crowd-data/signal_run.py`, `crowd-data/push_signals.py`, `crowd-data/tests/test_core.py`, `crowd-data/config.yaml` (`signals:` block), docs | `python crowd-data/check.py` on 3.11 |
| S1 | Opus | Sync endpoint, append-only tables, validation, gate exception for the bearer push | `services/crowdSignals.js`, `server.js`, `lib/siteGate.js` (one line), `test/crowdSignals.test.js`, `data/crowd-signal-example.json` | `npm test` |
| S2 | Sonnet | `/signals` page: health banner, picked tickets with odds + 🔥 line, shadow trades, track record | `public/signals.html`, `public/signals.js` | page renders the example in a browser |

Not in scope: scheduled jobs (8b item 1, needs a yes), alerts, auto-pause, the Event Desk, a trained model
replacing counted odds, Weekly review screen.

## Ticket shape (crowd-signal-ticket/1)
`id, schema, desk, origin (paper|backtest), created_at, signal_date, ticker, tier, strategy, direction,
specialist, model_version, underlying_close, personality{label, daily_range_pct, realized_move_pct,
implied_move_pct, move_gap_pct, iv, iv_rank_pct}, call (CALL|PUT|NO TRADE), contract{expiry, strike, type,
dte, bid, ask, iv, quote_date, source}, checker{entry_per_share, cost_per_contract, max_loss,
breakeven_price, move_needed_pct, spread_pct, intrinsic, tax_per_share, tax_pct_of_premium, tax_per_day,
target_value, stop_value}, odds{basis, n, enough, breakeven, double, lose_most, expected_profit_pct,
fire{n, x2, x3, x5}}, judge{picked, reason, conflict, conflict_with[]}, status (open|closed|reviewed),
outcome, paper_only: true, no_trade_reason`. Missing numbers are null.

Run document (crowd-signal-run/1): `as_of, desk, model_version, origin, paper_only, strategies,
specialists, history_cases, health{ok, tickers_checked, data_problems{ticker: [..]}}, tickets[], updates[]`.
Updates: `{id, status: closed|reviewed, closed_at, outcome, note}`.
