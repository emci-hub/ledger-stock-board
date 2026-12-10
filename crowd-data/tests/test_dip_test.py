"""E2 (PREREGISTRATION entry, 2026-12-10): bad-news 8-K dip then recovery. Hand-checked pieces + planted signals."""
import numpy as np
import pandas as pd
import pytest

from crowd_data import dip_test as DT
from crowd_data.config import load_config

CFG = load_config()


def test_frozen_settings_match_the_entry():
    S = CFG["driver_lab"]["dip_test"]
    assert not S["enabled"] and S["rules_id"] == "fe1ae86d65" and S["horizons"] == [5, 20]
    assert S["max_severity"] == -2 and S["cost_round_trip_pct"] == 0.10 and S["t_bar"] == 3.0
    assert set(S["exclude"]) == {"NVDA", "AMD", "MSFT", "MU", "AVGO", "JPM", "XOM"}


def test_universe_excludes_discovery_names():
    table = pd.DataFrame({"ticker": ["NVDA", "AAPL", "LRCX", "SPY"], "group": ["map", "context_ring", "map", "etf_base"]})
    u = DT.universe(CFG, table)
    assert "NVDA" not in u and "LRCX" in u and "AAPL" not in u and "SPY" not in u and "BAC" in u and "JPM" not in u


def test_events_use_only_frozen_rules_and_severity():
    days = pd.bdate_range("2023-01-02", periods=20)
    txt = pd.DataFrame({"rules_id": ["fe1ae86d65", "fe1ae86d65", "other"], "severity": [-2.0, -1.0, -3.0],
                        "accepted": pd.to_datetime(["2023-01-04T21:00:00Z"] * 3), "filed": pd.to_datetime(["2023-01-04"] * 3)})
    assert DT.events(txt, days, CFG) == [3]                          # after the close -> next session


def test_trades_by_hand_and_non_overlapping():
    days = pd.bdate_range("2023-01-02", periods=30)
    px = pd.Series(np.linspace(100, 129, 30), index=days)
    spy = pd.Series(100.0, index=days)
    tr = DT.trades("X", px, {"SPY": spy}, [0, 2, 10], 5, CFG)
    assert list(tr["entry"]) == [days[0], days[10]]                  # day 2 is inside the first open position
    assert tr.loc[0, "excess"] == pytest.approx((105 / 100 - 1) * 100 - 0.10)


def test_month_t_by_hand():
    x = pd.Series([1.0, 3.0, 2.0, 4.0])
    m = pd.Series(["a", "a", "b", "b"])
    # mean 2.5; cluster sums of (x - mean): a = -1.5 + 0.5 = -1, b = -0.5 + 1.5 = 1; var = (1 + 1) / 16 * 2 / 1 = 0.25
    assert DT.month_t(x, m) == pytest.approx(2.5 / np.sqrt(0.25))


def test_dsr_falls_with_more_trials():
    rng = np.random.default_rng(0)
    x = rng.normal(0.3, 1, 300)
    assert DT.dsr(x, 1) > DT.dsr(x, 50) > DT.dsr(x, 1000)


def _world(effect, seed=1, names=40, n=1500):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2020-01-02", periods=n)
    spy = pd.Series(100 * np.cumprod(1 + rng.normal(0, 0.01, n)), index=days)
    px_by, tr = {}, []
    for k in range(names):
        r = rng.normal(0, 0.02, n)
        ev = sorted(rng.choice(np.arange(30, n - 30), 15, replace=False))
        for i in ev:
            r[i + 1:i + 6] += effect / 5
        px = pd.Series(100 * np.cumprod(1 + r), index=days) * (spy / 100)
        px_by[f"T{k}"] = px
        tr.append(DT.trades(f"T{k}", px, {"SPY": spy, "SMH": spy, "QQQ": spy}, ev, 5, CFG))
    return pd.concat(tr, ignore_index=True), px_by, spy


def test_planted_signal_found_and_noise_rejected():
    tr, px_by, spy = _world(0.03)
    eff, _ = DT.effective_names(px_by, spy)
    good = DT.evaluate(tr, CFG, 20, np.zeros(100), eff)
    assert good["mean_net_pct"] > 2 and good["t_month"] > 3 and "CANDIDATE" in good["verdict"] or \
        good["verdict"].startswith("UNDERPOWERED")
    tr0, px0, spy0 = _world(0.0, seed=2)
    noise = DT.evaluate(tr0, CFG, 20, np.zeros(100), DT.effective_names(px0, spy0)[0])
    assert "CANDIDATE" not in noise["verdict"]


def test_count_trials(tmp_path):
    (tmp_path / "reports").mkdir()
    (tmp_path / "reports" / "lab_log.csv").write_text("a\n1\n2\n")
    (tmp_path / "reports" / "edge_trial_log.csv").write_text("family\nE2-5\n")
    assert DT.count_trials(CFG, tmp_path) == 2 * len(CFG["strategies"]["freeze"]["list"]) + 3


def test_cli_runs_once_end_to_end(tmp_path):
    import copy
    import importlib.util
    import sys
    from pathlib import Path
    here = Path(__file__).resolve().parent.parent
    rng = np.random.default_rng(5)
    d = pd.bdate_range("2019-12-02", "2025-12-31")
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    (tmp_path / "store" / "filings").mkdir(parents=True)
    (tmp_path / "store" / "filings_text").mkdir(parents=True)
    for t in ["SPY", "SMH", "QQQ", "BAC", "KO"]:
        px = 100 * np.cumprod(1 + rng.normal(0, 0.01, len(d)))
        pd.DataFrame({"date": d, "close": px, "adj_close": px}).to_parquet(tmp_path / "store" / "stocks" / f"{t}.parquet")
    for t in ["BAC", "KO"]:
        f = pd.DataFrame({"form": ["8-K"] * 30, "filed": d[50::50][:30], "accepted": pd.to_datetime(d[50::50][:30]).tz_localize("UTC")})
        f.to_parquet(tmp_path / "store" / "filings" / f"{t}.parquet")
        pd.DataFrame({"rules_id": "fe1ae86d65", "severity": -2.0, "accepted": f["accepted"], "filed": f["filed"],
                      "accession": [f"a{i}" for i in range(30)]}).to_parquet(tmp_path / "store" / "filings_text" / f"{t}.parquet")
    cfg = copy.deepcopy(CFG)
    cfg["data_root"] = str(tmp_path)
    cfg["driver_lab"]["dip_test"].update({"enabled": True, "control": ["BAC", "KO", "PG"], "groups": [], "placebo_runs": 20,
                                         "bootstrap_draws": 200})
    spec = importlib.util.spec_from_file_location("dl", here / "driver_lab.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(here))
    spec.loader.exec_module(mod)
    args = type("A", (), {"list": False, "open_holdout": False})()
    mod.cmd_dip_test(cfg, args)
    rep = (tmp_path / "reports" / "e2_report.md").read_text()
    assert "E2-5" in rep and "E2-20" in rep and "PG: no stock prices" in rep
    assert len(pd.read_csv(tmp_path / "reports" / "edge_trial_log.csv")) == 2
    with pytest.raises(SystemExit, match="already been run once"):
        mod.cmd_dip_test(cfg, args)
