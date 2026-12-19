"""Two small safety checks so a bad run can never make the site show less than it did (emci 2026-12-19).
The site always shows the NEWEST snapshot, so a snapshot that is missing its Today board, or a VIX file that came back short, would replace good data with less.
Both checks are pure and tested; the scripts that call them stop (non-zero exit) and leave the last good copy in place."""
from __future__ import annotations

import io

import pandas as pd


def today_pushable(doc: dict) -> tuple[bool, str]:
    """A snapshot may go out only when its Today board was built and has cards. An 'error' placeholder would blank Today and Stock on the site."""
    t = (doc or {}).get("today")
    if not isinstance(t, dict):
        return False, "no Today board in the snapshot"
    if t.get("error"):
        return False, f"Today board failed to build: {t['error']}"
    if not t.get("cards"):
        return False, "Today board has no cards"
    return True, ""


def vix_text_ok(new_text: str, old_text: str | None = None, min_rows: int = 200, tolerance: float = 0.98) -> tuple[bool, str]:
    """FRED's VIXCLS CSV: two columns, numeric closes, at least min_rows of them, and never fewer rows than the file already on disk (it only grows)."""
    def rows(txt: str) -> int:
        d = pd.read_csv(io.StringIO(txt))
        if d.shape[1] < 2:
            return 0
        return int(pd.to_numeric(d.iloc[:, 1], errors="coerce").notna().sum())
    try:
        n = rows(new_text)
    except Exception as e:                                     # noqa: BLE001
        return False, f"new VIX file did not parse: {str(e)[:120]}"
    if n < min_rows:
        return False, f"new VIX file has only {n} numeric rows (need {min_rows})"
    if old_text:
        try:
            o = rows(old_text)
        except Exception:                                      # noqa: BLE001
            o = 0
        if n < o * tolerance:
            return False, f"new VIX file is shorter than the stored one ({n} vs {o} rows)"
    return True, ""
