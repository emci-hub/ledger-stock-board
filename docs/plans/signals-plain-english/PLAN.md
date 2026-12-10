# Signals in plain English — PLAN + HANDOFF

emci (2026-12-10): "translate stuff to make it make sense for non-trader family". Copy-only work, one chunk.

## Approach
- **One shared glossary file** (CLAUDE.md rule 2): `public/glossary.js`. Each term has `plain` (shown), `tech` (the
  trader's word) and `tip` (bubble text). Loaded by the page (`window.GLOSSARY`) and by the server
  (`lib/signalChart.js` reads the setup descriptions from it), so there is one source of words.
- Plain words on the page, then a small ⓘ: hover on desktop, tap on phone, tap again / tap away / Esc closes.
  CSS in `public/ui-kit.css` (`.ui-tip`, `.ui-tip-bubble`) so other pages can reuse it.
- Scores get a describing word from glossary `bands` (AUC "a little better than a coin flip", ECE "mostly honest").
  Words only; no calculation changed, so no dial.
- The specialist "job" sentence is written on the research PC (`crowd-data/crowd_data/scoreboard.py`); now plain
  words, numbers still from config. Shows after the next `push_signals.py --scoreboard`.

## Examples
| Before | After |
|---|---|
| Ranking (AUC) 0.5265 | Can it tell good from bad? **about a coin flip** · 53 out of 100 (a coin flip is 50) ⓘ |
| Brier 0.2319 | Odds accuracy score 0.23 · lower is better, always saying 50/50 scores 0.25 ⓘ |
| Said vs happened gap 1.5% | Are its chances honest? **very honest** · off by 1.5% on average ⓘ |
| Odds: Small boosted trees | Chances from: A small learning model ⓘ (Gradient-boosted trees) |
| Sells at 2x, stops at 0.5x… | takes the win at 2x, cuts the loss at 0.5x, gives up once 50% of the time is used |
| Win rate (test) | How often it won ⓘ · of N practice-year trades |
| Shadow trades | Tracked but not bought ⓘ |
| Luck bar: t ≥ 2.73 over 8 tier rows | Luck check ⓘ: must clear a high bar (t-score 2.73, because 8 groups are tested at once) |
| Deepest drop −3210% of a bet | Deepest drop ⓘ: down 32.1 bets' worth |

## Checks
- `node --test test/signalChart.test.js test/crowdSignals.test.js`, `pytest crowd-data/tests/test_model_suite.py`.
- Screenshots in this folder: `desktop-*.png`, `iphone-*.png` (hero, pick, board, arena, tip open).

## emci checks after merge
- Open `/signals?sample=1` on phone and desktop, tap a few ⓘ.
- On the PC: `git pull`, then `push_signals.py --scoreboard` so the specialist job sentence is the plain version.

## Later
- Put the same ⓘ glossary on /desk, the face card and the older pages.
