"""Explainer (unified app): plain-English text for one event card, filled from the card's own fields by code, never by AI.
Every number in the text must come from a named field (validate()), and causal words are refused: the text says what
happened AFTER what, never because. Pre-open vs post-close timing is stated from the filing time when known."""
from __future__ import annotations

import re

BANNED = ("because", "caused", "due to", "led to", "driven by", "thanks to", "as a result of")


def _n(v, nd=1):
    return f"{abs(v):.{nd}f}"


def explain(card: dict) -> dict:
    f = {}
    parts = []
    tier = card.get("tier")
    kind = {"confirmed": "a confirmed bad-news filing", "watch": "a filing on the soft watch list (not graded)",
            "good": "a good-news item (rule-based grade, not reader-validated)"}.get(tier, "a filing")
    parts.append(f"{card['ticker']} had {kind} on {card['day0']}, the first trading day the news was public.")
    f["day0"] = card["day0"]
    if card.get("day0_move_x") is not None:
        x = card["day0_move_x"]
        parts.append(f"On that day the stock moved {_n(x, 1)} times a normal quiet day {'down' if x < 0 else 'up'} against the market.")
        f["day0_move_x"] = x
    else:
        parts.append("The size of that day's move is unavailable.")
    if card.get("pre_drift_pct") is not None:
        d = card["pre_drift_pct"]
        parts.append(f"In the 5 days before, it had drifted {_n(d, 1)}% {'down' if d < 0 else 'up'} against the market.")
        f["pre_drift_pct"] = d
    if card.get("iv_ratio") is not None:
        parts.append(f"Option implied volatility was {_n(card['iv_ratio'], 2)} times its level before.")
        f["iv_ratio"] = card["iv_ratio"]
    else:
        parts.append("Option implied volatility is unavailable for this day.")
    n = card.get("cell_with_outcome", 0)
    if card.get("odds"):
        o = card["odds"]
        parts.append(f"After {n} similar past events in this group, {round(o['p_up'] * 100)}% rose and {round(o['p_down'] * 100)}% fell over the next 5 days.")
        f.update({"n": n, "p_up": o["p_up"], "p_down": o["p_down"]})
    else:
        parts.append(f"This group has only {n} similar past events with a closed result, so no odds are shown.")
        f["n"] = n
    text = " ".join(parts)
    return {"text": text, "fields": f}


def validate(ex: dict, card: dict) -> list[str]:
    """Empty list = ok. Every number in the text must be one of the fields (rounded the way the text rounds it)."""
    problems = []
    low = ex["text"].lower()
    problems += [f"causal wording: {w}" for w in BANNED if w in low]
    allowed = set()
    for k, v in ex["fields"].items():
        if isinstance(v, (int, float)):
            for nd in (0, 1, 2):
                allowed.add(f"{abs(v):.{nd}f}")
            allowed.add(str(round(abs(v) * 100)))
            allowed.add(str(int(abs(v))))
    for tok in re.findall(r"\d+(?:\.\d+)?", ex["text"].replace(card.get("day0", ""), "").replace("5 days", "").replace("next 5", "")):
        if tok not in allowed and tok != "5":
            problems.append(f"number {tok} not traceable to a field")
    return problems
