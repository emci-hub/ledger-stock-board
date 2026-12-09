from pathlib import Path

import yaml

from crowd_data.config import PKG_ROOT, load_config


def _keys(d, prefix=()):
    for k, v in d.items():
        yield prefix + (k,)
        if isinstance(v, dict):
            yield from _keys(v, prefix + (k,))


def test_example_local_config_only_sets_keys_that_exist(tmp_path):
    base = yaml.safe_load((PKG_ROOT / "config.yaml").read_text(encoding="utf-8"))
    example = yaml.safe_load((PKG_ROOT / "config.local.example.yaml").read_text(encoding="utf-8"))
    for path in _keys(example):
        node = base
        for k in path:
            assert isinstance(node, dict) and k in node, f"{'.'.join(path)} is not in config.yaml (typo?)"
            node = node[k]


def test_local_config_overrides_nested_dials(tmp_path):
    local = tmp_path / "config.local.yaml"
    local.write_text((PKG_ROOT / "config.local.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    cfg = load_config(local_path=local)
    assert cfg["signals"]["tiers"]["enabled"] is True and cfg["signals"]["tiers"]["levels"]   # levels kept
    assert cfg["model"]["take_rule"] == "expected_value" and cfg["model"]["suite"]["enabled"] is True
    assert cfg["data_check"]["strict"]["min_test_trades"]                                      # siblings kept
    assert Path(PKG_ROOT / "config.local.yaml").name in (PKG_ROOT.parent / ".gitignore").read_text()


def test_retired_strategies_leave_every_run(tmp_path):
    local = tmp_path / "config.local.yaml"
    local.write_text("strategies:\n  retired: [cp_iv_spread]\n", encoding="utf-8")
    cfg = load_config(local_path=local)
    assert "cp_iv_spread" not in cfg["strategies"]["enabled"] and "cp_iv_spread" in cfg["strategies"]
    local.write_text("strategies:\n  retired: []\n", encoding="utf-8")
    assert "cp_volume_breakout" in load_config(local_path=local)["strategies"]["enabled"]   # empty list = all back
