import pandas as pd
from crowd_data import contract_ref as CR


def test_earnings_check_known_before_and_after_unknown():
    exp = pd.Timestamp("2027-02-19")
    assert CR.earnings_check(exp, pd.Timestamp("2027-02-23")) == {"known": True, "date": "2027-02-23", "expires_before": True}
    assert CR.earnings_check(exp, pd.Timestamp("2027-02-10"))["expires_before"] is False
    # no date: unknown, never a guess
    assert CR.earnings_check(exp, None) == {"known": False, "date": None, "expires_before": None}


def test_shared_range_averages_near_legs_and_is_dollars():
    out = {"call": {"near": {"priced_pct": 19.1}}, "put": {"near": {"priced_pct": 17.5}}}
    r = CR.shared_range(out, 100.0)
    assert r["pct"] == 18.3 and r["lo"] == 81.7 and r["hi"] == 118.3 and r["ref_price"] == 100.0 and r["odds_word"] == "about 2 in 3"


def test_shared_range_none_without_priced_move():
    assert CR.shared_range({"call": {"near": {"priced_pct": None}}, "put": {}}, 100.0) is None


def test_shared_range_uses_one_side_when_other_missing():
    assert CR.shared_range({"call": {"near": {"priced_pct": 10.0}}}, 50.0)["pct"] == 10.0
