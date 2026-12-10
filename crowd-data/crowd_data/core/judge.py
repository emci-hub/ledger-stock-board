"""Math judge (PROJECT_CONTEXT section 2, part 4): per ticker per day, pick the ticket with the highest
counted expected profit after costs, or NO TRADE. Nothing is dropped (rule 11): every ticket is kept;
unpicked ones are shadow trades. When live candidates disagree on direction, all of them are marked
as a conflict."""
from __future__ import annotations


def _eligible(t: dict, j: dict) -> bool:
    o = t["odds"]
    return (t["call"] in ("CALL", "PUT") and not t.get("trial") and o.get("enough") and o.get("expected_profit_pct") is not None
            and o["expected_profit_pct"] > j["min_expected_profit_pct"]
            and (o.get("double") or 0) >= j["min_double_chance"])


def judge(tickets: list[dict], cfg: dict) -> list[dict]:
    """Fills t['judge'] on every ticket. Returns the list, plus nothing else: NO TRADE is a ticket too."""
    j = cfg["signals"]["judge"]
    by_ticker: dict[str, list[dict]] = {}
    for t in tickets:
        by_ticker.setdefault(t["ticker"], []).append(t)
    for ticker, ts in by_ticker.items():
        live = [t for t in ts if _eligible(t, j)]
        calls = {t["call"] for t in ts if t["call"] in ("CALL", "PUT")}
        conflict = len(calls) > 1
        best = max(live, key=lambda t: t["odds"]["expected_profit_pct"]) if live else None
        for t in ts:
            picked = t is best
            if picked:
                reason = "highest expected profit after costs"
            elif t.get("trial") and t["call"] in ("CALL", "PUT"):
                reason = "setup on trial: never picked until it clears the luck bar (shadow trade)"
            elif t["call"] == "NO TRADE":
                reason = t.get("no_trade_reason") or "no trade"
            elif not t["odds"].get("enough"):
                reason = f"too few past cases ({t['odds']['n']})"
            elif t in live:
                reason = "another ticket had higher expected profit (shadow trade)"
            else:
                reason = "expected profit after costs not above the bar (shadow trade)"
            t["judge"] = {"picked": picked, "reason": reason, "conflict": conflict,
                          "conflict_with": [o["id"] for o in ts if conflict and o is not t and o["call"] in calls
                                            and o["call"] != t["call"]]}
    return tickets
