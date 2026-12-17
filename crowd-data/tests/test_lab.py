"""The lab: quick tries on a small sample, with the guards on (validation-only window, every run logged)."""
from pathlib import Path

import numpy as np
import pandas as pd

from crowd_data import lab
from crowd_data.move_model import MOVE_FEATURES

from fixtures import all_strategies_cfg  # noqa: E402

CFG = all_strategies_cfg()
H = CFG["lab"]["horizon"]


def panel(n_days=900, names=8, seed=2, planted=True):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2019-01-02", periods=n_days)
    rows = []
    for t in range(names):
        for i, d in enumerate(days):
            r = {"ticker": f"T{t}", "date": d, "iv_atm": rng.uniform(0.2, 0.6), "close": 50.0 + t,
                 "straddle_spread_pct": 4.0 if t % 2 else 12.0}
            for f in MOVE_FEATURES:
                if f != "iv_atm":
                    r[f] = rng.normal()
            r[f"end_{H}"] = days[min(i + H, n_days - 1)] if i + H < n_days else pd.NaT
            r[f"straddle_ret_{H}"] = (8 * r["term_slope"] if planted else 0) + rng.normal(-5, 10)
            rows.append(r)
    return pd.DataFrame(rows)


def test_window_never_reads_past_validation_end():
    d = lab.window(panel(n_days=1400, planted=False), CFG)
    end = pd.Timestamp(CFG["lab"]["validation_end"])
    assert (pd.to_datetime(d[f"end_{H}"]) < end).all() and (d["date"] < end).all()
    df = lab.window(panel(n_days=1400, planted=False), CFG, final=True)
    assert (pd.to_datetime(df[f"end_{H}"]) < pd.Timestamp(CFG["training"]["holdout_start"])).all()


def test_momentum_uses_only_exits_known_before_today():
    p = panel(n_days=200, names=2, planted=False)
    a = lab.add_features(p, H)
    cut = p["date"].sort_values().unique()[120]
    b = p.copy()
    b.loc[b["date"] > cut, f"straddle_ret_{H}"] = 999.0                 # change the future only
    bb = lab.add_features(b, H)
    keep = a["date"] <= cut
    pd.testing.assert_series_equal(a.loc[keep, "straddle_mom"].reset_index(drop=True),
                                   bb.loc[bb["date"] <= cut, "straddle_mom"].reset_index(drop=True))


def test_planted_cross_sectional_pattern_is_found_and_noise_is_not():
    res = lab.run(panel(names=10), CFG, ["term_slope_rule", "calm_rule"])
    assert res["term_slope_rule"]["all"]["ic"] > 0.3 and res["term_slope_rule"]["all"]["top_excess_pct"] > 0
    assert abs(res["calm_rule"]["all"]["ic"]) < 0.05
    assert res["term_slope_rule"]["tight"]["rows"] < res["term_slope_rule"]["all"]["rows"]   # tight = fewer names


def test_every_idea_runs_and_every_run_is_a_logged_try(tmp_path):
    p = panel(n_days=900, names=6)
    cfg = {**CFG, "lab": {**CFG["lab"], "min_train_rows": 300}}
    res = lab.run(p, cfg, list(lab.EXPERIMENTS))
    log = tmp_path / "lab_log.csv"
    for n in res:
        lab.log_run(log, n, res[n], cfg, ["T0"], False)
    assert lab.trials(log) == len(lab.EXPERIMENTS)
    assert lab.bar(cfg, lab.trials(log)) >= cfg["data_check"]["preregistered"]["min_t"]
    md = lab.to_markdown(res, cfg, lab.trials(log), False, ["T0"])
    assert "validation years only" in md and "boost_ranked_plus" in md and "boost_ranked_regime" in md


def test_expiry_buckets_set_the_straddle_window_and_horizon():
    for name, e in CFG["lab"]["expiries"].items():
        c = lab.with_expiry(CFG, name)
        assert c["vol_target"]["min_dte"] == e["min_dte"] and c["vol_target"]["horizons"] == [e["horizon"]]
        assert c["lab"]["horizon"] == e["horizon"]
        assert e["horizon"] * 7 / 5 < e["min_dte"]            # held fewer calendar days than the option lives
    assert CFG["vol_target"]["horizons"] != [99]                # the original config is untouched


def test_wide_names_stay_out_of_the_watch_list_and_need_data(tmp_path):
    import importlib.util, sys
    from crowd_data.tickers import build_ticker_table
    wide = set(CFG["lab"]["wide_tickers"])
    table, _ = build_ticker_table(CFG)
    assert not wide & set(table["ticker"])                     # never in the tier table / daily run / train.py
    assert len(wide) >= 150 and len(wide) == len(CFG["lab"]["wide_tickers"])   # no repeats
    spec = importlib.util.spec_from_file_location("lab_cli", Path(__file__).resolve().parents[1] / "lab.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    pd.DataFrame({"ticker": ["SPY"], "tier": ["FULL"]}).to_parquet(tmp_path / "store" / "tickers.parquet")
    assert set(cli.wide_names(CFG)) <= wide and len(cli.wide_names(CFG)) == 40   # stage 1 only
    w = cli.wide_names(CFG)[:2]
    for t in w:
        (tmp_path / "store" / "stocks" / f"{t}.parquet").write_bytes(b"x")
    (tmp_path / "store" / "options" / "src" / w[0]).mkdir(parents=True)
    (tmp_path / "store" / "options" / "src" / w[0] / "2021.parquet").write_bytes(b"x")
    got = cli.tickers_for(CFG, tmp_path, False, wide=True)
    assert w[0] in got and w[1] not in got                     # no options yet = not used
    # clean: removes the wide stage's raw files, never a watch-list name's
    pd.DataFrame({"ticker": ["SPY", w[1]], "tier": ["FULL", "FULL"]}).to_parquet(tmp_path / "store" / "tickers.parquet")
    n, freed = cli.clean_wide(CFG, tmp_path)
    assert n == 2 and freed > 0                                  # w[0]'s stock file + its options file
    assert (tmp_path / "store" / "stocks" / f"{w[1]}.parquet").exists()          # on the watch list: kept
    assert not (tmp_path / "store" / "stocks" / f"{w[0]}.parquet").exists()
