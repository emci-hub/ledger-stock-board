"""Coach report: the facts sheet for one round of the teacher loop (docs/plans/crowd-data/TEACHER_LOOP.md).

train.py writes <data_root>/reports/coach_report.md with the numbers filled in and the judgement sections
left for the coach (Claude, with emci) to write. Nothing here changes a setting: the loop proposes at most
one change per round, behind a dial, and emci flips it.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd


def trials_so_far(log_path: Path) -> int:
    return len(pd.read_csv(log_path)) if log_path.exists() else 0


def facts(results: pd.DataFrame, verdict: dict, suite: dict | None, trials: int, settings_id: str,
          min_trades: int) -> list[str]:
    out = [f"- Round settings: {settings_id}. Trials logged so far (every train.py run counts): **{trials}**.",
           f"- Data check: **{verdict['verdict']}**, {len(verdict['triggers'])} trigger(s) fired."]
    out += [f"- Bar used: {i}" for i in verdict.get("info", []) if i.startswith("pre-registered bar")]
    if len(results) and "expectancy_pct" in results:
        t = results[(results["set"] == "test_FULL") & results["expectancy_pct"].notna()]
        if "n" in t:
            t = t[t["n"] >= min_trades]
        best = t.sort_values("expectancy_pct", ascending=False).head(3)
        worst = t.sort_values("expectancy_pct").head(3)
        for label, rows in (("Best", best), ("Worst", worst)):
            for _, r in rows.iterrows():
                out.append(f"- {label} test row (n >= {min_trades}): {r['strategy']} / {r['bucket']} / {r['model']}: "
                           f"{r['expectancy_pct']:+.1f}% per trade, win {r['win_rate']}, n={int(r['n'])}")
    for b, v in (suite or {}).items():
        out.append(f"- Odds engine {b}: **{v['winner']}** ({v['why']})")
    if trials > 1:
        out.append(f"- With {trials} tries, expect the best-looking row to be flattered by luck: "
                   "judge it against the worst row and the counted baseline, not on its own.")
    return out


def to_markdown(lines: list[str]) -> str:
    return "\n".join([
        "# Coach report (teacher loop)", "",
        "Facts are filled in by train.py. The coach writes the rest in plain words. One change per round, "
        "behind a dial; the locked holdout is opened only once, at the very end.", "",
        "## Facts this round", "", *lines, "",
        "## What worked (and why it might be real)", "", "_coach writes here_", "",
        "## What failed (and why)", "", "_coach writes here_", "",
        "## Luck check", "", "_how many tries so far, and would the best row survive that many coin flips?_", "",
        "## The one change for next round", "", "_one change, its dial name, default off, and what would prove it wrong_",
        ""])
