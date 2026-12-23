import pandas as pd

from crowd_data import close_check as cc


def test_expected_session_after_close_on_a_weekday_is_that_day():
    now = pd.Timestamp("2026-12-21 20:00", tz="America/New_York").tz_convert("UTC")      # Mon 8 PM ET
    assert cc.expected_session(now) == pd.Timestamp("2026-12-21")


def test_expected_session_before_close_or_weekend_is_last_weekday():
    assert cc.expected_session(pd.Timestamp("2026-12-22 12:00", tz="UTC")) == pd.Timestamp("2026-12-21")   # Tue 7 AM ET
    assert cc.expected_session(pd.Timestamp("2026-12-20 18:00", tz="UTC")) == pd.Timestamp("2026-12-18")   # Sunday


def test_missing_lists_names_whose_newest_close_is_older(tmp_path):
    pd.DataFrame({"date": ["2026-12-18", "2026-12-21"]}).to_parquet(tmp_path / "NVDA.parquet")
    pd.DataFrame({"date": ["2026-12-17", "2026-12-18"]}).to_parquet(tmp_path / "AMD.parquet")
    assert cc.missing(tmp_path, pd.Timestamp("2026-12-21")) == ["AMD"]
    assert cc.missing(tmp_path, pd.Timestamp("2026-12-18")) == []
