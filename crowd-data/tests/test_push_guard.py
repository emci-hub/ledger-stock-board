"""A bad run must never replace good site data with less: Today board missing or failed, VIX file short."""
from crowd_data import push_guard as G


def _vix(n, start=1):
    return "observation_date,VIXCLS\n" + "\n".join(f"2020-01-{(i % 28) + 1:02d}-{i},{15 + i % 7}" for i in range(start, start + n))


def test_today_block_must_exist_have_cards_and_no_error():
    ok, _ = G.today_pushable({"today": {"cards": [{"ticker": "NVDA"}]}})
    assert ok
    assert not G.today_pushable({})[0]
    bad, why = G.today_pushable({"today": {"schema": "today-board/1", "error": "boom"}})
    assert not bad and "boom" in why
    assert not G.today_pushable({"today": {"cards": []}})[0]


def test_vix_file_must_parse_be_long_enough_and_not_shrink():
    old = _vix(1500)
    assert G.vix_text_ok(_vix(1510), old)[0]                     # grew: fine
    assert G.vix_text_ok(_vix(1480), old)[0]                     # tiny dip inside the tolerance: fine
    ok, why = G.vix_text_ok(_vix(900), old)
    assert not ok and "shorter" in why
    assert not G.vix_text_ok("", old)[0]
    assert not G.vix_text_ok("<html>error</html>", old)[0]
    assert not G.vix_text_ok(_vix(50), None)[0]                  # too short even with nothing to compare
    assert G.vix_text_ok(_vix(300), None)[0]


def test_vxn_series_loads_by_name_and_goes_through_the_same_guard(tmp_path):
    import pandas as pd
    from crowd_data import market_weather as MW
    from crowd_data import push_guard as PG
    d = tmp_path / "store" / "macro"; d.mkdir(parents=True)
    txt = "observation_date,VXNCLS\n" + "\n".join(f"2025-01-{(i % 28) + 1:02d},{20 + i % 7}" for i in range(250)) + "\n"
    (d / "VXNCLS.csv").write_text(txt)
    s = MW.load_vix(tmp_path, "VXNCLS")
    assert s is not None and len(s) > 0
    assert MW.load_vix(tmp_path) is None                      # VIXCLS is a different file and is not confused with it
    ok, _ = PG.vix_text_ok(txt)
    assert ok
    bad, why = PG.vix_text_ok("observation_date,VXNCLS\n2025-01-01,20\n", txt)
    assert not bad
