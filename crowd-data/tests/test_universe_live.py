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


def test_chain_snapshot_bridges_into_the_options_store_and_is_read_last(tmp_path):
    import pandas as pd
    from crowd_data import chain_snapshot as CS
    from crowd_data.clean_options import read_options
    cfg = load_config()
    assert cfg["options_schema_source_priority"][-1] == cfg["paper_desk"]["chain"]["bridge_source"]
    kept = pd.DataFrame({"expiry": ["2026-12-31", "2026-12-31"], "type": ["C", "P"], "strike": [100.0, 100.0],
                         "bid": [4.0, 3.0], "ask": [4.4, 3.3], "iv": [0.5, 0.52], "open_interest": [50, 60], "volume": [5, 6]})
    src = cfg["paper_desk"]["chain"]["bridge_source"]
    assert CS.bridge_to_store(kept, "TSM", 101.0, "2026-12-18", tmp_path, src) == 2
    CS.bridge_to_store(kept, "TSM", 101.0, "2026-12-18", tmp_path, src)                  # re-run replaces the day, never doubles it
    out = read_options(tmp_path, "TSM", cfg)
    assert len(out) == 2 and set(out["type"]) == {"C", "P"} and out["underlying_close"].iloc[0] == 101.0
