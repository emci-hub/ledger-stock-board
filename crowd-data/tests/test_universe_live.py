from crowd_data.config import load_config
from crowd_data import universe as UNI


def test_live_list_is_frozen_plus_benchmarks_plus_pillars():
    cfg = load_config()
    live = set(UNI.live_prices(cfg))
    assert UNI.frozen(cfg) <= live
    assert set(cfg["league"]["universe_ai"]["benchmarks"]) <= live
    assert set(cfg["league"]["anchor"]["pillars"]["named"]) <= live


def test_shown_is_the_frozen_list_when_configured():
    cfg = load_config()
    assert UNI.shown(cfg) == UNI.frozen(cfg)
    assert {"TSM", "ASML", "ARM"} <= UNI.shown(cfg)
