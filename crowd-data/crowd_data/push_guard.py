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


def price_sanity(doc: dict, tol: float = 0.005, max_jump: float = 0.40) -> tuple[list[str], list[str]]:
    """Ticker/price cross-checks on a built snapshot (emci 2026-12-19). Returns (blockers, warnings).
    Blockers (the push stops): a card's price or date that differs from the same ticker's own chart, a chart with a non-positive close, a ticker on a card with no chart.
    Warnings (shown in the snapshot, push goes): a one-day move over max_jump in the last 60 closes (split, bad print, or a real shock; look at it)."""
    t = (doc or {}).get("today") or {}
    charts = (doc or {}).get("charts") or {}
    block, warn = [], []
    for c in t.get("cards") or []:
        tk, px = c.get("ticker"), c.get("price")
        ch = charts.get(tk)
        if px is None:
            continue
        if not ch or not ch.get("close"):
            block.append(f"{tk}: card has a price but no chart")
            continue
        last, d = ch["close"][-1], ch["dates"][-1]
        if last is None or not last > 0:
            block.append(f"{tk}: chart last close is not positive")
            continue
        if px.get("date") != d:
            block.append(f"{tk}: card price date {px.get('date')} differs from its chart's last date {d}")
        elif px.get("close") is None or abs(px["close"] / last - 1) > tol:
            block.append(f"{tk}: card price {px.get('close')} differs from its chart's last close {last:.2f}")
        cl = [x for x in ch["close"][-61:] if x]
        for a, b in zip(cl, cl[1:]):
            if abs(b / a - 1) > max_jump:
                warn.append(f"{tk}: one-day move of {abs(b / a - 1) * 100:.0f}% in the last 60 sessions")
                break
    return block, warn
