# HANDOFF — Crowd Signal site (/signals)

Plan: `docs/plans/crowd-core/PLAN.md` on branch `claude/crowd-core` (PR #36). Stacked on PR #33 (login gate).

## Chunk status
| Chunk | Status |
|---|---|
| S1 Sync endpoint + append-only tables | done — npm test 27 passed |
| S2 /signals page | done — rendered with the synthetic example, no console errors |

## Done
- `services/crowdSignals.js`: validates a run (`crowd-signal-run/1`), stores it in two new Turso tables (`crowd_signal_runs`, `crowd_signal_tickets`). A ticket is inserted once and never rewritten; the only later changes are open → closed (outcome) and closed → reviewed (one note). Synthetic example documents are refused.
- `server.js`: `POST /api/signals/sync` (bearer `CROWD_SIGNAL_SYNC_TOKEN`, 503 when unset), `GET /api/signals`, `GET /api/signals/summary` (owner-only through the gate's `/api/signals` prefix).
- `lib/siteGate.js`: one change — `POST /api/signals/sync` passes the gate like the paper sync and does its own bearer check.
- `public/signals.html` + `signals.js`: health banner (data problems shown, never guessed), today's picks with odds line + 🔥 line + checker numbers, shadow trades and NO TRADE with reasons, track record (paper and backtest apart), wins and losses side by side, glossary.
- `data/crowd-signal-example.json`: SYNTHETIC, for tests only.

- Honesty check on /signals: closed tickets binned by the chance they stated (10-point bins) next to how often it happened, paper and backtest apart (`GET /api/signals/summary` → `calibration`). Auto-pause banner when the PC run says picks are paused (5 straight losing picks or calibration drift).

## emci checks (after merge, once PR #33 is merged)
1. On Render, add env `CROWD_SIGNAL_SYNC_TOKEN` (any long random string). On the PC, the same value:
```
setx CROWD_SIGNAL_SYNC_TOKEN "<same value>"
```
2. After a signal run on the PC:
```
python crowd-data\push_signals.py --date 2025-11-28
```
Expect `site answered 201`. Then open https://stocks.emgens.com/signals signed in as owner.

## Later
- Owner note box on the page (notes come from the PC for now).
- Add /signals to the shared nav on other pages, and the glossary terms to the shared glossary file.
- CLAUDE.md: list the new routes and env var (left for the Stock Desk plan owner).
