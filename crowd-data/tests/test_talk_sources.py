import numpy as np
import pandas as pd

from crowd_data import talk_sources as TS
from crowd_data.config import load_config

CFG = load_config()


class Clock:
    def __init__(self): self.t, self.slept = 0.0, 0.0
    def now(self): return self.t
    def sleep(self, s): self.slept += s; self.t += s


def test_limiter_spaces_calls_to_the_budget():
    c = Clock()
    lim = TS.Limiter(30, clock=c.now, sleep=c.sleep)
    for _ in range(5):
        lim.wait()
    assert abs(c.slept - 4 * 2.0) < 1e-9                      # 30 a minute = one every 2 s


def test_dials_off_and_parked_sources_listed():
    S = TS.settings(CFG)
    assert S["enabled"] is False and S["finnhub"]["per_minute"] <= 60
    assert any("STOCKTWITS" in x for x in S["parked"]) and any("MARKETAUX" in x for x in S["parked"])


def test_probe_records_status_only_and_marks_refused_endpoints():
    def get(path, params):
        return (200, [{"x": 1}]) if path == "/company-news" else (403, {"error": "premium"})
    out = TS.probe(get, TS.Limiter(1000))
    assert out["company_news"]["free"] and not out["recommendation_trends"]["free"]


def test_news_cache_dedupes_and_failure_raises(tmp_path):
    js = [{"datetime": 1700000000, "headline": "h", "source": "s", "url": "u1"}]
    get = lambda p, q: (200, js)
    lim = TS.Limiter(1000)
    assert TS.finnhub_news(tmp_path, "NVDA", "2026-01-01", "2026-02-01", get, lim) == 1
    assert TS.finnhub_news(tmp_path, "NVDA", "2026-01-01", "2026-02-01", get, lim) == 0
    try:
        TS.finnhub_news(tmp_path, "NVDA", "a", "b", lambda p, q: (429, None), lim)
        assert False
    except RuntimeError as e:
        assert "429" in str(e)


def test_talk_features_paper_vs_talk_and_lagged_reco():
    dates = pd.bdate_range("2026-03-02", periods=40)
    news = pd.DataFrame({"time": [pd.Timestamp("2026-03-10 15:00", tz="UTC"), pd.Timestamp("2026-03-20 15:00", tz="UTC")]})
    filed = pd.DatetimeIndex(["2026-03-10"])                  # a filing on the first headline day: that headline is paper, not talk
    reco = pd.DataFrame({"period": ["2026-02-01"], "strongBuy": [10], "buy": [10], "hold": [5], "sell": [0], "strongSell": [0]})
    f = TS.talk_features(dates, news, filed, reco, window=1)
    assert f.loc["2026-03-10", "talk_n"] == 1 and f.loc["2026-03-10", "talk_only"] == 0
    assert f.loc["2026-03-20", "talk_only"] == 1
    assert f.loc["2026-03-02", "reco_missing"] == 1.0 and f.loc["2026-03-20", "reco_missing"] == 0.0     # 31-day lag: no look-ahead
    assert abs(f.loc["2026-03-20", "buy_pct"] - 0.8) < 1e-9
    assert (f.loc["2026-02-27":, "talk_missing"].iloc[0] in (0.0, 1.0))


def test_no_cache_means_missing_not_zero_signal():
    f = TS.talk_features(pd.bdate_range("2026-03-02", periods=5), None, None, None)
    assert (f["talk_missing"] == 1).all() and (f["reco_missing"] == 1).all()


def test_walk_splits_a_capped_window_and_keeps_every_row(tmp_path):
    import pandas as pd
    from crowd_data import talk_sources as TS
    days = pd.date_range("2026-01-01", "2026-01-14")
    rows = [{"datetime": int(d.timestamp()) + k, "headline": f"h{d.date()}-{k}", "source": "s", "url": f"u{d.date()}-{k}"} for d in days for k in range(30)]

    def get(path, params):                                      # newest first, never more than 100 rows: like a capped reply
        lo, hi = pd.Timestamp(params["from"]), pd.Timestamp(params["to"]) + pd.Timedelta(days=1)
        sel = [r for r in rows if lo <= pd.Timestamp(r["datetime"], unit="s") < hi]
        return 200, sorted(sel, key=lambda r: -r["datetime"])[:100]
    lim = TS.Limiter(6000)
    added, calls = TS.finnhub_news_walk(tmp_path, "TSM", "2026-01-01", "2026-01-14", get, lim, 14, 100)
    assert added == len(rows) == 420 and calls > 1                   # one 14-day reply would have kept only 100
