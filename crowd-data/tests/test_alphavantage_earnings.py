from datetime import date

import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.sources import alphavantage_earnings as av

CFG = load_config()

BODY = {"symbol": "NVDA", "quarterlyEarnings": [
    {"fiscalDateEnding": "2024-07-31", "reportedDate": "2024-08-28", "reportedEPS": "0.68", "estimatedEPS": "0.64",
     "surprise": "0.04", "surprisePercentage": "6.25", "reportTime": "post-market"},
    {"fiscalDateEnding": "2024-04-30", "reportedDate": "2024-05-22", "reportedEPS": "None", "estimatedEPS": "0.56",
     "surprise": "None", "surprisePercentage": "None", "reportTime": "pre-market"},
    {"fiscalDateEnding": "2024-01-31", "reportedDate": "2024-02-21", "reportedEPS": "0.52", "estimatedEPS": "0.46"}]}


def test_shape_matches_the_dolthub_store_and_nulls_stay_null(tmp_path):
    out = av.run(CFG, tmp_path, lambda s: BODY, only=["NVDA"], log=lambda *_: None, today=date(2024, 9, 1))
    assert out["results"]["NVDA"]["ok"]
    df = pd.read_parquet(tmp_path / "store" / "earnings" / "NVDA.parquet")
    assert list(df["report_date"].dt.strftime("%Y-%m-%d")) == ["2024-02-21", "2024-05-22", "2024-08-28"]
    assert df.loc[2, "when"] == "After market close" and df.loc[1, "when"] == "Before market open"
    assert pd.isna(df.loc[0, "when"])                                     # no report time given: unknown, not guessed
    assert pd.isna(df.loc[1, "reported"]) and df.loc[2, "surprise_pct"] == 6.25
    assert set(df["source"]) == {"alphavantage_earnings"}
    assert {"report_date", "when", "surprise_pct"} <= set(df.columns)      # what the earnings strategies read


def test_rate_note_is_a_failure_not_empty_data():
    with pytest.raises(IOError, match="call frequency"):
        av.to_frame({"Note": "Thank you for using Alpha Vantage! Our standard API call frequency is 25 per day."})


def budget(tmp_path, day):
    t = [0.0]
    return av.Budget(CFG, tmp_path / "raw" / av.SOURCE / "usage.json", clock=lambda: t[0],
                     sleep=lambda s: t.__setitem__(0, t[0] + s), today=day, section="alphavantage")


def test_budget_spreads_the_list_over_days(tmp_path):
    n = CFG["alphavantage"]["daily_budget"]
    names = [f"T{i}" for i in range(n + 3)]
    (tmp_path / "raw" / av.SOURCE).mkdir(parents=True)
    first = av.run(CFG, tmp_path, lambda s: BODY, only=names, log=lambda *_: None, today=date(2024, 9, 1),
                   budget=budget(tmp_path, date(2024, 9, 1)))
    done = [t for t, r in first["results"].items() if r["ok"]]
    assert len(done) == n and sum(r.get("error") == "daily budget used up" for r in first["results"].values()) == 3
    second = av.run(CFG, tmp_path, lambda s: BODY, only=names, log=lambda *_: None, today=date(2024, 9, 2),
                    budget=budget(tmp_path, date(2024, 9, 2)))
    assert all(r["ok"] for r in second["results"].values())               # next day finishes, skips stored ones
