import numpy as np
import pandas as pd

from crowd_data import regime_blocks as RB
from crowd_data.config import load_config

CFG = load_config()


def _spy(path):
    d = pd.bdate_range("2019-06-03", periods=len(path))
    return pd.DataFrame({"date": d, "adj_close": path})


def test_block_ends_when_benchmark_recovers_within_5pct_of_prior_peak():
    n = 900
    path = np.full(n, 100.0)
    start = int(pd.bdate_range("2019-06-03", periods=n).searchsorted(pd.Timestamp("2020-02-20")))
    path[start:start + 10] = 80.0                     # crash
    path[start + 10:] = 97.0                          # back within 5% of 100
    b = RB.build(_spy(path), CFG)
    on = b[b["COVID"] > 0]
    assert len(on) == 11 and on["date"].iloc[0] == pd.Timestamp("2020-02-20")


def test_cap_ends_block_when_never_recovers_and_no_hindsight_in_start():
    n = 900
    path = np.full(n, 100.0)
    start = int(pd.bdate_range("2019-06-03", periods=n).searchsorted(pd.Timestamp("2020-02-20")))
    path[start:] = 70.0
    b = RB.build(_spy(path), CFG)
    assert int(b["COVID"].sum()) == 121               # cap 120 sessions after the start day
    assert b[b["date"] < "2020-02-20"]["COVID"].sum() == 0


def test_missing_benchmark_gives_empty_frame():
    assert RB.build(None, CFG).empty


def test_block_does_not_end_on_day_two_before_any_drawdown():
    n = 900
    path = np.full(n, 100.0)
    start = int(pd.bdate_range("2019-06-03", periods=n).searchsorted(pd.Timestamp("2020-02-20")))
    path[start + 5:start + 30] = 85.0                 # falls a few sessions after the start, then stays low until the cap
    path[start + 30:] = 85.0
    b = RB.build(_spy(path), CFG)
    assert int(b["COVID"].sum()) == 121               # the first sessions, still near the peak, must not end it
