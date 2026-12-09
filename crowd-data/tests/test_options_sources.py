import pandas as pd
import pytest

from crowd_data.clean_options import read_options, rename_raw
from crowd_data.config import load_config
from crowd_data.download import load_manifest
from crowd_data.schema import validate
from crowd_data.sources import lambdaclass, philippdubach

from fixtures import FakeWeb, parquet_bytes, raw_options, raw_underlying, release_json


@pytest.fixture
def cfg():
    c = load_config()
    c["download"]["polite_delay_seconds"] = 0
    return c


def pd_web(cfg, tmp_path, symbols):
    base = cfg["sources"]["philippdubach"]["base_url"]
    files = {}
    for s in symbols:
        files[f"{base}/{s}/options.parquet"] = parquet_bytes(raw_options(s), tmp_path, f"{s}o.parquet")
        files[f"{base}/{s}/underlying.parquet"] = parquet_bytes(raw_underlying(s), tmp_path, f"{s}u.parquet")
    return FakeWeb(files)


def test_philippdubach_end_to_end(cfg, tmp_path):
    root = tmp_path / "data"
    web = pd_web(cfg, tmp_path, ["nvda"])
    out = philippdubach.run(cfg, root, web, only=["NVDA", "CRWV"], log=lambda *_: None)
    assert out["results"]["nvda"]["ok"]
    assert "CRWV: not in philippdubach" in out["missing"]       # missing tickers are logged, not fatal

    # raw kept untouched + manifest
    raw = root / "raw" / "philippdubach" / "nvda" / "options.parquet"
    assert raw.read_bytes() == web.files[f"{cfg['sources']['philippdubach']['base_url']}/nvda/options.parquet"]
    assert "philippdubach/nvda/options.parquet" in load_manifest(root / "raw")

    df = read_options(root / "store", "NVDA", cfg)
    assert validate(df) == []
    assert df["date"].min() >= pd.Timestamp(cfg["options_store_start"])   # 2016 rows dropped from the store
    assert set(df["source"]) == {"philippdubach"}
    # underlying joined by date from the RAW close (strikes are unadjusted)
    on_0607 = df[df["date"] == "2024-06-07"]["underlying_close"].unique()
    assert list(on_0607) == [1208.88]
    # open interest and greeks carried through, crossed/zero quotes get no mid
    assert df["open_interest"].notna().all()
    assert df[(df["strike"] == 125.0)]["mid"].isna().all()
    # one file per year
    years = sorted(p.stem for p in (root / "store" / "options" / "philippdubach" / "NVDA").glob("*.parquet"))
    assert years == ["2024", "2025"]


def test_rerun_skips_downloads(cfg, tmp_path):
    root = tmp_path / "data"
    web = pd_web(cfg, tmp_path, ["nvda"])
    philippdubach.run(cfg, root, web, only=["NVDA"], log=lambda *_: None)
    n = len(web.calls)
    philippdubach.run(cfg, root, web, only=["NVDA"], log=lambda *_: None)
    assert len(web.calls) == n


def test_failed_ticker_does_not_stop_run(cfg, tmp_path):
    root = tmp_path / "data"
    web = pd_web(cfg, tmp_path, ["nvda"])          # amd has no files on the fake host
    out = philippdubach.run(cfg, root, web, only=["AMD", "NVDA"], log=lambda *_: None)
    assert not out["results"]["amd"]["ok"] and out["results"]["nvda"]["ok"]


def test_default_plan_includes_ours_and_control(cfg):
    symbols, missing = philippdubach.plan_symbols(cfg)
    assert "nvda" in symbols and "jpm" in symbols          # map name + control candidate
    assert "vix" not in symbols                            # index, skipped
    assert any(m.startswith("CRWV") for m in missing)


def test_lambdaclass_joins_underlying_and_keeps_all_assets(cfg, tmp_path):
    root = tmp_path / "data"
    files = {
        "u/SPY_options.parquet": parquet_bytes(raw_options("spy"), tmp_path, "so.parquet"),
        "u/SPY_underlying.parquet": parquet_bytes(raw_underlying("spy"), tmp_path, "su.parquet"),
        "u/README.txt": b"notes",
    }
    web = FakeWeb({cfg["sources"]["lambdaclass"]["release_api"]: release_json(
        {"SPY_options.parquet": "u/SPY_options.parquet", "SPY_underlying.parquet": "u/SPY_underlying.parquet",
         "README.txt": "u/README.txt"}), **files})
    out = lambdaclass.run(cfg, root, web, log=lambda *_: None)
    assert out["results"]["SPY"]["ok"]
    assert (root / "raw" / "lambdaclass" / "README.txt").exists()
    df = read_options(root / "store", "SPY", cfg)
    assert df[df["date"] == "2024-06-10"]["underlying_close"].iloc[0] == 121.79


def test_source_priority(cfg, tmp_path):
    root = tmp_path / "data"
    philippdubach.run(cfg, root, pd_web(cfg, tmp_path, ["spy"]), only=["SPY"], log=lambda *_: None)
    files = {"u/SPY_options.parquet": parquet_bytes(raw_options("spy"), tmp_path, "so.parquet")}
    web = FakeWeb({cfg["sources"]["lambdaclass"]["release_api"]: release_json(
        {"SPY_options.parquet": "u/SPY_options.parquet"}), **files})
    lambdaclass.run(cfg, root, web, log=lambda *_: None)
    df = read_options(root / "store", "SPY", cfg)
    first = cfg["options_schema_source_priority"][0]
    assert set(df["source"]) == {first}
    assert not df.duplicated(["date", "expiry", "strike", "type"]).any()


def test_unknown_raw_layout_fails_loudly():
    with pytest.raises(ValueError, match="lacks"):
        rename_raw(pd.DataFrame({"foo": [1]}))
