"""Specialist plug-ins. Each reads the Core facts for one signal and returns the same ticket fields.

To add one: subclass Specialist, set `name`, implement `ticket_fields`, decorate with @register and list
it in config `signals.specialists`. It never gets its own copy of the data or its own cost math: it calls
the Core (checker, odds, personality).

v1: the two expiry specialists (7-14 and 30-45 days to expiry) with odds counted from past labelled
cases. A trained model can replace counted odds later by overriding `odds_for` (rule 9: only if it wins
on unseen data). The Event Desk (section 2e) is on the Later list: it needs scenario doors first.
"""
from __future__ import annotations

import pandas as pd

from ..labels import pick_contract
from . import checker, odds

SPECIALISTS: dict[str, type] = {}


def register(cls):
    SPECIALISTS[cls.name] = cls
    return cls


class Specialist:
    name = "base"
    bucket: str | None = None

    def __init__(self, cfg: dict, history: pd.DataFrame):
        self.cfg, self.history = cfg, history

    def odds_for(self, strategy: str, direction: str) -> dict:
        return odds.odds(self.history, strategy, self.bucket, direction, self.cfg)

    def ticket_fields(self, signal: dict, chain: pd.DataFrame, underlying: float | None) -> dict | None:
        raise NotImplementedError


class ExpirySpecialist(Specialist):
    def ticket_fields(self, signal, chain, underlying):
        b = self.cfg["labels"]["buckets"][self.bucket]
        k = pick_contract(chain, signal["direction"], underlying, b["min_dte"], b["max_dte"]) if len(chain) else None
        o = self.odds_for(signal["strategy"], signal["direction"])
        if k is None:
            return {"call": "NO TRADE", "contract": None, "checker": None, "odds": o,
                    "no_trade_reason": f"no quoted contract {b['min_dte']}-{b['max_dte']} days out"}
        contract = {"expiry": str(pd.Timestamp(k["expiry"]).date()), "strike": float(k["strike"]),
                    "type": k["type"], "dte": int(k["dte"]), "bid": float(k["bid"]), "ask": float(k["ask"]),
                    "iv": None if pd.isna(k.get("iv")) else float(k["iv"]),
                    "quote_date": str(pd.Timestamp(k["date"]).date()), "source": k.get("source")}
        chk = checker.check(contract, underlying, self.cfg)
        view = checker.trader({**contract, "open_interest": k.get("open_interest"), "volume": k.get("volume")},
                              underlying, self.cfg)
        if view is not None:                     # dial signals.trader_ticket: absent block = page shows nothing new
            chk["trader"] = view
        return {"call": "CALL" if signal["direction"] == "C" else "PUT", "contract": contract,
                "checker": chk, "odds": o, "no_trade_reason": None}


@register
class Expiry7to14(ExpirySpecialist):
    name, bucket = "expiry_7_14", "dte_7_14"


@register
class Expiry30to45(ExpirySpecialist):
    name, bucket = "expiry_30_45", "dte_30_45"
