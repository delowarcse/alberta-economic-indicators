from pathlib import Path

import pytest

from econind.config import ConfigError, demo_config_path, load_config, parse_config
from tests.conftest import base_config

ROOT = Path(__file__).resolve().parents[1]


def test_shipped_configs_load():
    cfg = load_config(ROOT / "configs" / "alberta.yaml")
    assert len(cfg.series) == 12
    emp = cfg.get("employment")
    assert emp.source.product_id == 14100287
    assert emp.source.padded_coordinate == "10.3.1.1.1.1.0.0.0.0"
    demo = load_config(demo_config_path())
    assert demo.sample == "bundled"
    assert [s.id for s in demo.series] == [s.id for s in cfg.series]


def test_unquoted_coordinate_is_explained(tmp_path):
    raw = base_config(tmp_path)
    raw["series"][0]["source"] = {"type": "statcan", "table": "18-10-0004-01", "coordinate": 23.2}
    with pytest.raises(ConfigError, match="quotes"):
        parse_config(raw)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda c: c["series"][1].update(drivers=["nope"]), "not in the catalogue"),
        (lambda c: c["series"][1].update(drivers=["follower"]), "itself"),
        (lambda c: c["series"].append(dict(c["series"][0])), "unique"),
        (lambda c: c["backtest"].update(horizons=[0, 3]), "between 1 and 12"),
        (lambda c: c["backtest"].update(models=["prophet"]), "unknown model"),
        (lambda c: c["nowcast"]["targets"][0].update(indicators=["ghost"]), "unknown series"),
        (lambda c: c["series"][0].update(id="Bad-Id"), "lower case"),
        (
            lambda c: c["series"][0].update(
                source={"type": "statcan", "table": "1410028701", "coordinate": "1.2"}
            ),
            "14-10-0287-01",
        ),
        (lambda c: c["series"][0].update(colour="red"), "Extra inputs"),
    ],
)
def test_config_errors_name_the_problem(tmp_path, change, message):
    raw = base_config(tmp_path)
    change(raw)
    with pytest.raises(ConfigError, match=message):
        parse_config(raw)


def test_benchmark_always_included(tmp_path):
    raw = base_config(tmp_path)
    raw["backtest"]["models"] = ["ets"]
    cfg = parse_config(raw)
    assert cfg.backtest.models[0] == "seasonal_naive"


def test_missing_and_invalid_files(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "none.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: [unclosed", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(bad)
    lst = tmp_path / "list.yaml"
    lst.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(lst)
