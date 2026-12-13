"""Paper desk C2: factor register, trailing-12-month valuation (point in time), live put/call from the ledger."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd

from crowd_data import valuation as V
from crowd_data.config import load_config
from crowd_data.paper_ledger import Ledger

CFG = load_config()
PD = CFG["paper_desk"]


def test_every_factor_is_linked_or_parked_with_a_reason():
    F = PD["factors"]
    assert F["linked"] and F["parked"]
    for f in F["linked"]:
        assert f["status"] == "linked" and f["source"]
    names = [f["name"] for f in F["linked"] + F["parked"]]
    assert len(names) == len(set(names))
    for f in F["parked"]:
        assert f["status"] == "parked" and f["reason"] and f["verified_on"]


def _fact(start, end, val, filed, fp="Q", form="10-Q"):
    return dict(start=start, end=end, val=val, filed=filed, form=form, fp=fp)


FACTS = [   # Q1 Jan-Mar, Q2 Apr-Jun, Q3 Jul-Sep (10-Q), FY Jan-Dec (10-K), next-year Q1
    _fact("2025-01-01", "2025-03-31", 10.0, "2025-05-01"),
    _fact("2025-04-01", "2025-06-30", 20.0, "2025-08-01"),
    _fact("2025-07-01", "2025-09-30", 30.0, "2025-11-01"),
    _fact("2025-01-01", "2025-12-31", 100.0, "2026-02-15", fp="FY", form="10-K"),
    _fact("2026-01-01", "2026-03-31", 50.0, "2026-05-01"),
]


def test_ttm_builds_q4_from_fy_and_uses_only_what_was_filed_by_the_day():
    S = PD["valuation"]
    # on 2026-02-20 the FY is public: quarters Q2,Q3,Q4(=100-60=40) + Q1 -> last four = 10+20+30+40
    assert V.ttm(FACTS, "2026-02-20", S) == 100.0
    # on 2026-05-02 Q1-2026 is public: last four = Q2 + Q3 + Q4 + Q1-26 = 20+30+40+50
    assert V.ttm(FACTS, "2026-05-02", S) == 140.0
    # before the FY is filed Q4 does not exist yet: not enough quarters -> unavailable, never a guess
    assert V.ttm(FACTS, "2025-11-15", S) is None
    # nothing filed yet
    assert V.ttm(FACTS, "2025-01-10", S) is None


def test_price_to_sales_unavailable_when_missing_or_nonpositive():
    assert V.ratio(1000.0, 100.0) == 10.0
    assert V.ratio(1000.0, None) is None
    assert V.ratio(1000.0, 0.0) is None
    assert V.ratio(None, 100.0) is None
    assert V.ratio(1000.0, -5.0) is None        # a P/E on a loss is unavailable, not negative


def test_live_put_call_comes_from_ledger_quotes_and_needs_the_minimum_days(tmp_path):
    L = Ledger(tmp_path / "l.sqlite")
    now = datetime(2026, 12, 14, 21, 0, tzinfo=timezone.utc)
    sid = L.add_snapshot(ticker="NVDA", taken_at=now, source="yahoo", spot=100.0, n_raw=2, n_kept=2, drops={})
    L.add_quotes(sid, pd.DataFrame([
        dict(expiry="2027-01-15", type="C", strike=100.0, bid=4.0, ask=4.2, iv=0.5, open_interest=100.0, volume=300.0),
        dict(expiry="2027-01-15", type="P", strike=100.0, bid=3.0, ask=3.2, iv=0.5, open_interest=100.0, volume=100.0)]))
    df = V.live_put_call(L)
    row = df[df.ticker == "NVDA"].iloc[0]
    assert abs(row.pcr - 100.0 / 300.0) < 1e-9 and row.day == "2026-12-14"
    assert V.put_call_ready(df, "NVDA", PD["factors"]["linked"]) is False        # 1 day < min_days
