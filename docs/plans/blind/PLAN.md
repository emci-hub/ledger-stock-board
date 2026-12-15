# Follow-up PR plan: blind training, then calendar, row, universe, stream (emci 2026-12-15)
Branch claude/project-thread-j4inwl, off PR 85 head 93cd959. Retarget to main after emci merges 85. Rules: auto-recommend and keep building; ask only at real forks (changes what the app is, spends money, cannot be undone); log every pick in HANDOFF.md. No dial-off switches (merged = on). $0 Anthropic API. Free sources only, limits checked before any pull. Separate PC checkout `crowd-work-followup`, never the folder scheduled tasks run from.

## Chunks (in emci's order)
1. **B1 blind walk-forward 2025-2026** [Opus]: BLIND-PREREG.md, `crowd_data/league_blind.py`, `league_run.py --task blind`, config `league.blind`, tests. Heads: direction, size, trust; per-year slices; feature-availability audit.
2. **B2 both-doors + decay + pillar dose + stacking, blind**: walk-forward calibration of door %s on every dated event type (earnings, hearings, letters, lock-ups, interviews), decay per headline type, pillar dose, stacking; ships "too few, no verdict" only where graded history is thin.
3. **B3 stock-day row, heads, options judge on 2025-26**: join columns ON, judge on real bid/ask (dolthub + lambdaclass stores, 2025-26 covered).
4. **B4 AI-only universe**: hide non-AI, keep history. Rumor shadow = assess only.
5. **B5 Alpaca last**: confirm stream trigger, keeper, Finnhub/SEC backup, cross-pipe dedup, history pilot for 2025 headlines (free data plan, limits and licence checked first, pilot before bulk).
6. Report: blind results by head, live sample, stamp %, precision, Boost re-check, licence check, morning-read grading proof.

Each chunk: tests first, fast check once, push once. Same error twice: stop, list in HANDOFF.md.
