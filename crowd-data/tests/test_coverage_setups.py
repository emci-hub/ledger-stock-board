"""Coverage-gap setups (2026-12-10): bear side, shock + filing, trend continuation, earnings big move, the trial
dial, the per-ticker readings and the stock-list stats. docs/plans/signals-tickers/."""
import numpy as np
import pandas as pd
import pytest

from crowd_data.config import load_config
from crowd_data.core import judge, readings, risk_tiers
from crowd_data.scoreboard import ticker_stats
from crowd_data.sources import sec_filings
from crowd_data.strategies import REGISTRY

from fixtures import all_strategies_cfg  # noqa: E402
from test_training import synthetic_ctx, synthetic_stock  # noqa: E402

CFG = all_strategies_cfg()
NEW = ["cp_near_52w_low", "cp_trend_break", "cp_news_shock", "em_trend_continuation", "cp_earnings_vol"]


def _stock(close, vol=None):
    d = pd.bdate_range("2020-01-02", periods=len(close))
    close = np.asarray(close, float)
    return pd.DataFrame({"date": d, "close": close, "adj_close": close, "adj_high": close * 1.005,
                         "adj_low": close * 0.995, "adj_volume": vol if vol is not None else np.full(len(close), 1e6)})


def _filings(dates, form="8-K"):
    return pd.DataFrame({"ticker": "X", "form": form, "filed": pd.to_datetime(dates), "accepted": pd.NaT,
                         "source": "sec_edgar"})


@pytest.mark.parametrize("name", NEW)
def test_new_setups_are_registered_with_config_and_off_by_default(name):
    assert name in REGISTRY and name in CFG["strategies"]
    cfg = load_config()
    assert cfg["strategies"]["trial"] == [] and name not in cfg["strategies"]["enabled"]   # dial off


@pytest.mark.parametrize("name", NEW)
def test_new_setups_have_no_look_ahead_including_filings(name):
    s = synthetic_stock(n=500)
    ctx = synthetic_ctx(s)
    ctx["filings"] = _filings(s["date"].iloc[::9])
    p = dict(CFG["strategies"][name])
    cut = s["date"].iloc[350]
    full = REGISTRY[name](s, p, ctx)
    fs = s.copy()
    fs.loc[fs["date"] > cut, ["close", "adj_close", "adj_high", "adj_low", "adj_volume"]] *= 3
    fo = ctx["options"].copy()
    fo.loc[fo["date"] > cut, ["iv", "volume", "underlying_close", "bid", "ask"]] *= 3
    ff = ctx["filings"][ctx["filings"]["filed"] <= cut]           # later filings vanish
    alt = REGISTRY[name](fs, p, {"options": fo, "earnings": ctx["earnings"], "filings": ff})
    pd.testing.assert_frame_equal(full[full["date"] <= cut].reset_index(drop=True),
                                  alt[alt["date"] <= cut].reset_index(drop=True))


def test_near_52w_low_and_trend_break_say_put():
    c = np.r_[np.linspace(100, 150, 260), np.linspace(150, 90, 60)]
    s = _stock(c)
    lo = REGISTRY["cp_near_52w_low"](s, CFG["strategies"]["cp_near_52w_low"])
    br = REGISTRY["cp_trend_break"](s, CFG["strategies"]["cp_trend_break"])
    assert len(lo) and set(lo["direction"]) == {"P"}
    assert len(br) == 1 and br["direction"].iloc[0] == "P"


def test_news_shock_needs_a_filing_and_follows_the_move():
    rng = np.random.default_rng(3)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 120)))
    c[100:] *= 0.88                                              # a -12% day
    s = _stock(c)
    p = CFG["strategies"]["cp_news_shock"]
    shock_day = s["date"].iloc[100]
    assert REGISTRY["cp_news_shock"](s, p, {}).empty                      # no filing data: quiet
    far = REGISTRY["cp_news_shock"](s, p, {"filings": _filings([shock_day - pd.Timedelta(days=20)])})
    assert far.empty                                                        # filing too long before
    hit = REGISTRY["cp_news_shock"](s, p, {"filings": _filings([shock_day - pd.Timedelta(days=1)], "NT 10-Q")})
    assert list(hit["date"]) == [shock_day] and list(hit["direction"]) == ["P"]
    other = REGISTRY["cp_news_shock"](s, p, {"filings": _filings([shock_day], "S-8")})
    assert other.empty                                                      # form not in the list


def test_trend_continuation_both_ways():
    up = np.r_[np.linspace(50, 100, 220), [99, 97, 96, 98, 101, 103]]
    s = _stock(up)
    sig = REGISTRY["em_trend_continuation"](s, CFG["strategies"]["em_trend_continuation"])
    assert "C" in set(sig["direction"])
    dn = np.r_[np.linspace(100, 50, 220), [51, 53, 54, 52, 49, 47]]
    sig = REGISTRY["em_trend_continuation"](_stock(dn), CFG["strategies"]["em_trend_continuation"])
    assert "P" in set(sig["direction"])


def test_earnings_vol_gives_both_legs_when_options_underprice_past_moves():
    n = 400
    c = np.full(n, 100.0)
    d = pd.bdate_range("2020-01-02", periods=n)
    reports = d[[60, 120, 180, 240, 300, 360]]
    for r in reports[:-1]:
        i = d.get_loc(r)
        c[i:] *= 1.10                                             # 10% jump on every report day
    s = _stock(c)
    rows = []
    for day, px in zip(d, c):
        for t in ("C", "P"):
            rows.append({"date": day, "expiry": day + pd.Timedelta(days=21), "strike": round(px, 2), "type": t,
                         "bid": px * 0.02, "ask": px * 0.02, "mid": px * 0.02})   # straddle prices a 4% move
    ctx = {"options": pd.DataFrame(rows),
           "earnings": pd.DataFrame({"report_date": reports, "when": "Before market open", "surprise_pct": 5.0})}
    sig = REGISTRY["cp_earnings_vol"](s, CFG["strategies"]["cp_earnings_vol"], ctx)
    last = sig[sig["date"] == sig["date"].max()]
    assert sorted(last["direction"]) == ["C", "P"]
    cheap_p = dict(CFG["strategies"]["cp_earnings_vol"], move_ratio=5.0)   # past moves must beat 5x: quiet
    assert REGISTRY["cp_earnings_vol"](s, cheap_p, ctx).empty


def _ticket(strategy, trial, ev=10.0):
    return {"ticker": "X", "call": "PUT", "strategy": strategy, "trial": trial,
            "odds": {"enough": True, "expected_profit_pct": ev, "double": 30}}


def test_trial_setup_runs_but_is_never_picked_and_gets_no_tier():
    cfg = load_config()
    cfg["strategies"]["trial"] = ["cp_near_52w_low"]
    ts = [_ticket("cp_near_52w_low", True, 50.0), _ticket("cp_iv_spread", False, 5.0)]
    judge.judge(ts, cfg)
    assert not ts[0]["judge"]["picked"] and "trial" in ts[0]["judge"]["reason"]
    assert ts[1]["judge"]["picked"]
    risk_tiers.assign(ts, cfg)
    assert ts[0].get("risk_tier") is None and not ts[0].get("yolo")


def test_trial_list_joins_enabled_but_retired_wins(tmp_path):
    local = tmp_path / "local.yaml"
    local.write_text("strategies:\n  trial: [cp_near_52w_low, cp_volume_breakout]\n")
    cfg = load_config(local_path=local)
    assert "cp_near_52w_low" in cfg["strategies"]["enabled"]
    assert "cp_volume_breakout" not in cfg["strategies"]["enabled"]


def test_readings_report_the_rule_numbers_and_why_off():
    cfg = all_strategies_cfg()
    cfg["strategies"]["enabled"] = ["cp_near_52w_high", "cp_capitulation", "cp_put_call_extreme", "cp_news_shock"]
    c = np.r_[np.linspace(100, 200, 260), np.linspace(200, 150, 40)]
    s = _stock(c)
    out = {r["setup"]: r for r in readings.readings(s, {}, s["date"].iloc[-1], cfg, {"cp_capitulation"})}
    hi = out["cp_near_52w_high"]
    assert hi["trigger"] == cfg["strategies"]["cp_near_52w_high"]["within_pct"] and hi["value"] > 20
    assert out["cp_capitulation"]["fired"] is True
    assert "volume" in out["cp_put_call_extreme"]["off"]
    assert "filing" in out["cp_news_shock"]["off"]


def test_ticker_stats_skip_the_holdout_and_respect_the_dial():
    cfg = load_config()
    lab = pd.DataFrame({"ticker": "NVDA", "strategy": "cp_iv_spread", "bucket": "dte_30_45",
                        "signal_date": pd.to_datetime(["2024-01-05", "2024-02-05", "2024-03-05", "2025-12-10"]),
                        "exit_date": pd.to_datetime(["2024-01-20", "2024-02-20", "2024-03-20", "2025-12-20"]),
                        "outcome": ["target", "stop", "no_exit_data", "target"],
                        "return_pct": [100.0, -50.0, np.nan, 100.0]})
    assert ticker_stats(lab, cfg) is None                        # dial off
    cfg["signals"]["ticker_board"]["enabled"] = True
    st = ticker_stats(lab, cfg)
    r = st["rows"][0]
    assert st["until"] == cfg["training"]["holdout_start"]
    assert (r["cases"], r["closed"], r["doubled_pct"], r["avg_return_pct"]) == (3, 2, 50.0, 25.0)
    assert st["totals"]["NVDA"]["closed"] == 2


def test_sec_filings_parse_recent_and_older_pages(tmp_path):
    cfg = load_config()
    calls = []
    pages = {
        cfg["filings"]["tickers_url"]: {"0": {"cik_str": 1045810, "ticker": "NVDA"}},
        cfg["filings"]["submissions_url"].format(cik="0001045810"): {"filings": {
            "recent": {"form": ["NT 10-Q", "8-K"], "filingDate": ["2026-12-05", "2026-11-19"],
                       "acceptanceDateTime": ["2026-12-05T16:05:00.000Z", "2026-11-19T16:20:00.000Z"]},
            "files": [{"name": "CIK0001045810-submissions-001.json"}]}},
        "https://data.sec.gov/submissions/CIK0001045810-submissions-001.json":
            {"form": ["10-K"], "filingDate": ["2019-02-21"], "acceptanceDateTime": ["2019-02-21T16:30:00.000Z"]},
    }

    def get(url):
        calls.append(url)
        return pages.get(url)

    out = sec_filings.run(cfg, tmp_path, get, ["NVDA", "SPY"])
    assert out["results"]["NVDA"]["rows"] == 3 and out["results"]["SPY"]["skipped"]
    f = sec_filings.read_filings(tmp_path, "NVDA")
    assert list(f["form"]) == ["10-K", "8-K", "NT 10-Q"]
