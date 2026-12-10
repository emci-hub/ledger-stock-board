"""Calendar pilot: descriptive only (no return sign, no odds), draft chains, regime windows each on their own baseline."""
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from crowd_data import pilot as PL
from tests.test_driver_lab_step1 import with_dials

HERE = Path(__file__).resolve().parents[1]


def test_day_codes_and_chains():
    d = pd.bdate_range("2023-01-02", periods=30)
    tags = pd.DataFrame({"date": d, "reasons": [""] * 30, "move_x": [1.0] * 30})
    tags.loc[3, "reasons"] = "EARNINGS a;CPI b"
    tags.loc[5, "reasons"] = "LEADER_CHANGE x"
    tags.loc[8, "move_x"] = 4.0
    tags.loc[9, "move_x"] = 2.5
    tags["i"] = np.arange(30)
    c = PL.day_codes(tags, (2.0, 3.0))
    assert list(c["code"].iloc[[3, 5, 8, 9, 10]]) == ["S", "E", "!", "b", "."]
    ev = pd.DataFrame({"i": [3, 5, 20], "date": d[[3, 5, 20]], "type": ["EARNINGS", "LEADER_CHANGE", "EARNINGS"],
                       "detail": ["", "", ""]})
    ch = PL.chains(ev, c, gap=10)
    st = ch.dropna(subset=["story"])
    assert ch.iloc[0]["position"] == "lone scheduled"                        # earnings alone never opens a story
    assert list(st["position"]) == ["trigger", "extension"] and list(st["type"]) == ["LEADER_CHANGE", "UNEXPLAINED_DAY"]
    assert ch.iloc[-1]["position"] == "lone scheduled"


def test_regime_rows_use_each_windows_own_baseline():
    d = pd.bdate_range("2021-01-04", "2023-12-29")
    abn = np.where(d.year >= 2023, 2.0, 1.0)                                # louder era
    tags = pd.DataFrame({"date": d, "reasons": "", "move_x": 1.0, "abn": abn, "i": np.arange(len(d))})
    codes = PL.day_codes(tags, (2.0, 3.0))
    i_old, i_new = 100, len(d) - 100
    ev = pd.DataFrame({"i": [i_old, i_new], "date": d[[i_old, i_new]], "type": ["X", "X"]})
    r1, s1 = PL.event_rows("A", "pre", tags, codes, ev, pd.Timestamp("2021-01-01"), pd.Timestamp("2022-12-31"))
    r2, s2 = PL.event_rows("A", "race", tags, codes, ev, pd.Timestamp("2023-01-01"), pd.Timestamp("2023-12-31"))
    assert s1["quiet_base_pct"] == 1.0 and s2["quiet_base_pct"] == 2.0
    assert r1["x0"].iloc[0] == 1.0 and r2["x0"].iloc[0] == 1.0 and r2["d0_pct"].iloc[0] == 2.0
    t = PL.regime_table(pd.concat([r1, r2]), min_n=5)
    assert set(t["window"]) == {"pre", "race"} and (t["note"] == "small n: describe only").all()
    assert not any(c in t.columns for c in ("return", "pnl", "odds"))


def test_cli_pilot_end_to_end(tmp_path):
    rng = np.random.default_rng(5)
    d = pd.bdate_range("2020-01-02", "2024-03-28")
    (tmp_path / "store" / "stocks").mkdir(parents=True)
    (tmp_path / "store" / "earnings").mkdir(parents=True)
    common = rng.normal(0, 1, len(d))
    for t in ["SPY", "NVDA", "AMD"]:
        r = common + rng.normal(0, 1 if t != "SPY" else 0.2, len(d))
        px = 100 * np.cumprod(1 + r / 100)
        pd.DataFrame({"date": d, "close": px, "adj_close": px}).to_parquet(tmp_path / "store" / "stocks" / f"{t}.parquet")
        pd.DataFrame({"report_date": d[30::63], "when": "after market close", "surprise_pct": 5.0}).to_parquet(
            tmp_path / "store" / "earnings" / f"{t}.parquet")
    cfg = with_dials(data_root=str(tmp_path), driver_lab__pilot__enabled=True,
                     driver_lab__pilot__tickers=["NVDA", "AMD"], driver_lab__pilot__extra=[],
                     driver_lab__classifier__spillover__enabled=True)
    spec = importlib.util.spec_from_file_location("driver_lab_cli_pilot", HERE / "driver_lab.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(HERE))
    spec.loader.exec_module(mod)
    mod.cmd_pilot(cfg, None)
    rep = (tmp_path / "reports" / "pilot_calendar.md").read_text(encoding="utf-8")
    assert "DESCRIPTIVE ONLY" in rep and "## NVDA 2023-01-01..2023-12-31" in rep and "## Counts" in rep
    assert "AI-race regime difference" in rep and "pre_race" in rep and "ai_race_2023" in rep
    assert "Spillover: on" in rep
    assert "no SEC filings" in rep                                             # visible failure, not hidden


def test_fold_202_dial_removes_double_counted_earnings():
    import copy
    from crowd_data import event_decay as ED
    from crowd_data.config import load_config
    cfg = load_config()
    days = pd.bdate_range("2023-01-02", periods=40)
    earn = pd.DataFrame({"report_date": [days[10]], "when": ["after market close"]})
    fil = pd.DataFrame({"form": ["8-K", "8-K"], "items": ["2.02,7.01,9.01", "7.01"], "filed": [days[10], days[25]],
                        "accepted": [pd.NaT, pd.NaT], "cik": [1, 1], "accession": ["0001-23-1", "0001-23-2"]})
    off = ED.events(days, earn, None, fil, cfg)
    assert (off["type"] == "COMPANY_NEWS").sum() == 2
    on = copy.deepcopy(cfg)
    on["driver_lab"]["decay"]["fold_202_into_earnings"] = True
    ev = ED.events(days, earn, None, fil, on)
    assert (ev["type"] == "COMPANY_NEWS").sum() == 1 and (ev["type"] == "EARNINGS").sum() == 1
