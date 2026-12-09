import numpy as np
import pandas as pd

from crowd_data import data_check, vendor_check
from crowd_data.config import load_config

from test_training import labelled

CFG = load_config()


def dials_off():
    """The data check as it was before the strict dials (tests pin the dials they need, not config defaults)."""
    import copy
    c = copy.deepcopy(CFG)
    c["data_check"]["strict"].update(enabled=False, multiple_testing_alpha=None)
    return c


def write(store, source, df):
    d = store / "options" / source / "SPY"
    d.mkdir(parents=True, exist_ok=True)
    df.to_parquet(d / "2024.parquet")


def chain(n, mid_shift=0.0):
    dates = pd.bdate_range("2024-01-02", periods=n)
    df = pd.DataFrame({"date": dates, "expiry": dates + pd.Timedelta(days=30), "strike": 100.0, "type": "C",
                       "bid": 2.0 + mid_shift, "ask": 2.2 + mid_shift, "iv": 0.3})
    df["mid"] = (df["bid"] + df["ask"]) / 2
    return df


def test_vendor_check_pass_and_fail(tmp_path):
    cfg = load_config()
    cfg["vendor_check"]["min_matched_rows"] = 10
    store = tmp_path / "store"
    write(store, "lambdaclass", chain(20))
    write(store, "dolthub_options", chain(20))
    df = vendor_check.run(cfg, tmp_path, ["SPY"])
    assert df.iloc[0]["verdict"] == "pass" and df.iloc[0]["matched"] == 20
    write(store, "dolthub_options", chain(20, mid_shift=1.0))
    assert vendor_check.run(cfg, tmp_path, ["SPY"]).iloc[0]["verdict"] == "FAIL"
    assert "Thresholds were set before" in vendor_check.to_markdown(df, cfg)


def test_data_check_no_edge_means_dont_buy():
    labels = labelled(400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    results = pd.DataFrame([{"set": "test_FULL", "expectancy_pct": -3.0}])
    d = data_check.decide({}, labels, results, tiers, 0, ["A"], CFG)
    assert d["verdict"] == "DON'T BUY" and "kill criterion" in d["lead"]
    assert d["triggers"]                                  # triggers still listed for the record


def test_data_check_edge_plus_trigger_means_buy():
    labels = labelled(400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    results = pd.DataFrame([{"set": "test_FULL", "expectancy_pct": 4.0}])
    checks = {"A": {"stock": {"missing_pct": 0}, "options": {"lambdaclass": {"days_in_training_window": 10, "last": "2026-01-05",
                                                                            "crossed_pct": 0, "bid0_pct": 0}}}}
    d = data_check.decide(checks, labels, results, tiers, 10, ["A"], dials_off())
    assert d["verdict"] == "BUY"
    assert any(r.startswith("2. too few earnings") for r in d["triggers"])
    assert "Claude-proposed" in data_check.to_markdown(d, True)


def test_strict_dial_needs_enough_trades_and_a_train_profit():
    import copy
    labels = labelled(400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    sc = CFG["data_check"]["strict"]
    big = sc["min_test_trades"]
    row = dict(strategy="s", bucket="b", model="m")
    results = pd.DataFrame([{**row, "set": "test_FULL", "n": big - 1, "expectancy_pct": 20.0},
                            {**row, "set": "train_FULL", "n": 200, "expectancy_pct": 5.0}])
    assert data_check.decide({}, labels, results, tiers, 0, ["A"], dials_off())["verdict"] == "BUY"   # dial off: as before
    cfg = dials_off()
    cfg["data_check"]["strict"]["enabled"] = True
    assert data_check.decide({}, labels, results, tiers, 0, ["A"], cfg)["verdict"] == "DON'T BUY"  # too few trades
    results.loc[0, "n"] = big
    assert data_check.decide({}, labels, results, tiers, 0, ["A"], cfg)["verdict"] == "BUY"
    results.loc[1, "expectancy_pct"] = -5.0                                                       # lost in train years
    d = data_check.decide({}, labels, results, tiers, 0, ["A"], cfg)
    assert d["verdict"] == "DON'T BUY" and any("strict edge rule" in i for i in d["info"])


def test_multiple_testing_bar_turns_a_borderline_edge_into_not_yet():
    import copy
    labels = labelled(400)
    tiers = pd.DataFrame({"ticker": ["A", "B"], "tier": ["FULL", "PARTIAL"]})
    cfg = copy.deepcopy(CFG)
    cfg["data_check"]["strict"].update(enabled=True, multiple_testing_alpha=0.05)
    n = cfg["data_check"]["strict"]["min_test_trades"]
    rows = []
    for i in range(14):                                   # 14 rows tried; one looks good at t ~ 2.7
        mean = 21.5 if i == 0 else -5.0
        rows += [{"strategy": f"s{i}", "bucket": "b", "model": "m", "set": "test_FULL", "n": n, "expectancy_pct": mean,
                  "std_pct": 21.5 / 2.7 * np.sqrt(n)},
                 {"strategy": f"s{i}", "bucket": "b", "model": "m", "set": "train_FULL", "n": 200, "expectancy_pct": 3.0}]
    d = data_check.decide({}, labels, pd.DataFrame(rows), tiers, 0, ["A"], cfg)
    assert d["verdict"] == "NOT YET" and any("luck bar: 14 test rows" in i for i in d["info"])
    rows[0]["std_pct"] = 21.5 / 4.0 * np.sqrt(n)          # same edge, much steadier: survives the bar
    assert data_check.decide({}, labels, pd.DataFrame(rows), tiers, 0, ["A"], cfg)["verdict"] == "BUY"
