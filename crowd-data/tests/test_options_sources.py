import pandas as pd
import pytest

from crowd_data.clean_options import read_options, rename_raw
from crowd_data.config import load_config
from crowd_data.download import load_manifest
from crowd_data.schema import validate
from crowd_data.sources import lambdaclass

from fixtures import FakeWeb, parquet_bytes, raw_options, raw_underlying, release_json


@pytest.fixture
def cfg():
    c = load_config()
    c["download"]["polite_delay_seconds"] = 0
    return c


def lc_web(cfg, tmp_path, tickers=("SPY",), with_underlying=True, extra=None):
    assets, files = {}, {}
    for t in tickers:
        assets[f"{t}_options.parquet"] = f"u/{t}_options.parquet"
        files[f"u/{t}_options.parquet"] = parquet_bytes(raw_options(t.lower()), tmp_path, f"{t}o.parquet")
        if with_underlying:
            assets[f"{t}_underlying.parquet"] = f"u/{t}_underlying.parquet"
            files[f"u/{t}_underlying.parquet"] = parquet_bytes(raw_underlying(t.lower()), tmp_path, f"{t}u.parquet")
    for name, body in (extra or {}).items():
        assets[name] = f"u/{name}"
        files[f"u/{name}"] = body
    return FakeWeb({cfg["sources"]["lambdaclass"]["release_api"]: release_json(assets), **files})


def test_lambdaclass_end_to_end(cfg, tmp_path):
    root = tmp_path / "data"
    web = lc_web(cfg, tmp_path, extra={"README.txt": b"notes"})
    out = lambdaclass.run(cfg, root, web, log=lambda *_: None)
    assert out["results"]["SPY"]["ok"]

    # every raw asset kept untouched, with a manifest entry
    raw = root / "raw" / "lambdaclass" / "SPY_options.parquet"
    assert raw.read_bytes() == web.files["u/SPY_options.parquet"]
    assert (root / "raw" / "lambdaclass" / "README.txt").exists()
    assert "lambdaclass/SPY_options.parquet" in load_manifest(root / "raw")

    df = read_options(root / "store", "SPY", cfg)
    assert validate(df) == []
    assert df["date"].min() >= pd.Timestamp(cfg["options_store_start"])   # 2016 rows stay raw-only
    assert set(df["source"]) == {"lambdaclass"}
    # underlying joined by date on the RAW close (strikes are unadjusted)
    assert list(df[df["date"] == "2024-06-07"]["underlying_close"].unique()) == [1208.88]
    assert df[df["date"] == "2024-06-10"]["underlying_close"].iloc[0] == 121.79
    assert df["open_interest"].notna().all()
    assert df[df["strike"] == 125.0]["mid"].isna().all()                  # crossed quote: no mid
    years = sorted(p.stem for p in (root / "store" / "options" / "lambdaclass" / "SPY").glob("*.parquet"))
    assert years == ["2024", "2025"]


def test_rerun_skips_downloads(cfg, tmp_path):
    root = tmp_path / "data"
    web = lc_web(cfg, tmp_path)
    lambdaclass.run(cfg, root, web, log=lambda *_: None)
    downloads = [c for c in web.calls if c.startswith("u/")]
    lambdaclass.run(cfg, root, web, log=lambda *_: None)
    assert [c for c in web.calls if c.startswith("u/")] == downloads


def test_bad_file_does_not_stop_run(cfg, tmp_path):
    root = tmp_path / "data"
    web = lc_web(cfg, tmp_path, tickers=("QQQ", "SPY"))
    web.files["u/QQQ_options.parquet"] = parquet_bytes(pd.DataFrame({"foo": [1]}), tmp_path, "bad.parquet")
    out = lambdaclass.run(cfg, root, web, log=lambda *_: None)
    assert not out["results"]["QQQ"]["ok"] and out["results"]["SPY"]["ok"]


def test_missing_underlying_leaves_null(cfg, tmp_path):
    root = tmp_path / "data"
    lambdaclass.run(cfg, root, lc_web(cfg, tmp_path, with_underlying=False), log=lambda *_: None)
    assert read_options(root / "store", "SPY", cfg)["underlying_close"].isna().all()


def test_source_priority(cfg, tmp_path):
    root = tmp_path / "data"
    lambdaclass.run(cfg, root, lc_web(cfg, tmp_path), log=lambda *_: None)
    low = cfg["options_schema_source_priority"][-1]
    other = read_options(root / "store", "SPY", cfg)
    other["source"] = low
    other["bid"] = 99.0
    d = root / "store" / "options" / low / "SPY"
    d.mkdir(parents=True)
    other.to_parquet(d / "2024.parquet", index=False)
    df = read_options(root / "store", "SPY", cfg)
    assert set(df["source"]) == {cfg["options_schema_source_priority"][0]}
    assert not df.duplicated(["date", "expiry", "strike", "type"]).any()


def test_unknown_raw_layout_fails_loudly():
    with pytest.raises(ValueError, match="lacks"):
        rename_raw(pd.DataFrame({"foo": [1]}))
