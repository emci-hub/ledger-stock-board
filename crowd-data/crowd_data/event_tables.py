"""Empty event tables for the Event Desks (master prompt Appendix B for D4; same structure for D5 deals, D6 catalysts;
world events for emci's scope idea, 13:10Z). Part 7 step 1 ships the SCHEMAS ONLY: rows are added later, one
verified case at a time, each field with its own source. Nothing here is filled from memory or guessed.

    python crowd-data/driver_lab.py tables   (dial driver_lab.event_tables.enabled) -> store/driver_lab/events/*.parquet
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

_COMMON = [  # every desk table: who, when, the first credible headline, the confirmation, and a source per fact
    ("ticker", "string"), ("day0", "datetime64[ns]"), ("headline", "string"), ("headline_url", "string"),
    ("headline_source", "string"), ("scope", "string"),                       # WORLD / SECTOR / COMPANY
    ("p1_headline", "datetime64[ns]"), ("p2_confirmation", "datetime64[ns]"), ("p2_url", "string"),
    ("p3_followups", "string"), ("p4_resolution", "datetime64[ns]"), ("p5_next_earnings", "datetime64[ns]"),
    ("sources_json", "string"),                                               # {"field": "url", ...}
    ("verified_by", "string"), ("verified_at", "string"), ("notes", "string"),
]

SCHEMAS: dict[str, list[tuple[str, str]]] = {
    "fear_events": _COMMON + [                                                # D4, Appendix B 1)
        ("event_type", "string"),               # leader exit / scandal / probe / political
        ("item_502_filed", "boolean"), ("item_502_date", "datetime64[ns]"), ("item_502_url", "string"),
        ("product_flag", "boolean"),            # regulator ban / grounding / halt of core product
        ("market_cap_usd_bn", "float64"),       # at the time ($50B+ to qualify)
        ("fcf_positive", "boolean"), ("net_cash_or_low_debt", "boolean"), ("margin_vs_5y_avg_pct", "float64"),
        ("outcome", "string"),                  # CLEAN (business unchanged) / REAL (fundamentals broke)
    ],
    "deal_events": _COMMON + [                                                # D5
        ("counterparty", "string"), ("role", "string"),                       # target / acquirer
        ("deal_stage", "string"),               # rumour / announced / blocked / cancelled / completed
        ("offer_premium_pct", "float64"), ("item_101_url", "string"),
        ("outcome", "string"),                  # completed / failed
    ],
    "catalyst_events": _COMMON + [                                            # D6
        ("catalyst_type", "string"),            # product launch / index add / index removal / contract win / regulator decision
        ("scheduled", "boolean"),               # date public in advance?
        ("outcome", "string"),                  # delivered / missed / mixed
    ],
    "world_events": [                                                         # WORLD scope (COVID, war, tariffs)
        ("day0", "datetime64[ns]"), ("name", "string"), ("kind", "string"),   # pandemic / war / tariff / policy / other
        ("headline_url", "string"), ("headline_source", "string"), ("end_date", "datetime64[ns]"),
        ("sources_json", "string"), ("verified_by", "string"), ("verified_at", "string"), ("notes", "string"),
    ],
    "context_notes": [                                                        # emci 13:16Z: moat, government stance
        ("ticker", "string"), ("kind", "string"),   # moat / government_stance / dependency / other
        ("note", "string"), ("direction", "string"),                          # tailwind / headwind / unclear
        ("as_of", "datetime64[ns]"), ("source_url", "string"), ("author", "string"),
        ("label", "string"),                    # always "human judgment, not a model input"
    ],
}


def empty(name: str) -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype=t) for c, t in SCHEMAS[name]})


def write_empty(root: Path) -> list[str]:
    """Creates each table that does not exist yet; never touches one that does (it may hold verified cases)."""
    d = root / "store" / "driver_lab" / "events"
    d.mkdir(parents=True, exist_ok=True)
    done = []
    for name in SCHEMAS:
        p = d / f"{name}.parquet"
        if p.exists():
            done.append(f"{name}: kept (exists)")
            continue
        empty(name).to_parquet(p, index=False)
        done.append(f"{name}: created empty")
    return done
