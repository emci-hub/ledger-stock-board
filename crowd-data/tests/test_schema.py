import pandas as pd

from crowd_data.schema import OPTIONS_COLUMNS, to_clean, validate


def raw():
    return pd.DataFrame({
        "date": ["2024-06-10", "2024-06-10", "2024-06-10"],
        "ticker": ["nvda", "nvda", "nvda"],
        "expiry": ["2024-06-21", "2024-06-21", "2024-07-19"],
        "strike": [120, 125, 130],
        "type": ["call", "put", "C"],
        "bid": [2.0, 0.0, 3.0],
        "ask": [2.2, 0.5, 2.5],      # third row is crossed (ask < bid)
        "volume": [100, None, 5],
        "iv": [0.5, 0.6, None],
    })


def test_clean_has_exact_schema():
    df = to_clean(raw(), "fixture")
    assert validate(df) == []
    assert list(df.columns) == list(OPTIONS_COLUMNS)


def test_missing_fields_stay_null_never_filled():
    df = to_clean(raw(), "fixture")
    assert df["open_interest"].isna().all()
    assert df["delta"].isna().all()
    assert df["underlying_close"].isna().all()
    assert pd.isna(df.loc[1, "volume"])


def test_mid_only_for_valid_quotes():
    df = to_clean(raw(), "fixture")
    assert df.loc[0, "mid"] == (2.0 + 2.2) / 2
    assert df.loc[1, "mid"] == (0.0 + 0.5) / 2
    assert pd.isna(df.loc[2, "mid"])      # crossed quote: no mid


def test_type_dte_source_ticker():
    df = to_clean(raw(), "fixture")
    assert list(df["type"]) == ["C", "P", "C"]
    assert df.loc[0, "dte"] == (pd.Timestamp("2024-06-21") - pd.Timestamp("2024-06-10")).days
    assert set(df["source"]) == {"fixture"}
    assert set(df["ticker"]) == {"NVDA"}


def test_validate_catches_problems():
    df = to_clean(raw(), "fixture")
    df.loc[0, "type"] = "X"
    df.loc[1, "expiry"] = pd.Timestamp("2024-01-01")
    problems = validate(df)
    assert any("type" in p for p in problems)
    assert any("expiry before" in p for p in problems)
    assert validate(df.drop(columns=["iv"]))
