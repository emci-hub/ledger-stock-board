import pandas as pd

from crowd_data.clean_options import read_options
from crowd_data.config import load_config
from crowd_data.schema import validate
from crowd_data.sources import generic


def test_extra_source_from_config_only(tmp_path):
    raw = pd.DataFrame({"quote_date": ["2024-06-07", "2024-06-10"], "exp": ["2024-07-19"] * 2,
                        "strike": [120.0, 120.0], "cp": ["call", "call"], "bid": [5.0, 5.5], "ask": [5.2, 5.6],
                        "open_interest": [10, 12]})
    f = tmp_path / "nvda.csv"
    raw.to_csv(f, index=False)
    cfg = load_config()
    cfg["extra_sources"] = [{"name": "my_vendor", "kind": "options", "files": {"NVDA": str(f)},
                             "columns": {"quote_date": "date", "exp": "expiry", "cp": "type"}}]
    cfg["options_schema_source_priority"].append("my_vendor")
    root = tmp_path / "data"
    out = generic.run(cfg, root, fetch=None, log=lambda *_: None)
    assert out["results"]["my_vendor:NVDA"]["ok"]
    assert (root / "raw" / "my_vendor" / "NVDA" / "nvda.csv").exists()           # raw kept
    df = read_options(root / "store", "NVDA", cfg)
    assert validate(df) == [] and set(df["source"]) == {"my_vendor"}
    assert df["open_interest"].tolist() == [10.0, 12.0]


def test_extra_source_is_read_even_if_not_prioritised(tmp_path):
    p = tmp_path / "config.yaml"
    p.write_text("options_schema_source_priority: [lambdaclass]\nextra_sources:\n  - name: v2\n")
    cfg = load_config(p, tmp_path / "none.yaml")
    assert cfg["options_schema_source_priority"] == ["lambdaclass", "v2"]
